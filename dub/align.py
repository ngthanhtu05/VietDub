"""Căn thời gian: đặt từng câu tiếng Việt vào đúng lúc câu gốc bắt đầu.

Khung của câu kéo dài tới lúc câu gốc kết thúc, cộng thêm khoảng lặng trước câu kế tiếp.
Xử lý theo thứ tự, dừng ở bước đầu tiên vừa:
  1. vừa khung câu gốc            -> đặt nguyên
  2. vừa khi tính cả khoảng lặng  -> lấn vào khoảng lặng
  3. vượt ít (<= max_speed)       -> đọc nhanh lên
  4. vượt nhiều                   -> rút gọn câu (LLM) rồi đọc lại
  5. vẫn không vừa                -> đẩy lùi câu sau, giới hạn độ lệch tích lũy, ghi log
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
import re
import statistics
import time
from pathlib import Path

import numpy as np

from dub.fidelity import introduces_error
from dub.vad import speech_slot, with_pauses

from dub.utils import fmt_time, log, read_json, read_wav, time_stretch, write_json, write_wav


# ---------------------------------------------------------------- logic thuần (có test)

def duration_ratio(duration: float, target: float) -> float:
    """Tỷ lệ R = Thời lượng TTS / Thời lượng mục tiêu."""
    if target <= 1e-6:
        return 1.0 if duration <= 1e-6 else 9.99
    return duration / target


def windows(sentences: list[dict], total: float, min_gap: float,
            cfg_align: dict | None = None) -> list[tuple[float, float]]:
    """(khung câu gốc, khung tính cả khoảng lặng sau) cho từng câu, đã sắp theo start."""
    from dub.vad import source_gap

    cfg = {"min_gap": min_gap, **(cfg_align or {})}
    max_spill = cfg.get("max_spill")
    out = []
    for i, s in enumerate(sentences):
        nxt = sentences[i + 1]["start"] if i + 1 < len(sentences) else total
        slot = max(0.0, s["end"] - s["start"])
        orig_gap = max(0.0, nxt - s["end"])
        gap = source_gap(s, orig_gap, cfg)
        win = max(slot, nxt - s["start"] - gap)
        if max_spill is not None:
            win = max(slot, min(win, slot + float(max_spill)))
        out.append((slot, win))
    return out


def classify(sentences: list[dict], durations: dict[int, float], total: float, cfg: dict) -> list[dict]:
    """Quyết định Adaptive Duration Matching cho từng câu theo tỷ lệ R = duration / slot:
      - R < 0.75 (slot >= 2s)  -> expand  (dịch lại đầy đủ hơn)
      - 0.75 <= R < 0.90       -> slow    (giảm nhẹ tốc độ / giữ khoảng nghỉ)
      - 0.90 <= R <= 1.00      -> fit     (giữ nguyên 1.0x)
      - vừa window (<= 1.05+)  -> spill   (giữ nguyên, lấn nhẹ vào khoảng lặng)
      - <= window * max_speed  -> speed   (tăng nhẹ tốc độ trong giới hạn)
      - vượt trần              -> shorten (ưu tiên dịch lại ngắn gọn hơn)
    """
    max_speed = float(cfg.get("max_speed", 1.15))
    min_gap = float(cfg.get("min_gap", 0.18))
    expand_ratio = float(cfg.get("expand_ratio", 0.75))
    slow_ratio = float(cfg.get("slow_ratio", 0.90))
    min_expand_slot = float(cfg.get("min_expand_slot", 2.0))
    out = []
    for s, (slot, window) in zip(sentences, windows(sentences, total, min_gap, cfg_align=cfg)):
        d = durations.get(s["id"], 0.0)
        slot = speech_slot(s)
        ratio = duration_ratio(d, slot)
        if d > 0 and slot >= min_expand_slot and expand_ratio > 0 and ratio < expand_ratio - 1e-6:
            action = "expand"
        elif d > 0 and slot >= min_expand_slot and slow_ratio > 0 and ratio < slow_ratio - 1e-6:
            action = "slow"
        elif d <= slot:
            action = "fit"
        elif d <= window:
            action = "spill"
        elif d <= window * max_speed:
            action = "speed"
        else:
            action = "shorten"
        out.append({
            "id": s["id"], "action": action, "duration": d, "slot": slot, "window": window,
            "ratio": round(ratio, 3),
        })
    return out


def max_syllables(window: float, rate: float, target_speed: float) -> int:
    return max(2, math.floor(window * rate * target_speed))


def syllable_goal(slot: float, maximum: int, en: str, rate: float, cfg: dict) -> tuple[int, int]:
    """Sàn và đích dùng chung cho bản dịch, sửa độ dài và hậu kiểm."""
    words = len(re.findall(r"[A-Za-z0-9']+", en))
    if slot < float(cfg.get("min_expand_slot", 2.0)) or words <= 3:
        minimum = max(1, min(maximum, round(words * 0.9)))
    else:
        by_time = round(slot * rate * float(cfg.get("min_syllable_ratio", 0.85)))
        by_words = round(words * float(cfg.get("min_words_factor", 1.45)))
        minimum = max(2, min(by_time, by_words, maximum - 2))
    goal = round(slot * rate * float(cfg.get("target_syllable_ratio", 0.92)))
    if words <= 3:  # Không yêu cầu độn chữ nếu chỉ nói vài từ rồi nghỉ.
        goal = min(goal, max(2, words * 2))
    return minimum, max(minimum, min(maximum, goal))


def place(sentences: list[dict], durations: dict[int, float], total: float, cfg: dict) -> list[dict]:
    """Đặt các câu lên trục thời gian (có Smart Pause & giới hạn tốc độ 0.90x–1.15x, 0 chồng lấn)."""
    from dub.vad import source_gap

    max_speed = float(cfg.get("max_speed", 1.15))
    hard_max = float(cfg.get("hard_max_speed", 1.45))
    min_atempo = float(cfg.get("min_atempo", 1.0))
    slow_ratio = float(cfg.get("slow_ratio", 0.90))
    max_drift = float(cfg.get("max_drift", 1.0))
    max_spill = cfg.get("max_spill")
    cursor = 0.0
    out = []
    for i, s in enumerate(sentences):
        last = i + 1 >= len(sentences)
        nxt = total if last else sentences[i + 1]["start"]
        orig_gap = max(0.0, nxt - s["end"])
        gap_after = source_gap(s, orig_gap, cfg)
        d = durations.get(s["id"], 0.0)
        start = max(s["start"], cursor)
        notes = []
        if d <= 0:
            out.append({"id": s["id"], "start": start, "end": start, "speed": 1.0, "drift": start - s["start"],
                        "notes": ["trống"]})
            continue
        avail = (nxt - gap_after) - start
        if max_spill is not None:
            avail = min(avail, (s["end"] + float(max_spill)) - start)
        slot = speech_slot(s)
        speed = 1.0
        if d > avail:
            speed = min(max_speed, d / avail) if avail > 0 else max_speed
        elif 0.5 < min_atempo < 0.99 and slot >= 2.0 and d < slot * slow_ratio:
            target_dur = min(avail, slot * 0.92)
            if target_dur > d * 1.03:
                speed = max(min_atempo, d / target_dur)
        end = start + d / speed
        # Giới hạn độ lệch: câu sau không được bắt đầu trễ hơn max_drift (câu cuối không vượt hết video)
        limit = total if last else nxt + max_drift - gap_after
        if end > limit:
            need = d / max(limit - start, 1e-3)
            speed = min(hard_max, max(speed, need))
            end = start + d / speed
            if end > limit + 1e-3:
                notes.append(f"vượt {end - limit:.2f}s dù đã đọc nhanh x{speed:.2f}")
            else:
                notes.append(f"phải đọc nhanh x{speed:.2f} (quá trần)")
        if speed > max_speed + 1e-6 and not notes:
            notes.append(f"đọc nhanh x{speed:.2f}")
        drift = start - s["start"]
        if drift > 0.05:
            notes.append(f"trễ {drift:.2f}s")
        out.append({"id": s["id"], "start": round(start, 3), "end": round(end, 3), "speed": round(speed, 4),
                    "drift": round(drift, 3), "notes": notes})
        cursor = end + gap_after
    return out


def measured_rate(index: dict) -> float | None:
    rates = [
        e["syllables"] / (e["duration"] * e.get("speed", 1.0))
        for e in index.values()
        if e.get("duration") and e.get("syllables", 0) >= 5 and 0.5 <= e.get("speed", 1.0) <= 1.5
    ]
    return statistics.median(rates) if len(rates) >= 3 else None


def find_internal_pause_valleys(wav: np.ndarray, sr: int, min_valley_ms: float = 50.0,
                                min_sep_sec: float = 0.70, max_count: int = 4) -> list[tuple[int, float]]:
    """Tìm các thung lũng im lặng tự nhiên bên trong câu (ngắt phẩy / lấy hơi giữa vế).

    Trả về danh sách `(sample_index, existing_dur_sec)` sắp tăng dần theo thời gian,
    bảo đảm nằm trong khoảng [12%, 88%] câu và cách mép ít nhất 0.35s để không cắt ngang chữ.
    """
    dur = wav.size / sr
    if dur < 1.5 or sr <= 0:
        return []
    frame = max(1, int(round(0.02 * sr)))
    hop = max(1, int(round(0.01 * sr)))
    if wav.size < frame * 4:
        return []

    n_frames = 1 + (wav.size - frame) // hop
    # Tính RMS nhanh bằng tổng tích lũy bình phương (O(N), không tạo cửa sổ 2D nặng RAM)
    sq = wav.astype(np.float64) ** 2
    cs = np.concatenate(([0.0], np.cumsum(sq)))
    starts = np.arange(n_frames) * hop
    rms = np.sqrt(np.maximum(0.0, (cs[starts + frame] - cs[starts]) / frame))

    ref_rms = float(np.percentile(rms, 75))
    if ref_rms < 1e-4:
        return []
    thresh = ref_rms * 0.05  # ~ -26 dB so với phần thoại chính: chỉ bắt khoảng ngắt thật sự
    min_frames = max(2, int(math.ceil(min_valley_ms / 10.0)))
    lo_sec = max(0.35, dur * 0.12)
    hi_sec = min(dur - 0.35, dur * 0.88)
    if hi_sec <= lo_sec:
        return []

    quiet = rms < thresh
    candidates: list[tuple[float, int, float]] = []  # (score, sample_idx, valley_dur)
    i = 0
    while i < n_frames:
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < n_frames and quiet[j]:
            j += 1
        if j - i >= min_frames:
            mid_f = i + int(np.argmin(rms[i:j]))
            center_sample = min(wav.size - 1, mid_f * hop + frame // 2)
            center_sec = center_sample / sr
            if lo_sec <= center_sec <= hi_sec:
                v_dur = (j - i) * (hop / sr)
                # Điểm ưu tiên: thung lũng dài và sạch tiếng (RMS thấp)
                depth = 1.0 - min(1.0, float(rms[mid_f]) / max(thresh, 1e-9))
                candidates.append((v_dur * (0.7 + 0.3 * depth), center_sample, v_dur))
        i = j

    if not candidates:
        return []
    candidates.sort(key=lambda x: x[0], reverse=True)
    chosen: list[tuple[int, float]] = []
    min_sep_samples = int(round(min_sep_sec * sr))
    for _, pos, v_dur in candidates:
        if all(abs(pos - c_pos) >= min_sep_samples for c_pos, _ in chosen):
            chosen.append((pos, v_dur))
            if len(chosen) >= max_count:
                break
    chosen.sort(key=lambda x: x[0])
    return chosen


def extend_internal_pauses(src_wav: Path, dst_wav: Path, target_add: float,
                           text: str = "", cfg: dict | None = None) -> float:
    """Dàn thêm khoảng nghỉ thở tự nhiên vào các điểm ngắt giữa câu khi TTS đọc xong sớm.

    Thay vì dồn toàn bộ khoảng im lặng dư ra cuối câu, chèn thêm tối đa ~260ms tại mỗi điểm
    ngắt vế/dấu phẩy có sẵn trong waveform (fade cosine 8ms chống click/pop). Trả về số giây
    đã giãn thực tế (0.0 nếu không tìm thấy điểm ngắt an toàn).
    """
    c = cfg or {}
    max_each = float(c.get("internal_pause_max_each", 0.26))
    max_total = float(c.get("internal_pause_max_total", 0.85))
    max_final_pause = float(c.get("internal_pause_cap_final", 0.55))
    min_valley_ms = float(c.get("internal_pause_min_valley_ms", 50.0))

    budget = min(float(target_add), max_total)
    if budget < 0.08 or max_each <= 0 or max_total <= 0:
        return 0.0

    wav, sr = read_wav(src_wav)
    dur = wav.size / sr
    if dur < 1.8:
        return 0.0

    punct_n = len(re.findall(r"[,;:—–]|(?<!\.)\.\.\.(?!\.)", text or ""))
    if punct_n > 0:
        max_spots = min(4, max(1, punct_n + 1))
        eff_min_ms = min_valley_ms
    else:
        if dur < 3.2:
            return 0.0
        max_spots = 2
        eff_min_ms = max(min_valley_ms, 80.0)

    valleys = find_internal_pause_valleys(wav, sr, min_valley_ms=eff_min_ms, max_count=max_spots)
    if not valleys:
        return 0.0

    # Tính phần giãn hợp lệ cho từng điểm ngắt (không bao giờ để khoảng ngắt vượt max_final_pause)
    caps = [max(0.0, min(max_each, max_final_pause - v_dur)) for _, v_dur in valleys]
    total_cap = sum(caps)
    if total_cap < 0.05:
        return 0.0

    scale = min(1.0, budget / total_cap)
    adds = [cap * scale for cap in caps]
    total_added = sum(adds)
    if total_added < 0.04:
        return 0.0

    fade_n = max(1, int(round(0.008 * sr)))
    parts: list[np.ndarray] = []
    prev = 0
    for (pos, _), add_sec in zip(valleys, adds):
        pad_n = int(round(add_sec * sr))
        if pad_n <= 0 or pos <= prev:
            continue
        seg = wav[prev:pos].astype(np.float32, copy=True)
        if parts and seg.size > 1:
            fn_in = min(fade_n, seg.size)
            seg[:fn_in] *= np.sin(np.linspace(0.0, math.pi * 0.5, fn_in, dtype=np.float32))
        fn_out = min(fade_n, seg.size)
        if fn_out > 1:
            seg[-fn_out:] *= np.cos(np.linspace(0.0, math.pi * 0.5, fn_out, dtype=np.float32))
        parts.append(seg)
        parts.append(np.zeros(pad_n, dtype=np.float32))
        prev = pos
    tail = wav[prev:].astype(np.float32, copy=True)
    if parts and tail.size > 1:
        fn = min(fade_n, tail.size)
        tail[:fn] *= np.sin(np.linspace(0.0, math.pi * 0.5, fn, dtype=np.float32))
    parts.append(tail)

    out_wav = np.concatenate(parts) if parts else wav
    write_wav(dst_wav, out_wav, sr)
    return round((out_wav.size - wav.size) / sr, 4)


# ---------------------------------------------------------------- rút gọn ước lượng trước khi đọc TTS

def pre_shorten(work: Path, rows: list[dict], synth, cfg_align: dict, cfg_translate: dict, root: Path,
                shortened: dict, client=None) -> dict:
    """Ước lượng độ dài bằng số âm tiết và nhờ LLM rút gọn những câu vượt khung TRƯỚC khi TTS chạy.

    Giúp tránh phải tổng hợp TTS hai lần cho các câu quá dài ở khâu align.
    """
    from dub.textnorm import count_syllables
    from dub.translate import expand, shorten, uses_llm
    from dub.tts import effective_text, text_hash

    if not cfg_align.get("pre_shorten", True) or not uses_llm(cfg_translate):
        return shortened
    meta_path = work / "meta.json"
    ordered = sorted(with_pauses(work, rows), key=lambda r: r["start"])
    if meta_path.exists():
        total = float(read_json(meta_path).get("duration") or 0.0)
    else:
        total = 0.0
    if total <= 0:
        total = max((r["end"] for r in ordered), default=0.0) + 1.0

    rate = float(cfg_align.get("syllables_per_second") or 4.7)

    def _count_syl(text: str) -> int:
        return synth._syllables(text) if hasattr(synth, "_syllables") else count_syllables(text)

    est_durations = {
        r["id"]: _count_syl(synth.normalize(effective_text(r, shortened))) / rate
        for r in ordered
    }
    decisions = classify(ordered, est_durations, total, cfg_align)
    by_id = {r["id"]: r for r in ordered}

    def already_short(sid: int) -> bool:
        s = shortened.get(str(sid))
        return bool(s) and s.get("src") == text_hash(by_id[sid]["vi"])

    target = float(cfg_align.get("shorten_target_speed", 1.05))
    groups = {"shorten": [], "expand": []}
    for d in decisions:
        sid, action = d["id"], d["action"]
        if action not in groups or already_short(sid):
            continue
        row = by_id[sid]
        mx = max_syllables(d["window"], rate, target)
        mn, goal = syllable_goal(d["slot"], mx, row["en"], rate, cfg_align)
        if action == "expand" and (not cfg_align.get("pre_expand", True) or d["duration"] * rate >= mn
                                   or len(re.findall(r"[A-Za-z0-9']+", row["en"])) < 6):
            continue
        groups[action].append({"id": sid, "en": row["en"], "vi": row["vi"],
                               "actual_sec": round(d["duration"], 2), "target_sec": round(d["slot"], 2),
                               "min_syllables": mn, "target_syllables": goal, "max_syllables": mx})
    if not any(groups.values()):
        return shortened
    profile = read_json(work / "profile.json") if (work / "profile.json").exists() else {}
    try:
        from dub.llm import make_client

        llm_client = client or make_client(cfg_translate)
        for action, edit in (("shorten", shorten), ("expand", expand)):
            items = groups[action]
            if not items:
                continue
            log.info("Chỉnh độ dài trước TTS (%s): %d câu, ước lượng %.2f âm tiết/giây.", action, len(items), rate)
            updated = edit(llm_client, items, profile, root / "prompts")
            for item in items:
                sid = item["id"]
                text = updated[sid]
                if introduces_error(item["en"], item["vi"], text):
                    log.warning("Giữ bản dịch câu %s do bản sửa có thể làm sai nội dung.", sid)
                    continue
                n = _count_syl(synth.normalize(text))
                before = round(est_durations[sid] * rate)
                if n > item["max_syllables"] or abs(n - item["target_syllables"]) >= abs(before - item["target_syllables"]):
                    continue
                shortened[str(sid)] = {"src": text_hash(item["vi"]), "vi": text, "mode": action,
                                       "max_syllables": item["max_syllables"]}
            write_json(work / "shortened.json", shortened)
    except Exception as exc:
        log.warning("Không chỉnh độ dài trước TTS được (%s), tiếp tục đọc bản dịch hiện tại.", exc)
    return shortened


# ---------------------------------------------------------------- khâu căn thời gian

def run(work: Path, cfg_align: dict, cfg_tts: dict, cfg_translate: dict, root: Path,
        topic: str | None = None, cfg_prosody: dict | None = None) -> None:
    from dub.tts import Synth, effective_text, text_hash
    from dub.translate import load_tts_readings

    rows = sorted(with_pauses(work, read_json(work / "translated.json")), key=lambda r: r["start"])
    # Bù metadata nhịp nghỉ / người nói từ sentences.json nếu translated.json cũ chưa mang theo
    sents_path = work / "sentences.json"
    if sents_path.exists():
        sents_by = {s["id"]: s for s in read_json(sents_path)}
        for r in rows:
            s_orig = sents_by.get(r["id"])
            if s_orig:
                for k in ("pause_after", "pause_type", "speaker", "anchor"):
                    if k not in r and k in s_orig:
                        r[k] = s_orig[k]
    meta = read_json(work / "meta.json")
    total = float(meta["duration"])
    shortened_path = work / "shortened.json"
    shortened = read_json(shortened_path) if shortened_path.exists() else {}
    synth = Synth(cfg_tts, root, work, load_tts_readings(root, topic, work=work))
    prosody_segs: dict = {}
    if cfg_prosody and cfg_prosody.get("enabled", True):
        from dub.prosody import analyze_video_prosody

        base_t = float(cfg_tts.get("vieneu", {}).get("temperature", 0.68))
        prosody_segs = analyze_video_prosody(work, rows, cfg_prosody, base_temperature=base_t).get("segments") or {}

    def base_jobs(subset):
        jobs = []
        for r in subset:
            norm_text = synth.normalize(effective_text(r, shortened))
            # VieNeu luôn đọc ở nhịp 1.0x (khớp khóa cache của khâu TTS nên không đọc lại)
            job: dict = {"id": r["id"], "text": norm_text, "speed": 1.0}
            if cfg_prosody and cfg_prosody.get("enabled", True) and cfg_prosody.get("adaptive_temperature", True):
                p_seg = prosody_segs.get(str(r["id"]))
                if p_seg and p_seg.get("tts_temperature") is not None:
                    job["temperature"] = p_seg["tts_temperature"]
            jobs.append(job)
        return jobs

    index = synth.ensure(base_jobs(rows))  # thường không phải đọc gì: khâu TTS đã làm
    durations = {r["id"]: index[str(r["id"])]["duration"] for r in rows}
    rate = cfg_align.get("syllables_per_second") or measured_rate(index) or 4.7
    log.info("Tốc độ đọc dùng để tính: %.2f âm tiết/giây", rate)

    # Bước 4: Adaptive Duration Matching 2 chiều (rút gọn câu R > trần và viết đầy đủ hơn cho câu R < 0.75)
    decisions = classify(rows, durations, total, cfg_align)
    counts = {a: sum(1 for d in decisions if d["action"] == a) for a in ("expand", "slow", "fit", "spill", "speed", "shorten")}
    log.info("Khớp thời lượng: ngắn (<0.75): %d | chậm nhẹ: %d | vừa khung: %d | lấn nghỉ: %d | nhanh nhẹ: %d | cần rút gọn: %d",
             counts["expand"], counts["slow"], counts["fit"], counts["spill"], counts["speed"], counts["shorten"])
    by_id = {r["id"]: r for r in rows}

    def _en_words(sid: int) -> int:
        import re

        return len(re.findall(r"[A-Za-z0-9']+", str(by_id[sid].get("en") or "")))

    def _can_expand(d: dict) -> bool:
        # Không ép viết dài cho câu gốc quá ít từ (vd 2 từ + 4 giây vỗ tay)
        return d["action"] == "expand" and _en_words(d["id"]) >= 6

    from dub.translate import _attach_neighbors, expand, export_duration_retranslate, shorten, uses_llm

    ordered_ids = [r["id"] for r in rows]

    def _vi_map() -> dict[int, str]:
        return {r["id"]: effective_text(r, shortened) for r in rows}

    max_rounds = max(1, int(cfg_align.get("qc_retries", 3)))
    if not uses_llm(cfg_translate):
        manual_items = []
        vi_map = _vi_map()
        target = float(cfg_align.get("shorten_target_speed", 1.05))
        for d in decisions:
            if d["action"] == "shorten" or _can_expand(d):
                sid = d["id"]
                mx = max_syllables(d["window"], rate, target)
                mn, goal = syllable_goal(d["slot"], mx, by_id[sid]["en"], rate, cfg_align)
                manual_items.append(_attach_neighbors({
                    "id": sid, "action": d["action"], "actual_sec": round(d["duration"], 2),
                    "target_sec": round(d["slot"], 2), "ratio": d["ratio"],
                    "min_syllables": mn, "target_syllables": goal, "max_syllables": mx,
                    "en": by_id[sid]["en"], "vi": vi_map[sid],
                }, ordered_ids, vi_map, sid))
        if manual_items:
            re_path = export_duration_retranslate(work, manual_items)
            log.info("%d câu lệch thời lượng ngoài [0.75, %.2f] ở chế độ thủ công (manual) -> đã xuất gợi ý chỉnh tại %s.",
                     len(manual_items), float(cfg_align.get("max_speed", 1.15)), re_path)
    else:
        from dub.llm import make_client

        profile = read_json(work / "profile.json") if (work / "profile.json").exists() else {}
        target = float(cfg_align.get("shorten_target_speed", 1.05))
        attempts: dict[int, int] = {}
        client = None
        for rnd in range(1, max_rounds + 1):
            cur_decisions = classify(rows, durations, total, cfg_align)
            need_short = [
                d for d in cur_decisions
                if d["action"] == "shorten" and attempts.get(d["id"], 0) < max_rounds
                and not (rnd == 1 and shortened.get(str(d["id"]), {}).get("src") == text_hash(by_id[d["id"]]["vi"])
                         and shortened.get(str(d["id"]), {}).get("mode") == "shorten")
            ]
            need_expand = [
                d for d in cur_decisions
                if _can_expand(d) and attempts.get(d["id"], 0) < max_rounds
                and not (rnd == 1 and shortened.get(str(d["id"]), {}).get("src") == text_hash(by_id[d["id"]]["vi"])
                         and shortened.get(str(d["id"]), {}).get("mode") == "expand")
            ]
            if not need_short and not need_expand:
                break
            try:
                client = client or make_client(cfg_translate)
                changed = False
                vi_map = _vi_map()
                if need_short:
                    s_items = [
                        _attach_neighbors(
                            {"id": d["id"], "en": by_id[d["id"]]["en"], "vi": vi_map[d["id"]],
                             "actual_sec": round(d["duration"], 2), "target_sec": round(d["window"], 2),
                             "max_syllables": max_syllables(d["window"], rate, target)},
                            ordered_ids, vi_map, d["id"],
                        )
                        for d in need_short
                    ]
                    log.info("Rút gọn %d câu quá dài (vòng %d/%d) bằng %s...", len(s_items), rnd, max_rounds, client.name)
                    res_s = shorten(client, s_items, profile, root / "prompts")
                    for sid, text in res_s.items():
                        attempts[sid] = attempts.get(sid, 0) + 1
                        if introduces_error(by_id[sid]["en"], vi_map[sid], text):
                            log.warning("Bỏ bản rút gọn có nguy cơ sai nội dung ở câu %d.", sid)
                            continue
                        shortened[str(sid)] = {
                            "src": text_hash(by_id[sid]["vi"]), "vi": text, "mode": "shorten",
                            "max_syllables": next(i["max_syllables"] for i in s_items if i["id"] == sid),
                        }
                        changed = True
                if need_expand:
                    e_items = []
                    for d in need_expand:
                        sid = d["id"]
                        mx = max_syllables(d["window"], rate, target)
                        mn, goal = syllable_goal(d["slot"], mx, by_id[sid]["en"], rate, cfg_align)
                        e_items.append(_attach_neighbors({
                            "id": sid, "en": by_id[sid]["en"], "vi": vi_map[sid],
                            "actual_sec": round(d["duration"], 2), "target_sec": round(d["slot"], 2),
                            "min_syllables": mn, "target_syllables": goal, "max_syllables": mx,
                        }, ordered_ids, vi_map, sid))
                    log.info("Viết đầy đủ hơn cho %d câu quá ngắn R<0.75 (vòng %d/%d) bằng %s...",
                             len(e_items), rnd, max_rounds, client.name)
                    res_e = expand(client, e_items, profile, root / "prompts")
                    for sid, text in res_e.items():
                        attempts[sid] = attempts.get(sid, 0) + 1
                        if introduces_error(by_id[sid]["en"], vi_map[sid], text):
                            log.warning("Bỏ bản viết dài có nguy cơ sai nội dung ở câu %d.", sid)
                            continue
                        shortened[str(sid)] = {
                            "src": text_hash(by_id[sid]["vi"]), "vi": text, "mode": "expand",
                            "max_syllables": next(i["max_syllables"] for i in e_items if i["id"] == sid),
                        }
                        changed = True
                if not changed:
                    break
                write_json(shortened_path, shortened)
                index = synth.ensure(base_jobs(rows))
                durations = {r["id"]: index[str(r["id"])]["duration"] for r in rows}
            except Exception as exc:  # noqa: BLE001 — không điều chỉnh LLM được thì vẫn căn bằng tốc độ
                log.warning("Không điều chỉnh thời lượng bằng LLM được (%s); tiếp tục căn bằng tốc độ.", exc)
                break

    # Bước 3 và 5 (kết hợp Giai đoạn 6: Dynamic Timeline Alignment nếu bật)
    if cfg_align.get("dynamic_timeline", False):
        from dub.timeline import dynamic_place, run_anchors

        anchor_data = run_anchors(work, rows, cfg_align)
        placed = dynamic_place(rows, durations, total, cfg_align, anchors=set(anchor_data["anchor_ids"]))
    else:
        placed = place(rows, durations, total, cfg_align)
    fit_dir = work / "tts_fit"
    fit_dir.mkdir(exist_ok=True)
    fit_index_path = fit_dir / "index.json"
    old_fit_index = read_json(fit_index_path) if fit_index_path.exists() else {}

    use_prosody_dsp = bool(cfg_prosody and cfg_prosody.get("enabled", True))
    if use_prosody_dsp:
        from dub.prosody import apply_prosody_dsp, has_rubberband

        has_rubberband()  # nạp sẵn cache trên luồng chính trước khi chạy song song
    use_internal_pauses = bool(cfg_align.get("distribute_internal_pauses", True))
    from dub.vad import classify_pause, smart_min_gap

    pause_cfg = cfg_align.get("pause") if isinstance(cfg_align.get("pause"), dict) else None
    prosody_dsp_sig = {
        k: (cfg_prosody or {}).get(k)
        for k in ("enabled", "transfer_pitch", "transfer_energy_arc", "arc_strength", "arc_max_db")
    } if use_prosody_dsp else None
    pause_dsp_sig = {
        k: cfg_align.get(k)
        for k in ("internal_pause_max_each", "internal_pause_max_total",
                  "internal_pause_cap_final", "internal_pause_min_valley_ms")
    }

    def _make_dsp_key(payload: dict) -> str:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _run_one_dsp(task: dict) -> dict:
        sid = task["sid"]
        base = task["base"]
        speed = task["speed"]
        src = base
        if use_prosody_dsp:
            out = fit_dir / f"{sid:04d}.prosody.wav"
            src = apply_prosody_dsp(base, out, speed=speed, pitch_st=task["pitch_st"],
                                    energy_arc=task["arc"], cfg_prosody=cfg_prosody)
        else:
            target = task["raw_dur"] / speed
            if speed > 1.01:
                got = _dur(src)
                if got > target * 1.02:  # vẫn dài hơn khung: atempo phần còn thiếu
                    out = fit_dir / f"{sid:04d}.atempo.wav"
                    time_stretch(src, out, got / target)
                    src = out
            elif speed < 0.99:
                out = fit_dir / f"{sid:04d}.atempo.wav"
                time_stretch(src, out, speed)
                src = out

        cur_dur = _dur(src)
        max_dur_allowed = task["max_dur_allowed"]
        # Bảo đảm 0 ms chồng lấn nếu rubberband/atempo làm dôi nhẹ mép cuối (STFT padding)
        if max_dur_allowed is not None and max_dur_allowed > 0.1 and cur_dur > max_dur_allowed + 0.002:
            wav_c, sr_c = read_wav(src)
            keep_n = max(1, int(math.floor(max_dur_allowed * sr_c)))
            if keep_n < wav_c.size:
                trimmed_c = wav_c[:keep_n].copy()
                fn_c = min(int(0.008 * sr_c), trimmed_c.size // 4)
                if fn_c > 1:
                    trimmed_c[-fn_c:] *= np.linspace(1.0, 0.0, fn_c, dtype=np.float32)
                out_trim = fit_dir / f"{sid:04d}.fit.wav"
                write_wav(out_trim, trimmed_c, sr_c)
                src = out_trim
                cur_dur = trimmed_c.size / sr_c

        added_ms = 0
        pspec = task["pause_spec"]
        if pspec is not None:
            room = pspec["safe_end"] - (pspec["start"] + cur_dur)
            if room >= 0.20:
                out_paused = fit_dir / f"{sid:04d}.paused.wav"
                added = extend_internal_pauses(src, out_paused, target_add=room, text=pspec["text"], cfg=cfg_align)
                if added > 0.03:
                    src = out_paused
                    cur_dur = _dur(src)
                    added_ms = round(added * 1000)

        return {
            "key": task["key"],
            "file": src.relative_to(work).as_posix(),
            "duration": round(cur_dur, 3),
            "internal_pause_ms": added_ms,
        }

    timeline: list[dict] = []
    todo_tasks: list[dict] = []
    new_fit_index: dict[str, dict] = {}
    cached_hits = 0

    for idx_i, p in enumerate(placed):
        sid = p["id"]
        base = work / "tts" / f"{sid:04d}.wav"
        p_seg = prosody_segs.get(str(sid)) if prosody_segs else None
        entry = {"id": sid, "start": p["start"], "speed": p["speed"], "drift": p["drift"], "notes": p["notes"],
                 "orig_start": by_id[sid]["start"], "orig_end": by_id[sid]["end"], "file": None, "duration": 0.0}
        if "is_anchor" in p:
            entry["is_anchor"] = p["is_anchor"]
            entry["block_end_anchor"] = p.get("block_end_anchor", False)
            entry["borrowed_sec"] = p.get("borrowed_sec", 0.0)
        if p_seg:
            entry["prosody_style"] = p_seg.get("style", "neutral")
            entry["delivery"] = p_seg.get("delivery", "neutral")
            entry["linked_to_next"] = p_seg.get("linked_to_next", False)
            entry["pitch_st"] = p_seg.get("target_pitch_st", 0.0)
            entry["target_energy_db"] = p_seg.get("target_energy_db", 0.0)
        timeline.append(entry)
        if durations.get(sid, 0) <= 0 or not base.exists():
            continue

        pitch_st = float(p_seg.get("target_pitch_st", 0.0)) if p_seg else 0.0
        arc = p_seg.get("energy_arc") if p_seg else None
        max_dur_allowed = (
            round(float(placed[idx_i + 1]["start"]) - float(p["start"]) - 0.005, 4)
            if idx_i + 1 < len(placed) else None
        )
        orig_end = float(by_id[sid]["end"])
        orig_slot = max(0.0, orig_end - float(by_id[sid]["start"]))
        pause_spec = None
        if use_internal_pauses and orig_slot >= 2.5 and p["speed"] <= 1.001:
            vi_txt = effective_text(by_id[sid], shortened)
            if idx_i + 1 < len(placed):
                nxt_p = placed[idx_i + 1]
                nxt_orig_start = float(by_id[nxt_p["id"]]["start"])
                orig_gap = max(0.0, nxt_orig_start - orig_end)
                _, target_pause = classify_pause(orig_gap, vi_txt, pause_cfg)
                req_gap = max(smart_min_gap(vi_txt, orig_gap, cfg_align), target_pause)
                safe_end = min(orig_end, float(nxt_p["start"]) - req_gap)
            else:
                safe_end = min(orig_end, total)
            safe_end = min(safe_end, orig_end - by_id[sid].get("source_tail_ms", 0) / 1000)
            pause_spec = {
                "safe_end": round(safe_end, 4),
                "start": round(float(p["start"]), 4),
                "text": vi_txt,
                "cfg": pause_dsp_sig,
            }

        st_b = base.stat()
        dsp_key = _make_dsp_key({
            "base": [st_b.st_size, st_b.st_mtime_ns],
            "raw_dur": round(float(durations[sid]), 4),
            "speed": round(float(p["speed"]), 4),
            "use_prosody": use_prosody_dsp,
            "pitch_st": round(pitch_st, 3),
            "arc": arc,
            "prosody_cfg": prosody_dsp_sig,
            "max_dur_allowed": max_dur_allowed,
            "pause_spec": pause_spec,
        })

        cached = old_fit_index.get(str(sid))
        if (isinstance(cached, dict) and cached.get("key") == dsp_key
                and cached.get("file") and (work / cached["file"]).is_file()):
            entry["file"] = cached["file"]
            entry["duration"] = cached["duration"]
            if cached.get("internal_pause_ms"):
                entry["internal_pause_ms"] = cached["internal_pause_ms"]
            new_fit_index[str(sid)] = cached
            cached_hits += 1
        else:
            todo_tasks.append({
                "idx": idx_i, "sid": sid, "base": base, "speed": float(p["speed"]),
                "raw_dur": float(durations[sid]), "pitch_st": pitch_st, "arc": arc,
                "max_dur_allowed": max_dur_allowed, "pause_spec": pause_spec, "key": dsp_key,
            })

    if todo_tasks:
        workers = max(1, min(int(cfg_align.get("dsp_workers", 6)), os.cpu_count() or 4, len(todo_tasks)))
        t_dsp = time.perf_counter()
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(_run_one_dsp, todo_tasks))
        else:
            results = [_run_one_dsp(task) for task in todo_tasks]
        for task, res in zip(todo_tasks, results):
            entry = timeline[task["idx"]]
            entry["file"] = res["file"]
            entry["duration"] = res["duration"]
            if res.get("internal_pause_ms"):
                entry["internal_pause_ms"] = res["internal_pause_ms"]
            new_fit_index[str(task["sid"])] = res
        log.info("DSP hậu xử lý (tts_fit): xử lý %d câu (%d từ cache) với %d luồng sau %.1fs.",
                 len(todo_tasks), cached_hits, workers, time.perf_counter() - t_dsp)
    elif cached_hits:
        log.info("DSP hậu xử lý (tts_fit): dùng lại %d/%d câu từ cache (0.0s).", cached_hits, cached_hits)

    write_json(fit_index_path, new_fit_index)
    paused_count = sum(1 for e in timeline if e.get("internal_pause_ms"))
    if paused_count:
        log.info("Đã dàn thêm khoảng nghỉ giữa câu tự nhiên cho %d câu đọc ngắn hơn khung.", paused_count)

    # Giai đoạn 5: Kiểm soát chất lượng tự động (Automatic Quality Control)
    from dub.qc import evaluate_timeline, format_qc_summary

    qc_cfg = cfg_align.get("qc", {}) if isinstance(cfg_align.get("qc"), dict) else {}
    spoken_rows = [{**r, "vi": effective_text(r, shortened)} for r in rows]
    qc_report = evaluate_timeline(timeline, spoken_rows, tts_index=index, cfg_qc=qc_cfg,
                                  cfg_tts_qc=cfg_tts.get("qc"), cfg_pause=pause_cfg)
    qc_by_id = {seg["id"]: seg for seg in qc_report["segments"]}
    from dub.sync import digest

    source_rows = {r["id"]: r for r in read_json(work / "translated.json")}
    for entry in timeline:
        entry["row_digest"] = digest(source_rows[entry["id"]])
        entry["spoken_digest"] = digest(effective_text(source_rows[entry["id"]], shortened))
        entry["tts_key"] = index[str(entry["id"])].get("key")
        q = qc_by_id.get(entry["id"])
        if q and q["manual_review"]:
            entry["manual_review"] = True
            entry["qc_issues"] = q["issues"]
    write_json(work / "qc_report.json", qc_report)
    write_json(work / "timeline.json", timeline)
    (work / "pending_render.json").unlink(missing_ok=True)
    _report(work, timeline, by_id, shortened)
    log.info("%s", format_qc_summary(qc_report, by_id=by_id, limit=5))


def _dur(path: Path) -> float:
    wav, sr = read_wav(path)
    return wav.size / sr


def _report(work: Path, timeline: list[dict], by_id: dict, shortened: dict) -> None:
    from dub.tts import text_hash

    lines = []
    for t in timeline:
        r = by_id[t["id"]]
        sh = shortened.get(str(t["id"]))
        active_sh = sh if (sh and sh.get("src") == text_hash(r["vi"])) else None
        if t["notes"] or active_sh:
            tag = "; ".join(t["notes"] + (["đã rút gọn"] if active_sh else []))
            lines.append(f"[{fmt_time(r['start'])}] câu {t['id']}: {tag}\n  EN: {r['en']}\n  VI: {r['vi']}"
                         + (f"\n  Rút gọn: {active_sh['vi']}" if active_sh else ""))
    (work / "align_log.txt").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    speeds = [t["speed"] for t in timeline if t["file"]]
    drift = max((t["drift"] for t in timeline), default=0)
    log.info("Căn thời gian xong. Tốc độ đọc trung bình x%.2f, lớn nhất x%.2f, độ trễ lớn nhất %.2fs. "
             "%d câu cần xem lại trong align_log.txt.",
             sum(speeds) / max(1, len(speeds)), max(speeds, default=1), drift,
             sum(1 for t in timeline if any("quá trần" in n or "vượt" in n for n in t["notes"])))
