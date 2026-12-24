"""Phát hiện giọng nói thực tế (Silero VAD) và quản lý khoảng nghỉ thông minh (Smart Pause).

Dùng trực tiếp model Silero VAD ONNX tích hợp sẵn trong `faster_whisper.vad` (nhẹ, chạy ~0.6s/2 phút
trên CPU, không chiếm VRAM GPU) để lấy timestamp lời nói thực tế thay vì chỉ tin vào mốc phụ đề.
"""

from __future__ import annotations

import itertools
from bisect import bisect_left
from pathlib import Path

from dub.utils import decode_audio, log, read_json

VAD_SR = 16000
CLAUSE_PUNCT = (",", ";", ":", "—", "–")
SENTENCE_PUNCT = (".", "?", "!")
CLOSERS = "\"')]”’»"


def detect_speech(audio_path: Path, cfg: dict | None = None) -> list[dict]:
    """Chạy Silero VAD trên file audio, trả về danh sách vùng có tiếng nói [{"start", "end"}] (giây)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    c = cfg or {}
    audio = decode_audio(audio_path, VAD_SR, mono=True)
    if audio.size == 0:
        return []
    opts = VadOptions(
        threshold=float(c.get("threshold", 0.5)),
        min_speech_duration_ms=int(c.get("min_speech_duration_ms", 120)),
        min_silence_duration_ms=int(c.get("min_silence_duration_ms", 180)),
        speech_pad_ms=int(c.get("speech_pad_ms", 40)),
        max_speech_duration_s=float("inf"),
    )
    raw = get_speech_timestamps(audio, opts, sampling_rate=VAD_SR)
    spans = [
        {"start": round(s["start"] / VAD_SR, 3), "end": round(s["end"] / VAD_SR, 3)}
        for s in raw
        if s["end"] > s["start"]
    ]
    return spans


def snap_segments_to_vad(segments: list[dict], speech_spans: list[dict], max_shift: float = 0.25) -> list[dict]:
    """Tinh chỉnh nhẹ mốc start/end của các đoạn ASR bám sát mép thoại thực tế từ Silero VAD.

    Chỉ dịch khi mép VAD gần nằm trong `max_shift` giây và không làm đảo ngược hoặc chồng lấn từ.
    """
    if not segments or not speech_spans or max_shift <= 0:
        return segments
    starts = [s["start"] for s in speech_spans]
    ends = [s["end"] for s in speech_spans]

    def _nearest(val: float, cands: list[float]) -> float | None:
        best, best_d = None, max_shift + 1e-9
        for c in cands:
            d = abs(c - val)
            if d <= best_d:
                best, best_d = c, d
        return best

    out = []
    n_segs = len(segments)
    for idx_s, seg in enumerate(segments):
        seg = dict(seg)
        prev_end = out[-1]["end"] if out else 0.0
        next_start = segments[idx_s + 1]["start"] if idx_s + 1 < n_segs else float("inf")
        words = [dict(w) for w in (seg.get("words") or [])]
        if words:
            ns = _nearest(words[0]["start"], starts)
            if ns is not None and prev_end <= ns < words[0]["end"] - 0.02:
                words[0]["start"] = round(ns, 3)
                seg["start"] = words[0]["start"]
            ne = _nearest(words[-1]["end"], ends)
            if ne is not None and words[-1]["start"] + 0.02 < ne <= next_start:
                words[-1]["end"] = round(ne, 3)
                seg["end"] = words[-1]["end"]
            seg["words"] = words
        else:
            ns = _nearest(seg["start"], starts)
            ne = _nearest(seg["end"], ends)
            s_new = round(ns, 3) if (ns is not None and ns >= prev_end) else seg["start"]
            e_new = round(ne, 3) if (ne is not None and ne <= next_start) else seg["end"]
            if e_new > s_new + 0.05:
                seg["start"], seg["end"] = s_new, e_new
        out.append(seg)
    return out


def vad_silence_between(t1: float, t2: float, speech_spans: list[dict] | None) -> float:
    """Tính tổng thời lượng im lặng thực tế (giây) theo Silero VAD tại ranh giới [t1, t2].

    Nếu có một khoảng lặng VAD đầy đủ (giữa hai vùng thoại liên tiếp) có tâm nằm sát ranh giới
    [t1 - 0.15, t2 + 0.15] (trường hợp timestamp từ hơi lấn nhẹ vào khoảng lặng), trả về độ dài
    khoảng lặng VAD thực tế đó.
    """
    if not speech_spans:
        return round(max(0.0, t2 - t1), 3)
    n = len(speech_spans)
    lo, hi = min(t1, t2) - 0.15, max(t1, t2) + 0.15
    if n >= 2:
        start_i = max(0, bisect_left(speech_spans, lo, key=lambda sp: sp["start"]) - 1)
        for idx in range(start_i, n - 1):
            g_start = speech_spans[idx]["end"]
            if g_start > hi:
                break
            g_end = speech_spans[idx + 1]["start"]
            if g_end <= g_start:
                continue
            mid = (g_start + g_end) * 0.5
            # Khi Silero bỏ sót nhiều câu, một khoảng trống dài có thể bao trùm
            # cả hai từ. Chỉ dùng trọn khoảng nếu hai mép còn gần mốc từ.
            if lo <= mid <= hi and g_start >= min(t1, t2) - .25 and g_end <= max(t1, t2) + .25:
                return round(g_end - g_start, 3)
    if t2 <= t1:
        return 0.0
    speech = 0.0
    pos = bisect_left(speech_spans, t1, key=lambda sp: sp["end"])
    for idx in range(pos, n):
        sp = speech_spans[idx]
        if sp["start"] >= t2:
            break
        speech += max(0.0, min(t2, sp["end"]) - max(t1, sp["start"]))
    return round(max(0.0, (t2 - t1) - speech), 3)


def speech_spans(work: Path) -> list[dict]:
    path = work / "vad.json"
    data = read_json(path) if path.is_file() else {}
    return (data.get("speech_segments") or []) if data.get("enabled", True) else []


def with_pauses(work: Path, rows: list[dict]) -> list[dict]:
    """Đo khoảng nghỉ trong mốc thoại gốc. Không dùng đoạn thiếu tín hiệu làm bằng chứng nghỉ."""
    spans = speech_spans(work)
    if not spans:
        return rows
    result = []
    for row in rows:
        start, end = row["start"], row["end"]
        parts = []
        first = bisect_left(spans, start, key=lambda s: s["end"])
        for i in range(first, len(spans)):
            if spans[i]["start"] >= end:
                break
            a, b = max(start, spans[i]["start"]), min(end, spans[i]["end"])
            if b > a:
                parts.append((a, b))
        slot = end - start
        active = sum(b-a for a, b in parts)
        if not parts or active < slot * .55:
            result.append(row)
            continue
        head = parts[0][0] - start
        tail = end - parts[-1][1]
        edges = {"source_head_ms": round(head * 1000), "voice_tail_ms": round(tail * 1000),
                 "voice_active_ms": round(min(slot, active) * 1000)}
        if slot < 1.5:
            result.append({**row, **edges})
            continue
        breaks = [(b, c) for (a, b), (c, d) in itertools.pairwise(parts)
                  if c-b >= .30 and min(b-a, d-c) >= .16]
        internal = sum(c-b for b, c in breaks)
        result.append({**row, **edges,
                       "source_tail_ms": round(min(1.2, tail)*1000) if tail >= .18 else 0,
                       "source_break_ms": round(internal*1000), "source_breaks": breaks})
    return result


def speech_slot(row: dict) -> float:
    """Thời lượng lời nói mục tiêu. Giới hạn cứng và mốc phát vẫn theo khung gốc."""
    slot = max(0.0, row["end"] - row["start"])
    reserve = (row.get("source_tail_ms", 0) + row.get("source_break_ms", 0)) / 1000
    return max(.65 * slot, slot - reserve)


def classify_pause(gap: float, prev_text: str = "", cfg_pause: dict | None = None) -> tuple[str, float]:
    """Phân loại khoảng nghỉ và trả về (loại, thời lượng mục tiêu tính bằng giây).

    Ngưỡng tham khảo:
      - clause (ngắt nhẹ cụm từ):     80 – 150 ms
      - comma (sau dấu phẩy):        150 – 300 ms
      - sentence (sau dấu chấm):     300 – 600 ms
      - topic_shift (chuyển ý/nhấn): 500 – 1000 ms (hoặc theo video gốc)
    """
    c = cfg_pause or {}
    g = max(0.0, float(gap))
    clean = (prev_text or "").strip().rstrip(CLOSERS)
    clause_min, clause_max = float(c.get("clause_min", 0.08)), float(c.get("clause_max", 0.15))
    comma_min, comma_max = float(c.get("comma_min", 0.15)), float(c.get("comma_max", 0.30))
    sent_min, sent_max = float(c.get("sentence_min", 0.30)), float(c.get("sentence_max", 0.60))
    topic_min = float(c.get("topic_min", 0.50))

    if clean.endswith(SENTENCE_PUNCT):
        if g >= max(topic_min, 0.55):
            return "topic_shift", round(g, 3)
        return "sentence", round(min(max(g, sent_min), sent_max), 3)
    if clean.endswith(CLAUSE_PUNCT):
        if g >= 0.85:
            return "topic_shift", round(g, 3)
        return "comma", round(min(max(g, comma_min), comma_max), 3)
    if g >= 0.85:
        return "topic_shift", round(g, 3)
    return "clause", round(min(max(g, clause_min), clause_max), 3)


def source_gap(sentence: dict, orig_gap: float, cfg: dict) -> float:
    """Dùng dấu câu gốc để giữ cùng ngân sách thời gian trước và sau khi dịch."""
    text = sentence.get("en") or sentence.get("text") or sentence.get("vi") or ""
    return smart_min_gap(text, orig_gap, cfg)


def smart_min_gap(prev_text: str, orig_gap: float, cfg_align: dict | None = None) -> float:
    """Khoảng nghỉ tối thiểu thông minh sau một câu dựa trên dấu câu và khoảng lặng gốc.

    Khi `smart_pause` chưa bật (hoặc không có trong cfg) sẽ trả về `min_gap` cố định như cũ.
    """
    c = cfg_align or {}
    base = float(c.get("min_gap", 0.18))
    if not c.get("smart_pause", False):
        return base
    pause_cfg = c.get("pause", {}) if isinstance(c.get("pause"), dict) else {}
    ptype, _ = classify_pause(orig_gap, prev_text, pause_cfg)
    g = max(0.0, float(orig_gap))
    if ptype == "clause":
        want = float(pause_cfg.get("clause_min", 0.10))
    elif ptype == "comma":
        want = float(pause_cfg.get("comma_min", 0.15))
    elif ptype == "sentence":
        want = float(pause_cfg.get("sentence_min", 0.28))
    else:  # topic_shift / nhấn mạnh
        want = min(float(pause_cfg.get("topic_min", 0.50)), max(base, g * 0.65))
    # Không đòi khoảng nghỉ lớn hơn nhiều so với khoảng nghỉ gốc thực tế (tránh đẩy trễ ở video nói nhanh)
    if g > 0:
        want = min(want, max(base, g * 0.85))
    else:
        want = min(want, base)
    return round(max(0.08, want), 3)


def run_vad(work: Path, cfg_vad: dict | None = None, *, audio: Path | None = None) -> dict:
    """Chạy Silero VAD trên audio.wav (hoặc stems/vocals.wav nếu có) và lưu work/vad.json."""
    from dub.utils import write_json

    c = cfg_vad or {}
    vocals = work / "stems" / "vocals.wav"
    audio = audio or (vocals if vocals.exists() else work / "audio.wav")
    disabled = {"enabled": False, "source": audio.name, "speech_segments": []}
    if not c.get("enabled", True) or not audio.exists():
        write_json(work / "vad.json", disabled)
        return disabled
    try:
        spans = detect_speech(audio, c)
    except Exception as exc:  # noqa: BLE001
        log.warning("Silero VAD không chạy được (%s); tiếp tục không dùng VAD.", exc)
        disabled["error"] = str(exc)
        write_json(work / "vad.json", disabled)
        return disabled
    speech_sec = round(sum(s["end"] - s["start"] for s in spans), 2)
    data = {"enabled": True, "source": audio.name, "speech_seconds": speech_sec, "speech_segments": spans}
    write_json(work / "vad.json", data)
    log.info("Silero VAD: phát hiện %d vùng thoại (tổng %.1fs giọng nói) từ %s.", len(spans), speech_sec, audio.name)
    return data
