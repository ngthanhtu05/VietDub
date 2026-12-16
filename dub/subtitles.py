"""Đọc phụ đề .vtt (do người làm) và ghi phụ đề .srt."""

from __future__ import annotations

import html
import re
from pathlib import Path

_VTT_TIME = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})"
)
_PURE_SFX = re.compile(r"^\s*(?:\[[^\]]*\]|\([^)]*\)|♪[^♪]*♪?)+\s*$")
_INLINE_BRACKET = re.compile(r"\[[^\]]*\]")


def _to_sec(h: str | None, m: str, s: str, ms: str) -> float:
    return (int(h) if h else 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _clean_cue_text(lines: list[str]) -> str:
    text = " ".join(line.strip() for line in lines if line.strip())
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", "", text)  # bỏ thẻ VTT/HTML như <i>, <c>, <00:00:01.000>
    text = re.sub(r"^>+\s*", "", text)   # bỏ dấu đổi người nói ">> "
    if _PURE_SFX.match(text):
        return ""
    text = _INLINE_BRACKET.sub(" ", text)
    text = text.replace("♪", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if _PURE_SFX.match(text):
        return ""
    return text


def parse_vtt(path) -> list[dict]:
    """Đọc file WebVTT thành danh sách cue [{"start", "end", "text"}] sạch, đơn điệu theo thời gian."""
    raw = Path(path).read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
    cues: list[dict] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ts_idx is None:
            continue
        m = _VTT_TIME.search(lines[ts_idx])
        if not m:
            continue
        start = _to_sec(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _to_sec(m.group(5), m.group(6), m.group(7), m.group(8))
        if end <= start:
            continue
        text = _clean_cue_text(lines[ts_idx + 1:])
        if not text:
            continue
        if cues and cues[-1]["text"].lower() == text.lower() and start <= cues[-1]["end"] + 0.05:
            cues[-1]["end"] = max(cues[-1]["end"], end)
            continue
        cues.append({"start": round(start, 3), "end": round(end, 3), "text": text})
    # Tránh hai cue chồng thời gian lên nhau
    for i in range(len(cues) - 1):
        if cues[i]["end"] > cues[i + 1]["start"]:
            cues[i]["end"] = round(max(cues[i]["start"] + 0.05, cues[i + 1]["start"]), 3)
    return cues


def cues_to_asr(cues: list[dict], duration: float, language: str = "en", source: str = "subs_en.vtt") -> dict:
    """Chuyển danh sách cue VTT sang đúng định dạng asr.json (có mốc thời gian nội suy theo từng từ)."""
    segments = []
    for c in cues:
        tokens = c["text"].split()
        if not tokens:
            continue
        start, end = float(c["start"]), float(c["end"])
        span = max(0.05, end - start)
        weights = [len(tok) + 1 for tok in tokens]
        total_w = sum(weights)
        cur = start
        words = []
        for tok, w in zip(tokens, weights):
            step = span * (w / total_w)
            w_end = cur + step
            words.append({"start": round(cur, 3), "end": round(w_end, 3), "word": " " + tok, "p": 1.0})
            cur = w_end
        segments.append({"start": round(start, 3), "end": round(end, 3), "text": c["text"], "words": words})
    return {"language": language, "duration": float(duration), "model": "human_subtitles", "source": source,
            "segments": segments}


def srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(path, entries: list[tuple[float, float, str]]) -> None:
    """entries: [(start, end, text)] — text có thể nhiều dòng."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for i, (start, end, text) in enumerate(entries, 1):
        text = (text or "").strip()
        if not text:
            continue
        end = max(end, start + 0.3)
        blocks.append(f"{len(blocks) + 1}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")
