"""Đọc phụ đề .vtt (do người làm), ghi phụ đề .srt và tách câu dài thành các phụ đề ngắn dễ đọc."""

from __future__ import annotations

import html
import math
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


# ---------------------------------------------------------------- tách câu dài thành nhiều phụ đề ngắn

_SENT_END = (".", "?", "!", "…")
_CLAUSE_END = (",", ";", ":", "—", "–")
_CLOSERS = "\"')]”’»"
# Ngắt ngay TRƯỚC từ nối nghe tự nhiên ("..., | và ...", "... | như TensorFlow")
_BREAK_BEFORE = {
    "và", "nhưng", "mà", "vì", "nên", "để", "khi", "nếu", "thì", "rồi", "hay", "hoặc", "còn", "tuy", "do",
    "bởi", "nhờ", "như",
    "and", "but", "so", "because", "which", "that", "or", "when", "if", "while", "although", "like", "such",
}
# Từ phải đi liền với từ phía sau: tránh để chúng nằm cuối dòng/cuối phụ đề
_NO_BREAK_AFTER = {
    "các", "những", "một", "của", "cho", "với", "trong", "từ", "về", "là", "rất", "đã", "sẽ", "đang", "được",
    "bị", "không", "cái", "mỗi", "mọi", "bên", "trên", "dưới",
    "a", "an", "the", "of", "to", "for", "in", "on", "at", "by", "with", "from", "into", "as", "my", "your",
    "our", "their", "its", "is", "are", "was", "were", "be", "will", "can", "very",
}


def _break_cost(tokens: list[str], i: int) -> float:
    """Chi phí ngắt ngay sau tokens[i]: rẻ nhất ở dấu kết câu, rồi dấu phẩy, rồi trước từ nối."""
    word = tokens[i].rstrip(_CLOSERS)
    nxt = tokens[i + 1].lower().strip(_CLOSERS + "\"'(“‘«")
    if word.endswith(_SENT_END):
        return 0.0
    if word.endswith(_CLAUSE_END):
        return 0.15
    if nxt in _BREAK_BEFORE:
        return 0.45
    if word.lower() in _NO_BREAK_AFTER:
        return 2.0
    return 1.0


def _partition(tokens: list[str], n: int, cap: int) -> list[list[str]]:
    """Chia tokens thành n đoạn liền nhau (quy hoạch động): cân độ dài, ưu tiên ngắt ở dấu câu/từ nối,
    và cố giữ mỗi đoạn không quá cap ký tự."""
    total_tokens = len(tokens)
    n = max(1, min(n, total_tokens))
    if n == 1:
        return [list(tokens)]
    pre = [0]
    for tok in tokens:
        pre.append(pre[-1] + len(tok))

    def seg_len(a: int, b: int) -> int:
        return pre[b] - pre[a] + (b - a - 1)

    target = seg_len(0, total_tokens) / n

    def seg_cost(a: int, b: int) -> float:
        length = seg_len(a, b)
        cost = 4.0 * ((length - target) / max(target, 1.0)) ** 2
        if length > cap:
            cost += 100.0 + (length - cap)
        return cost

    inf = float("inf")
    best = [[inf] * (total_tokens + 1) for _ in range(n + 1)]
    back = [[0] * (total_tokens + 1) for _ in range(n + 1)]
    best[0][0] = 0.0
    for k in range(1, n + 1):
        for j in range(k, total_tokens - (n - k) + 1):
            for a in range(k - 1, j):
                if best[k - 1][a] == inf:
                    continue
                cost = best[k - 1][a] + seg_cost(a, j) + (_break_cost(tokens, a - 1) if a > 0 else 0.0)
                if cost < best[k][j]:
                    best[k][j], back[k][j] = cost, a
    parts: list[list[str]] = []
    j = total_tokens
    for k in range(n, 0, -1):
        a = back[k][j]
        parts.append(tokens[a:j])
        j = a
    return parts[::-1]


def _greedy_lines(tokens: list[str], max_chars: int) -> int:
    """Số dòng tối thiểu (xếp tham lam) để mọi dòng không quá max_chars ký tự."""
    lines, cur = 0, -1
    for tok in tokens:
        if cur >= 0 and cur + 1 + len(tok) <= max_chars:
            cur += 1 + len(tok)
        else:
            lines += 1
            cur = len(tok)
    return lines


def wrap_lines(text: str, max_chars: int = 42) -> str:
    """Ngắt một phụ đề thành các dòng cân đối không quá max_chars ký tự (ưu tiên ngắt sau dấu câu)."""
    tokens = str(text or "").split()
    joined = " ".join(tokens)
    if len(joined) <= max_chars or len(tokens) < 2:
        return joined
    n = max(2, math.ceil(len(joined) / max_chars))
    parts = _partition(tokens, n, max_chars)
    while n < len(tokens) and any(len(" ".join(p)) > max_chars for p in parts):
        n += 1
        parts = _partition(tokens, n, max_chars)
    return "\n".join(" ".join(p) for p in parts)


def _needed_parts(tokens: list[str], max_chars: int, max_lines: int, limit: int) -> int:
    """Số phụ đề ít nhất để mỗi phần xếp vừa max_lines dòng (không vượt limit)."""
    cap = max_chars * max_lines
    n = max(1, math.ceil(len(" ".join(tokens)) / cap))
    while n < limit:
        if all(_greedy_lines(p, max_chars) <= max_lines for p in _partition(tokens, n, cap)):
            return n
        n += 1
    return max(1, limit)


def _bounds(start: float, end: float, speech_end: float, weights: list[int]) -> list[float]:
    """Mốc chuyển giữa các phần, chia theo số ký tự trong lúc đang nói; phần cuối giữ tới end."""
    total = sum(w + 1 for w in weights)
    out, acc = [start], 0
    for w in weights[:-1]:
        acc += w + 1
        out.append(round(start + (speech_end - start) * acc / total, 3))
    out.append(end)
    return out


def _plan_cues(start: float, end: float, speech_end: float | None, token_lists: list[list[str]],
               max_chars: int, max_lines: int, min_dur: float) -> tuple[list[float], list[list[list[str]]]]:
    """Chọn số phần chung cho mọi thứ tiếng (không phần nào hiện ngắn hơn min_dur) và chia câu."""
    s_end = end if speech_end is None else max(start, min(end, float(speech_end)))
    limit = min(len(t) for t in token_lists)
    if min_dur > 0:
        limit = min(limit, int((s_end - start) / min_dur + 1e-9))
    limit = max(1, limit)
    n = max(_needed_parts(t, max_chars, max_lines, limit) for t in token_lists)
    cap = max_chars * max_lines
    while True:
        parts = [_partition(t, n, cap) for t in token_lists]
        bounds = _bounds(start, end, s_end, [len(" ".join(p)) for p in parts[0]])
        if n == 1 or all(b - a >= min_dur - 1e-6 for a, b in zip(bounds, bounds[1:])):
            return bounds, parts
        n -= 1


def split_cue(start: float, end: float, text: str, max_chars: int = 42, max_lines: int = 2,
              min_dur: float = 1.2, speech_end: float | None = None) -> list[tuple[float, float, str]]:
    """Tách một câu thành các phụ đề nối liền nhau, mỗi phụ đề tối đa max_lines dòng × max_chars ký tự.

    Thời điểm chuyển chia theo số ký tự trong khoảng đang nói [start, speech_end]; phụ đề cuối giữ tới end.
    Không tạo phụ đề hiện ngắn hơn min_dur giây (khi đó chấp nhận dòng dài hơn)."""
    tokens = str(text or "").split()
    if not tokens:
        return []
    bounds, (parts,) = _plan_cues(start, end, speech_end, [tokens], max_chars, max_lines, min_dur)
    return [(bounds[k], bounds[k + 1], wrap_lines(" ".join(p), max_chars)) for k, p in enumerate(parts)]


def split_bilingual_cue(start: float, end: float, vi: str, en: str, max_chars: int = 42, lines_per_lang: int = 1,
                        min_dur: float = 1.2, speech_end: float | None = None
                        ) -> list[tuple[float, float, str, str]]:
    """Tách câu song ngữ thành các phụ đề (start, end, phần Việt, phần Anh) cùng số phần cho hai thứ tiếng."""
    vi_tokens, en_tokens = str(vi or "").split(), str(en or "").split()
    if not vi_tokens:
        return []
    if not en_tokens:
        return [(a, b, t, "") for a, b, t in split_cue(start, end, vi, max_chars, lines_per_lang, min_dur, speech_end)]
    bounds, (vi_parts, en_parts) = _plan_cues(start, end, speech_end, [vi_tokens, en_tokens],
                                              max_chars, lines_per_lang, min_dur)
    return [
        (bounds[k], bounds[k + 1], wrap_lines(" ".join(v), max_chars), wrap_lines(" ".join(e), max_chars))
        for k, (v, e) in enumerate(zip(vi_parts, en_parts))
    ]
