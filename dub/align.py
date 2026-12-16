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

import math
import statistics
from pathlib import Path

from dub.utils import fmt_time, log, read_json, read_wav, time_stretch, write_json


# ---------------------------------------------------------------- logic thuần (có test)

def duration_ratio(duration: float, target: float) -> float:
    """Tỷ lệ R = Thời lượng TTS / Thời lượng mục tiêu."""
    if target <= 1e-6:
        return 1.0 if duration <= 1e-6 else 9.99
    return duration / target


def windows(sentences: list[dict], total: float, min_gap: float,
            cfg_align: dict | None = None) -> list[tuple[float, float]]:
    """(khung câu gốc, khung tính cả khoảng lặng sau) cho từng câu, đã sắp theo start."""
    from dub.vad import smart_min_gap

    max_spill = cfg_align.get("max_spill") if cfg_align else None
    out = []
    for i, s in enumerate(sentences):
        nxt = sentences[i + 1]["start"] if i + 1 < len(sentences) else total
        slot = max(0.0, s["end"] - s["start"])
        orig_gap = max(0.0, nxt - s["end"])
        gap = smart_min_gap(str(s.get("vi") or s.get("text") or ""), orig_gap, cfg_align) if cfg_align else min_gap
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
    min_gap = float(cfg.get("min_gap", 0.08))
    expand_ratio = float(cfg.get("expand_ratio", 0.75))
    slow_ratio = float(cfg.get("slow_ratio", 0.90))
    min_expand_slot = float(cfg.get("min_expand_slot", 2.0))
    out = []
    for s, (slot, window) in zip(sentences, windows(sentences, total, min_gap, cfg_align=cfg)):
        d = durations.get(s["id"], 0.0)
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


def place(sentences: list[dict], durations: dict[int, float], total: float, cfg: dict) -> list[dict]:
    """Đặt các câu lên trục thời gian (có Smart Pause & giới hạn tốc độ 0.90x–1.15x, 0 chồng lấn)."""
    from dub.vad import smart_min_gap

    max_speed = float(cfg.get("max_speed", 1.15))
    hard_max = float(cfg.get("hard_max_speed", 1.45))
    min_atempo = float(cfg.get("min_atempo", 1.0))
    slow_ratio = float(cfg.get("slow_ratio", 0.90))
    max_drift = float(cfg.get("max_drift", 1.0))
    max_spill = cfg.get("max_spill")
    base_gap = float(cfg.get("min_gap", 0.08))
    cursor = 0.0
    out = []
    for i, s in enumerate(sentences):
        last = i + 1 >= len(sentences)
        nxt = total if last else sentences[i + 1]["start"]
        orig_gap = max(0.0, nxt - s["end"])
        gap_after = smart_min_gap(str(s.get("vi") or s.get("text") or ""), orig_gap, cfg)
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
        slot = max(0.0, s["end"] - s["start"])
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


# ---------------------------------------------------------------- rút gọn ước lượng trước khi đọc TTS

def pre_shorten(work: Path, rows: list[dict], synth, cfg_align: dict, cfg_translate: dict, root: Path,
                shortened: dict, client=None) -> dict:
    """Ước lượng độ dài bằng số âm tiết và nhờ LLM rút gọn những câu vượt khung TRƯỚC khi TTS chạy.

    Giúp tránh phải tổng hợp TTS hai lần cho các câu quá dài ở khâu align.
    """
    from dub.textnorm import count_syllables
    from dub.translate import shorten, uses_llm
    from dub.tts import effective_text, text_hash

    if not cfg_align.get("pre_shorten", True) or not uses_llm(cfg_translate):
        return shortened
    meta_path = work / "meta.json"
    ordered = sorted(rows, key=lambda r: r["start"])
    if meta_path.exists():
        total = float(read_json(meta_path).get("duration") or 0.0)
    else:
        total = 0.0
    if total <= 0:
        total = max((r["end"] for r in ordered), default=0.0) + 1.0

    rate = float(cfg_align.get("syllables_per_second") or 4.8)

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

    need = [d for d in decisions if d["action"] == "shorten" and not already_short(d["id"])]
    if not need:
        return shortened

    target = float(cfg_align.get("shorten_target_speed", 1.1))
    profile = read_json(work / "profile.json") if (work / "profile.json").exists() else {}
    items = [
        {"id": d["id"], "en": by_id[d["id"]]["en"], "vi": by_id[d["id"]]["vi"],
         "max_syllables": max_syllables(d["window"], rate, target)}
        for d in need
    ]
    try:
        from dub.llm import make_client

        llm_client = client or make_client(cfg_translate)
        log.info("Rút gọn trước TTS cho %d câu dài hơn khung bằng %s (ước lượng %.2f âm tiết/giây)...",
                 len(items), llm_client.name, rate)
        short = shorten(llm_client, items, profile, root / "prompts")
        for sid, text in short.items():
            shortened[str(sid)] = {
                "src": text_hash(by_id[sid]["vi"]),
                "vi": text,
                "max_syllables": next(i["max_syllables"] for i in items if i["id"] == sid),
            }
        write_json(work / "shortened.json", shortened)
        log.info("Đã rút gọn trước %d câu -> lưu vào shortened.json.", len(short))
    except Exception as exc:  # noqa: BLE001 — không rút gọn trước được thì vẫn chạy TTS bình thường
        log.warning("Không rút gọn trước TTS được (%s); vẫn tiếp tục đọc bản dịch hiện tại.", exc)
    return shortened


# ---------------------------------------------------------------- khâu căn thời gian

def run(work: Path, cfg_align: dict, cfg_tts: dict, cfg_translate: dict, root: Path,
        topic: str | None = None, cfg_prosody: dict | None = None) -> None:
    from dub.tts import Synth, effective_text, text_hash
    from dub.translate import load_tts_readings

    rows = sorted(read_json(work / "translated.json"), key=lambda r: r["start"])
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
    rate = cfg_align.get("syllables_per_second") or measured_rate(index) or 4.5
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

    from dub.translate import expand, export_duration_retranslate, shorten, uses_llm

    max_rounds = max(1, int(cfg_align.get("qc_retries", 3)))
    if not uses_llm(cfg_translate):
        manual_items = []
        target = float(cfg_align.get("shorten_target_speed", 1.05))
        for d in decisions:
            if d["action"] == "shorten" or _can_expand(d):
                sid = d["id"]
                mx = max_syllables(d["window"], rate, target)
                mn = max(2, min(round(d["slot"] * rate * 0.80), max(2, mx - 2)))
                manual_items.append({
                    "id": sid, "action": d["action"], "actual_sec": round(d["duration"], 2),
                    "target_sec": round(d["slot"], 2), "ratio": d["ratio"],
                    "min_syllables": mn, "max_syllables": mx,
                    "en": by_id[sid]["en"], "vi": effective_text(by_id[sid], shortened),
                })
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
                if need_short:
                    s_items = [
                        {"id": d["id"], "en": by_id[d["id"]]["en"], "vi": effective_text(by_id[d["id"]], shortened),
                         "actual_sec": round(d["duration"], 2), "target_sec": round(d["window"], 2),
                         "max_syllables": max_syllables(d["window"], rate, target)}
                        for d in need_short
                    ]
                    log.info("Rút gọn %d câu quá dài (vòng %d/%d) bằng %s...", len(s_items), rnd, max_rounds, client.name)
                    res_s = shorten(client, s_items, profile, root / "prompts")
                    for sid, text in res_s.items():
                        attempts[sid] = attempts.get(sid, 0) + 1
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
                        mn = max(2, min(round(d["slot"] * rate * 0.82), max(2, mx - 2)))
                        e_items.append({
                            "id": sid, "en": by_id[sid]["en"], "vi": effective_text(by_id[sid], shortened),
                            "actual_sec": round(d["duration"], 2), "target_sec": round(d["slot"], 2),
                            "min_syllables": mn, "max_syllables": mx,
                        })
                    log.info("Viết đầy đủ hơn cho %d câu quá ngắn R<0.75 (vòng %d/%d) bằng %s...",
                             len(e_items), rnd, max_rounds, client.name)
                    res_e = expand(client, e_items, profile, root / "prompts")
                    for sid, text in res_e.items():
                        attempts[sid] = attempts.get(sid, 0) + 1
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

    use_prosody_dsp = bool(cfg_prosody and cfg_prosody.get("enabled", True))
    if use_prosody_dsp:
        from dub.prosody import apply_prosody_dsp

    timeline = []
    for p in placed:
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
            entry["pitch_st"] = p_seg.get("target_pitch_st", 0.0)
            entry["target_energy_db"] = p_seg.get("target_energy_db", 0.0)
        if durations.get(sid, 0) <= 0 or not base.exists():
            timeline.append(entry)
            continue
        src = base
        if use_prosody_dsp:
            out = fit_dir / f"{sid:04d}.prosody.wav"
            pitch_st = float(p_seg.get("target_pitch_st", 0.0)) if p_seg else 0.0
            arc = p_seg.get("energy_arc") if p_seg else None
            src = apply_prosody_dsp(base, out, speed=p["speed"], pitch_st=pitch_st,
                                    energy_arc=arc, cfg_prosody=cfg_prosody)
        else:
            target = durations[sid] / p["speed"]
            if p["speed"] > 1.01:
                got = _dur(src)
                if got > target * 1.02:  # vẫn dài hơn khung: atempo phần còn thiếu
                    out = fit_dir / f"{sid:04d}.atempo.wav"
                    time_stretch(src, out, got / target)
                    src = out
            elif p["speed"] < 0.99:
                out = fit_dir / f"{sid:04d}.atempo.wav"
                time_stretch(src, out, p["speed"])
                src = out
        entry["file"] = src.relative_to(work).as_posix()
        entry["duration"] = round(_dur(src), 3)
        timeline.append(entry)

    # Giai đoạn 5: Kiểm soát chất lượng tự động (Automatic Quality Control)
    from dub.qc import evaluate_timeline, format_qc_summary

    qc_cfg = cfg_align.get("qc", {}) if isinstance(cfg_align.get("qc"), dict) else {}
    qc_report = evaluate_timeline(timeline, rows, tts_index=index, cfg_qc=qc_cfg, cfg_tts_qc=cfg_tts.get("qc"))
    qc_by_id = {seg["id"]: seg for seg in qc_report["segments"]}
    for entry in timeline:
        q = qc_by_id.get(entry["id"])
        if q and q["manual_review"]:
            entry["manual_review"] = True
            entry["qc_issues"] = q["issues"]
    write_json(work / "qc_report.json", qc_report)
    write_json(work / "timeline.json", timeline)
    _report(work, timeline, by_id, shortened)
    log.info("%s", format_qc_summary(qc_report, by_id=by_id, limit=5))


def _dur(path: Path) -> float:
    wav, sr = read_wav(path)
    return wav.size / sr


def _report(work: Path, timeline: list[dict], by_id: dict, shortened: dict) -> None:
    lines = []
    for t in timeline:
        if t["notes"] or str(t["id"]) in shortened:
            r = by_id[t["id"]]
            tag = "; ".join(t["notes"] + (["đã rút gọn"] if str(t["id"]) in shortened else []))
            lines.append(f"[{fmt_time(r['start'])}] câu {t['id']}: {tag}\n  EN: {r['en']}\n  VI: {r['vi']}"
                         + (f"\n  Rút gọn: {shortened[str(t['id'])]['vi']}" if str(t["id"]) in shortened else ""))
    (work / "align_log.txt").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    speeds = [t["speed"] for t in timeline if t["file"]]
    drift = max((t["drift"] for t in timeline), default=0)
    log.info("Căn thời gian xong. Tốc độ đọc trung bình x%.2f, lớn nhất x%.2f, độ trễ lớn nhất %.2fs. "
             "%d câu cần xem lại trong align_log.txt.",
             sum(speeds) / max(1, len(speeds)), max(speeds, default=1), drift,
             sum(1 for t in timeline if any("quá trần" in n or "vượt" in n for n in t["notes"])))
