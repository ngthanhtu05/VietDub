"""Đọc phụ đề .vtt (do người làm), ghi phụ đề .srt và tách câu dài thành các phụ đề ngắn dễ đọc."""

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
    for start, end, text in entries:
        text = (text or "").strip()
        if not text:
            continue
        # Không kéo một câu ngắn sang câu kế tiếp khi ghi SRT.
        end = max(end, start + 0.001)
        blocks.append(f"{len(blocks) + 1}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")


# ---------------------------------------------------------------- tách câu dài thành nhiều phụ đề ngắn

LAYOUT_VERSION = 4  # Chỉ làm mới khâu mix khi thay quy tắc trình bày SRT.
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
    "bị", "không", "cái", "mỗi", "mọi", "bên", "trên", "dưới", "vẫn", "chưa", "cũng", "từng", "vừa", "ở",
    "a", "an", "the", "of", "to", "for", "in", "on", "at", "by", "with", "from", "into", "as", "my", "your",
    "our", "their", "its", "is", "are", "was", "were", "be", "will", "can", "very",
}
# Các cặp thường gặp trong lời nói và video công nghệ. Dấu câu vẫn kết thúc cụm.
_PAIRS = {
    "chúng ta", "chúng tôi", "chúng mình", "các bạn", "có thể", "bởi vì", "thay vì", "so với",
    "như vậy", "đầu tiên", "ví dụ", "thực tế", "hiện tại", "trước đây", "bây giờ", "thời gian",
    "thời điểm", "bắt đầu", "kết thúc", "thay đổi", "sử dụng", "làm việc", "công việc", "vấn đề",
    "giải pháp", "kết quả", "thị trường", "tuyển dụng", "công ty", "danh sách", "biểu đồ", "dữ liệu",
    "thông tin", "phần mềm", "phần cứng", "mã nguồn", "công nghệ", "kỹ sư", "lập trình", "trình viên",
    "hệ thống", "hệ điều", "điều hành", "ứng dụng", "công cụ", "mô hình", "ngôn ngữ", "máy tính",
    "trí tuệ", "nhân tạo", "học máy", "học sâu", "tốc độ", "xử lý", "phát triển", "thiết kế",
    "giọng nói", "lồng tiếng", "phụ đề", "phần trăm", "triệu đồng", "tỷ đồng", "tỷ lệ", "số liệu",
    "huấn luyện", "trước khi", "sau khi", "phù hợp", "kế hoạch", "kinh tế", "xã hội", "giáo dục",
    "hố đen", "lỗ đen", "ngôi sao", "nhà thiên", "thiên văn", "vệ tinh", "lực hấp", "hấp dẫn",
    "thủy triều", "mặt trời", "trái đất", "hành tinh", "vũ trụ", "black hole", "black holes",
    "sun-like star", "sun-like stars", "tidal disruption",
    "thú vị", "thật sự", "chính là", "đứng trước", "cái vòi", "chú voi", "rất dài",
    "such as", "as well", "more than", "less than", "at least", "up to", "per cent",
}
_UNITS = {
    "%", "°c", "°f", "ms", "s", "hz", "khz", "mhz", "ghz", "kb", "mb", "gb", "tb", "w", "kw",
    "mm", "cm", "m", "km", "km/h", "g", "kg", "ml", "l", "usd", "vnd", "đồng", "đô", "triệu",
    "nghìn", "tỷ", "phần", "giây", "phút", "giờ", "ngày", "tuần", "tháng", "năm", "lần",
    "percent", "million", "billion", "seconds", "minutes", "hours", "years",
}
_NUMBER = re.compile(r"[+-]?\d+(?:[.,:/]\d+)*%?")


def _break_cost(tokens: list[str], i: int) -> float:
    """Chi phí ngắt ngay sau tokens[i]: rẻ nhất ở dấu kết câu, rồi dấu phẩy, rồi trước từ nối."""
    word = tokens[i].rstrip(_CLOSERS)
    following = tokens[i + 1].lstrip("\"'([“‘«").rstrip(_CLOSERS + ".,!?…;:")
    prev, nxt = word.lower(), following.lower()
    if tokens[i + 1][0] in ",.;:!?…)]”»" or word in {"(", "[", "“", "«"}:
        return 8.0
    if word.endswith(_SENT_END):
        return 0.0
    if word.endswith(_CLAUSE_END):
        return 0.15
    if (f"{prev} {nxt}" in _PAIRS
            or (_NUMBER.fullmatch(prev) and (nxt in _UNITS or _NUMBER.fullmatch(nxt)))
            or (prev in {"phần", "hơn", "khoảng", "gần", "than", "about", "$"} and _NUMBER.fullmatch(nxt))
            or (word[:1].isupper() and following[:1].isupper())):
        return 6.0
    if prev in _NO_BREAK_AFTER or prev in _BREAK_BEFORE:
        return 2.5
    if nxt in _BREAK_BEFORE:
        return 0.45
    return 1.0


def _line_end(tokens: list[str], start: int, width: int) -> int:
    """Vị trí sau từ cuối vừa dòng. Một từ quá dài vẫn chiếm trọn một dòng."""
    used = len(tokens[start])
    j = start + 1
    while j < len(tokens) and used + 1 + len(tokens[j]) <= width:
        used += 1 + len(tokens[j])
        j += 1
    return j


def _partition(tokens: list[str], n: int, width: int, lines: int = 1) -> list[list[str]]:
    """Chia thành n đoạn cân đối. Tính trước chỗ ngắt và sức chứa thật theo từng dòng."""
    total_tokens = len(tokens)
    n = max(1, min(n, total_tokens))
    if n == 1:
        return [list(tokens)]
    breaks = [0.0] + [_break_cost(tokens, i) for i in range(total_tokens - 1)]
    # Hai dòng 42 ký tự không nhất thiết chứa được 84 ký tự nếu không cắt đôi từ.
    fits = []
    for start in range(total_tokens):
        j = start
        for _ in range(lines):
            if j == total_tokens:
                break
            j = _line_end(tokens, j, width)
        fits.append(j)
    pre = [0]
    for tok in tokens:
        pre.append(pre[-1] + len(tok))

    def seg_len(a: int, b: int) -> int:
        return pre[b] - pre[a] + (b - a - 1)

    target = seg_len(0, total_tokens) / n

    inf = float("inf")
    best = [inf] * (total_tokens + 1)
    back = [[0] * (total_tokens + 1) for _ in range(n + 1)]
    best[0] = 0.0
    for k in range(1, n + 1):
        nxt = [inf] * (total_tokens + 1)
        for a in range(k - 1, total_tokens - (n - k)):
            if best[a] == inf:
                continue
            for j in range(a + 1, min(fits[a], total_tokens - (n - k)) + 1):
                cost = best[a] + breaks[a] + 4.0 * ((seg_len(a, j) - target) / target) ** 2
                if cost < nxt[j]:
                    nxt[j], back[k][j] = cost, a
        best = nxt
    parts: list[list[str]] = []
    j = total_tokens
    for k in range(n, 0, -1):
        a = back[k][j]
        parts.append(tokens[a:j])
        j = a
    return parts[::-1]


def _greedy_lines(tokens: list[str], max_chars: int) -> int:
    """Số dòng tối thiểu (xếp tham lam) để mọi dòng không quá max_chars ký tự."""
    lines = cur = 0
    while cur < len(tokens):
        cur = _line_end(tokens, cur, max_chars)
        lines += 1
    return lines


def wrap_lines(text: str, max_chars: int = 42) -> str:
    """Ngắt một phụ đề thành các dòng cân đối không quá max_chars ký tự (ưu tiên ngắt sau dấu câu)."""
    tokens = str(text or "").split()
    joined = " ".join(tokens)
    if len(joined) <= max_chars or len(tokens) < 2:
        return joined
    parts = _partition(tokens, _greedy_lines(tokens, max_chars), max_chars)
    return "\n".join(" ".join(p) for p in parts)


def _fit_width(tokens: list[str], width: int, lines: int) -> int:
    """Nếu thiếu thời gian chuyển phụ đề, nới dòng ít nhất có thể để vẫn đủ chỗ."""
    if _greedy_lines(tokens, width) <= lines:
        return width
    high = len(" ".join(tokens))
    while width < high:
        mid = (width + high) // 2
        if _greedy_lines(tokens, mid) <= lines:
            high = mid
        else:
            width = mid + 1
    return width


def _bounds(start: float, end: float, speech_end: float, weights: list[int], min_dur: float) -> list[float]:
    """Mốc chuyển giữa các phần, chia theo số ký tự trong lúc đang nói; phần cuối giữ tới end."""
    total = sum(w + 1 for w in weights)
    out, acc = [start], 0
    for i, w in enumerate(weights[:-1], 1):
        acc += w + 1
        ideal = start + (speech_end - start) * acc / total
        latest = speech_end - (len(weights) - i) * min_dur
        out.append(round(min(latest, max(out[-1] + min_dur, ideal)), 3))
    out.append(end)
    return out


def _plan_cues(start: float, end: float, speech_end: float | None, token_lists: list[list[str]],
               max_chars: int, max_lines: int, min_dur: float) -> tuple[list[float], list[list[list[str]]]]:
    """Chọn số phần chung cho mọi thứ tiếng (không phần nào hiện ngắn hơn min_dur) và chia câu."""
    if max_chars < 1 or max_lines < 1 or min_dur < 0:
        raise ValueError("Số dòng và số ký tự phải dương, thời lượng tối thiểu không được âm.")
    s_end = end if speech_end is None else max(start, min(end, float(speech_end)))
    # SRT chỉ chính xác tới mili giây, kể cả khi tắt giới hạn thời lượng.
    min_dur = max(0.001, min_dur)
    limit = min(min(map(len, token_lists)), int((s_end - start) / min_dur + 1e-9))
    needed = max((_greedy_lines(t, max_chars) + max_lines - 1) // max_lines for t in token_lists)
    n = max(1, min(needed, limit))
    parts = [_partition(t, n, _fit_width(t, max_chars, n * max_lines), max_lines) for t in token_lists]

    # Khi xếp vừa khít, mọi cách chia n khung đều có thể cắt giữa một cụm.
    # Chỉ thêm một khung nếu còn đủ thời gian nói và thực sự bớt chỗ cắt xấu.
    def broken_phrases(plan):
        return sum(_break_cost([left[-1], right[0]], 0) >= 6
                   for chunks in plan for left, right in zip(chunks, chunks[1:]))

    if 1 < n < limit and (broken := broken_phrases(parts)):
        alternative = [_partition(t, n + 1, max_chars, max_lines) for t in token_lists]
        if broken_phrases(alternative) < broken:
            parts = alternative
    bounds = _bounds(start, end, s_end, [len(" ".join(p)) for p in parts[0]], min_dur)
    return bounds, parts


def _wrap_part(tokens: list[str], max_chars: int, max_lines: int) -> str:
    return wrap_lines(" ".join(tokens), _fit_width(tokens, max_chars, max_lines))


def split_cue(start: float, end: float, text: str, max_chars: int = 42, max_lines: int = 2,
              min_dur: float = 1.2, speech_end: float | None = None) -> list[tuple[float, float, str]]:
    """Tách một câu thành các phụ đề nối liền nhau, mỗi phụ đề tối đa max_lines dòng × max_chars ký tự.

    Thời điểm chuyển chia theo số ký tự trong khoảng đang nói [start, speech_end]; phụ đề cuối giữ tới end.
    Không tạo phụ đề hiện ngắn hơn min_dur giây (khi đó chấp nhận dòng dài hơn)."""
    tokens = str(text or "").split()
    if not tokens:
        return []
    bounds, (parts,) = _plan_cues(start, end, speech_end, [tokens], max_chars, max_lines, min_dur)
    return [(bounds[k], bounds[k + 1], _wrap_part(p, max_chars, max_lines)) for k, p in enumerate(parts)]


def split_bilingual_cue(start: float, end: float, vi: str, en: str, max_chars: int = 42, lines_per_lang: int = 1,
                        min_dur: float = 1.2, speech_end: float | None = None, *, wrap_overflow: bool = False
                        ) -> list[tuple[float, float, str, str]]:
    """Tách câu song ngữ thành các phụ đề (start, end, phần Việt, phần Anh) cùng số phần cho hai thứ tiếng."""
    vi_tokens, en_tokens = str(vi or "").split(), str(en or "").split()
    if not vi_tokens:
        return []
    if not en_tokens:
        return [(a, b, t, "") for a, b, t in split_cue(start, end, vi, max_chars, lines_per_lang, min_dur, speech_end)]
    bounds, (vi_parts, en_parts) = _plan_cues(start, end, speech_end, [vi_tokens, en_tokens],
                                              max_chars, lines_per_lang, min_dur)
    def render(tokens: list[str]) -> str:
        # Chia khung theo thời gian nói trước. Chỉ xuống thêm dòng khi không còn
        # đủ thời gian cho khung tiếp theo, giữ chung mốc Việt–Anh và đủ chữ.
        if wrap_overflow:
            return wrap_lines(" ".join(tokens), max_chars)
        return _wrap_part(tokens, max_chars, lines_per_lang)

    return [
        (bounds[k], bounds[k + 1], render(v), render(e))
        for k, (v, e) in enumerate(zip(vi_parts, en_parts))
    ]
