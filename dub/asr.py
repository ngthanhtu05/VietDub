"""Khâu 3 — nhận dạng giọng nói bằng faster-whisper (hoặc dùng phụ đề tiếng Anh do người làm nếu có)."""

from __future__ import annotations

import tempfile
import time
from itertools import pairwise
from pathlib import Path

from dub.subtitles import cues_to_asr, parse_vtt
from dub.utils import (
    cuda_available,
    free_gpu,
    log,
    media_duration,
    read_json,
    run_ffmpeg,
    setup_cuda_dlls,
    write_json,
)


def load_whisper(model: str, device: str = "cuda", compute_type: str = "int8_float16"):
    setup_cuda_dlls()
    from faster_whisper import WhisperModel

    if device == "cuda" and not cuda_available():
        log.warning("Không thấy GPU CUDA, Whisper chạy trên CPU (chậm hơn nhiều).")
        device = "cpu"
    if device == "cpu" and "float16" in compute_type:
        compute_type = "int8"
    log.info("Nạp Whisper %s (%s, %s)...", model, device, compute_type)
    t0 = time.perf_counter()
    loaded = WhisperModel(model, device=device, compute_type=compute_type)
    log.info("Đã nạp xong Whisper %s sau %.1fs.", model, time.perf_counter() - t0)
    return loaded


def build_initial_prompt(cfg: dict, meta: dict | None = None) -> str | None:
    """Ghép tiêu đề video với câu mồi giữ dấu câu cho Whisper."""
    parts = []
    if cfg.get("hint_from_meta", True):
        title = ((meta or {}).get("title") or "").strip()
        if title:
            parts.append(title.rstrip(".!?") + ".")
    base = (cfg.get("initial_prompt") or "").strip()
    if base:
        parts.append(base)
    if not parts:
        return None
    prompt = " ".join(parts)
    return prompt[:350]


def _try_human_subtitles(work: Path, cfg: dict, meta: dict) -> dict | None:
    if not cfg.get("use_human_subtitles", True):
        return None
    vtt = work / "subs_en.vtt"
    if not vtt.exists():
        return None
    try:
        cues = parse_vtt(vtt)
    except Exception as exc:  # noqa: BLE001
        log.warning("Không đọc được %s (%s); chuyển sang Whisper.", vtt.name, exc)
        return None
    n_words = sum(len(c["text"].split()) for c in cues)
    duration = float(meta.get("duration") or 0.0)
    if duration <= 0 and (work / "audio.wav").exists():
        duration = media_duration(work / "audio.wav")
    min_words = 15 if duration >= 120 else 3
    if n_words < min_words:
        log.warning("Phụ đề %s quá ít lời (%d từ); chuyển sang Whisper.", vtt.name, n_words)
        return None
    return cues_to_asr(cues, duration=duration, language=cfg.get("language") or "en", source=vtt.name)


def _transcribe(model, audio: Path, cfg: dict, initial_prompt: str | None = None) -> dict:
    from tqdm import tqdm

    log.info("Đang chạy Whisper nhận dạng giọng nói (%s)...", audio.name)
    segments, info = model.transcribe(
        str(audio),
        language=cfg.get("language") or None,
        beam_size=int(cfg.get("beam_size", 5)),
        word_timestamps=True,
        vad_filter=bool(cfg.get("vad_filter", True)),
        condition_on_previous_text=bool(cfg.get("condition_on_previous_text", True)),
        initial_prompt=initial_prompt,
    )
    out = []
    done = 0.0
    with tqdm(total=round(info.duration), unit="s", desc="Nhận dạng", leave=False) as bar:
        for seg in segments:
            words = [
                {"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word,
                 "p": round(w.probability, 3)}
                for w in (seg.words or [])
            ]
            out.append({"start": round(seg.start, 3), "end": round(seg.end, 3), "text": seg.text.strip(),
                        "words": words})
            bar.update(max(0, round(seg.end) - round(done)))
            done = seg.end
    return {"language": info.language, "duration": info.duration, "segments": out}


def suspect_segments(segments: list[dict], spans: list[dict]) -> dict[int, dict]:
    """Không bỏ câu chỉ vì lặp từ, thiếu VAD hay độ tin cậy thấp."""
    suspects = {}
    for i, s in enumerate(segments):
        words = s.get("words") or []
        n = len(words)
        if not n:
            continue
        start, end = words[0]["start"], words[-1]["end"]
        dense = n >= 3 and end - start < n / 9
        collapsed = sum(w["end"] - w["start"] <= 0.015 for w in words) >= n / 2
        low = sum(w.get("p", 1) for w in words) / n < 0.45
        outside = bool(spans) and not any(sp["start"] < end and sp["end"] > start for sp in spans)
        text = s.get("text", "").strip(" .!?…").casefold()
        repeat = bool(text) and any(
            0 <= j < len(segments) and segments[j].get("text", "").strip(" .!?…").casefold() == text
            and abs(segments[j]["start"] - s["start"]) < 2 for j in (i - 1, i + 1)
        )
        brief = n <= 2 and end - start < .18
        repeated_tail = repeat and i >= len(segments) - 3
        retry = dense or (outside and (repeat or low))
        if retry or brief or repeated_tail:
            reasons = [name for flag, name in ((dense, "dày từ"), (collapsed, "mốc từ trùng"),
                       (brief, "đoạn quá ngắn"),
                       (repeat, "lặp"), (outside, "ngoài vùng thoại"), (low, "độ tin cậy thấp")) if flag]
            suspects[i] = {"start": start, "end": end, "text": s.get("text", ""), "reasons": reasons,
                           "retry": retry,
                           "quarantine": dense and collapsed and (repeat or low or outside or n >= 6)}
    return suspects


def _retry_clip(model, audio: Path, cfg: dict, start: float, end: float) -> list[dict]:
    """Nhận dạng độc lập một đoạn rồi trả mốc từ về thời gian của video."""
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "retry.wav"
        run_ffmpeg(["-ss", str(start), "-i", audio, "-t", str(end - start),
                    "-ar", "16000", "-ac", "1", clip], "cắt đoạn nhận dạng lại")
        retry = _transcribe(model, clip, {**cfg, "condition_on_previous_text": False})
    return [{**word, "start": round(start + word["start"], 3), "end": round(start + word["end"], 3)}
            for seg in retry["segments"] for word in seg["words"]]


def _gap_windows(audio: Path, result: dict) -> list[tuple[int, float, float]]:
    """Tìm khoảng chưa có từ nhưng còn tín hiệu rõ trên giọng đã tách."""
    import numpy as np
    import soundfile as sf

    # Một đoạn Whisper có thể chứa hai từ cách nhau hàng phút sau khi lọc VAD.
    occupied = []
    for i, seg in enumerate(result["segments"]):
        words = result.get("retry_words", {}).get(str(i)) or seg.get("words") or [seg]
        occupied.extend((word["start"], word["end"]) for word in words)
    cursor = 0.0
    windows = []
    with sf.SoundFile(str(audio)) as src:
        sr = src.samplerate
        frame = max(1, sr // 10)
        total = min(result["duration"], len(src) / sr)
        for start, end in [*sorted(occupied), (total, total)]:
            left, right = cursor, min(start, total)
            cursor = max(cursor, end)
            if right - left < 8:
                continue
            # Đọc tối đa 25 giây mỗi lượt. Trừ DC bằng độ lệch chuẩn từng khung 100 ms.
            src.seek(round(left * sr))
            levels = []
            remaining = int((right - left) * sr) // frame
            while remaining:
                count = min(remaining, 250)
                block = src.read(count * frame, dtype="float32")
                if block.ndim > 1:
                    block = block.mean(axis=1)
                levels.extend(block.reshape(count, frame).std(axis=1))
                remaining -= count
            active = np.flatnonzero(np.asarray(levels) >= 0.02)
            # Không nối qua 2 giây yên lặng. Ưu tiên khoảng có nhiều tiếng nhất.
            for group in np.split(active, np.flatnonzero(np.diff(active) > 21) + 1):
                lower = left
                while len(group) >= 20:
                    cut = len(group)
                    upper = right
                    if group[-1] - group[0] >= 250:
                        # Ưu tiên cắt ở khoảng nghỉ thay vì giữa từ.
                        dist = group[:-1] - group[0]
                        cut = 1 + int(np.argmax(np.where((dist >= 120) & (dist < 250), np.diff(group), -1)))
                        upper = left + (int(group[cut - 1]) + 1 + int(group[cut])) * frame / (2 * sr)
                    a = max(lower, left + int(group[0]) * frame / sr - .55)
                    b = min(upper, left + (int(group[cut - 1]) + 1) * frame / sr + .55)
                    windows.append((cut, round(a, 3), round(b, 3)))
                    group, lower = group[cut:], upper
    return sorted(windows, key=lambda item: -item[0])


def _reliable_gap(words: list[dict], start: float, end: float) -> bool:
    """Loại kết quả tràn mốc, quá dày hoặc lặp cùng một cụm trên nền nhạc."""
    tokens = [w["word"].strip(" .,!?…").casefold() for w in words]
    if len(set(tokens) - {""}) < 3:
        return False
    for size in range(1, min(8, len(tokens) // 3) + 1):
        # Một vài từ lặp để nhấn trong câu dài vẫn có thể là lời nói thật.
        repeats = max(3, (len(tokens) + 2 * size - 1) // (2 * size))
        width = size * repeats
        if any(tokens[i:i + width] == tokens[i:i + size] * repeats for i in range(len(tokens) - width + 1)):
            return False
    return (all(start <= w["start"] < w["end"] <= end for w in words)
            and all(a["end"] <= b["start"] for a, b in pairwise(words))
            and words[-1]["end"] - words[0]["start"] >= len(words) / 8
            and sum(w.get("p", 0) for w in words) / len(words) >= .70)


def _recover_gaps(model, audio: Path, cfg: dict, result: dict, limit: int) -> None:
    """Chỉ bỏ lọc VAD trên các đoạn cần đối chiếu. Không thay từ của lượt đầu."""
    if limit <= 0 or audio.name != "vocals.wav" or not cfg.get("vad_filter", True):
        return
    try:
        windows = _gap_windows(audio, result)
    except (OSError, RuntimeError, ValueError) as exc:
        log.warning("Không đo được khoảng trống trên giọng đã tách. %s", exc)
        return
    for _, start, end in sorted(windows[:limit], key=lambda item: item[1]):
        try:
            words = _retry_clip(model, audio, {**cfg, "vad_filter": False}, start, end)
        except (OSError, RuntimeError, ValueError) as exc:
            log.warning("Chưa nhận dạng được khoảng %.2f–%.2f giây. %s", start, end, exc)
            words = []
        result.setdefault("gap_reviews", []).append({
            "start": start, "end": end, "words": words if _reliable_gap(words, start, end) else [],
        })
    if result.get("gap_reviews"):
        count = sum(len(g["words"]) for g in result["gap_reviews"])
        log.info("Đã rà %d khoảng trống, bổ sung %d từ. Hãy nghe lại ở lượt ①.", len(result["gap_reviews"]), count)


def _retry_suspects(model, audio: Path, cfg: dict, result: dict, spans: list[dict]) -> None:
    """Nhận dạng lại cục bộ, bỏ ngữ cảnh cũ. Giữ nguyên segments gốc để có thể phục hồi."""
    segments = result["segments"]
    suspects = suspect_segments(segments, spans)
    candidates = [i for i, item in suspects.items() if item["retry"]]
    limit = max(0, int(cfg.get("review_retries", 8)))
    for i in candidates[:limit]:
        s = segments[i]
        start = max(s["start"] - 0.6, segments[i - 1]["end"] if i else 0)
        end = min(s["end"] + 0.6, segments[i + 1]["start"] if i + 1 < len(segments) else result["duration"])
        if not 0.5 <= end - start <= 15:
            continue
        try:
            words = _retry_clip(model, audio, cfg, start, end)
            if not words or words[-1]["end"] > end + 0.001 or words[0]["start"] < start - 0.001:
                continue
            if words[-1]["end"] - words[0]["start"] < max(0.15, len(words) / 8):
                continue
            if sum(w.get("p", 0) for w in words) / len(words) < 0.7:
                continue
            if spans and not any(sp["start"] < words[-1]["end"] and sp["end"] > words[0]["start"] for sp in spans):
                continue
            result.setdefault("retry_words", {})[str(i)] = words
        except (RuntimeError, OSError, ValueError) as exc:
            log.warning("Không nhận dạng lại được đoạn %.2fs (%s), giữ kết quả kiểm tra ban đầu.", start, exc)
    _recover_gaps(model, audio, cfg, result, limit - len(candidates))


def run(work: Path, cfg: dict) -> None:
    from dub.vad import run_vad, snap_segments_to_vad

    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    vad_cfg = cfg.get("vad", {}) if isinstance(cfg.get("vad"), dict) else {}
    vocals = work / "stems" / "vocals.wav"
    asr_audio = vocals if (cfg.get("use_vocals", True) and vocals.exists()) else (work / "audio.wav")
    vad_data = run_vad(work, vad_cfg, audio=asr_audio)
    vad_spans = vad_data.get("speech_segments") or []
    snap_max = float(vad_cfg.get("snap_max_shift", 0.25))

    sub_result = _try_human_subtitles(work, cfg, meta)
    if sub_result is not None:
        if vad_spans and snap_max > 0:
            sub_result["segments"] = snap_segments_to_vad(sub_result["segments"], vad_spans, max_shift=snap_max)
        write_json(work / "asr.json", sub_result)
        n_words = sum(len(s["words"]) for s in sub_result["segments"])
        log.info("Dùng phụ đề tiếng Anh có sẵn (subs_en.vtt), bỏ qua Whisper: %d đoạn, %d từ.",
                 len(sub_result["segments"]), n_words)
        return

    prompt = build_initial_prompt(cfg, meta)

    device = cfg.get("device", "cuda")
    compute = cfg.get("compute_type", "int8_float16")
    name = cfg.get("model", "large-v3-turbo")
    model = None
    try:
        try:
            model = load_whisper(name, device, compute)
            result = _transcribe(model, asr_audio, cfg, initial_prompt=prompt)
        except RuntimeError as exc:
            if device == "cpu":
                raise
            log.warning("Whisper lỗi trên GPU (%s); thử lại trên CPU.", str(exc).splitlines()[0])
            model = None
            free_gpu()
            model = load_whisper(name, "cpu", "int8")
            result = _transcribe(model, asr_audio, cfg, initial_prompt=prompt)
        if vad_spans and snap_max > 0:
            result["segments"] = snap_segments_to_vad(result["segments"], vad_spans, max_shift=snap_max)
        _retry_suspects(model, asr_audio, cfg, result, vad_spans)
    finally:
        model = None
        free_gpu()
    result["model"] = name
    result["audio_source"] = asr_audio.name
    write_json(work / "asr.json", result)
    n_words = sum(len(s["words"]) for s in result["segments"])
    log.info("Nhận dạng xong. Lượt đầu có %d đoạn, %d từ.", len(result["segments"]), n_words)
