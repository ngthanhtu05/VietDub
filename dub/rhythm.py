"""Gợi nhịp bằng dấu câu cho VieNeu. Không ghi ngược vào lời dịch hay phụ đề."""
from __future__ import annotations

import itertools
import re

VERSION = 4

# Chỉ xét ranh giới có từ nối rõ nghĩa. Không chia đều theo số tiếng.
_FOCUS = re.compile(r"(?:chứ không(?: phải)?|thay vì|đặc biệt là|quan trọng hơn là|"
                    r"điều quan trọng (?:nhất )?là|điểm mấu chốt là|điều cốt lõi là|"
                    r"mà còn|mà chính là|nhưng(?: mà)?|trong khi đó|mà không|"
                    r"với điều kiện là|đổi lại|đáng chú ý là)\b")
_CAUSE = re.compile(r"(?:bởi vì|vì vậy|do đó|chính vì thế|cho nên|tức là|nghĩa là|"
                    r"mặc dù|ngược lại|tuy nhiên|chẳng hạn như|nói cách khác|"
                    r"để (?:bạn|chúng ta|mình|họ|mọi người|đảm bảo)|"
                    r"vì (?!sao\b|thế nào\b|đâu\b)|bởi (?:nó|bạn|chúng ta|đây|mỗi|mọi))\b")
_PARALLEL = re.compile(r"(?:và|hoặc) (?:bạn|chúng ta|chúng mình|mình|họ|nó|mọi người|điều này) "
                       r"(?:có|sẽ|phải|cần|đã|cũng|vẫn|đều|không|chỉ)\b")
_PREFIX = re.compile(r"^(?:lưu ý rằng|hãy nhớ rằng|đặc biệt là|điều quan trọng nhất là|"
                     r"điểm mấu chốt là|nói cách khác|trên thực tế|chẳng hạn như|tóm lại)\b")
_BREAK = re.compile(r"[,;:!?…]$|[.](?:[”’»\"')]+)?$|^[—–]$")
_JOIN = re.compile(r"^(?:và|nhưng|hoặc|còn|cũng như|bởi vì|vì thế|nên|do đó|cùng với|cùng những|"
                   r"điều đó|nhờ vậy|tức là|nghĩa là|ví dụ|chẳng hạn)\b", re.IGNORECASE)
_PROTECTED = re.compile(
    r'"[^"]*"|“[^”]*”|«[^»]*»|\([^)]*\)|\[[^]]*\]|\x60[^\x60]*\x60|'
    r"\b(?:ý nghĩa|định nghĩa|ngữ nghĩa|l[ýí] do|nguyên do|có nghĩa|đồng nghĩa|"
    r"(?:một|những|các|từng|mỗi|vài|nhiều|hai|ba|bốn|năm|\d+) (?:điều|điểm|điều kiện)|"
    r"(?:chữ|(?:liên|cụm|cả|về|dùng|nhập|viết|là) từ) (?:nhưng|thì|vì|do|mà)|(?:thế|ấy|vậy) nhưng|"
    r"(?:đối|làm việc|so sánh) với điều kiện|(?:thay|bởi|chỉ|không phải) vì)\b", re.IGNORECASE)
_TENSE = re.compile(r"thì (?:hiện tại|quá khứ|tương lai|đơn|tiếp diễn|hoàn thành)\b", re.IGNORECASE)


def reading_time(row: dict) -> float:
    """Thời gian còn để phát âm. Không thay đổi khung căn WAV của câu."""
    if row.get("voice_active_ms") is not None:
        return row["voice_active_ms"] / 1000
    reserve = (row.get("source_head_ms", 0) + row.get("source_break_ms", 0)
               + row.get("voice_tail_ms", row.get("source_tail_ms", 0)))
    return max(0., round((row["end"] - row["start"]) * 1000) - reserve) / 1000


def phrasing(text: str, seconds: float) -> tuple[str, list[str]]:
    """Chỉ thêm dấu phẩy vào khoảng trắng, giữ nguyên chữ và mọi dấu có sẵn."""
    words = list(re.finditer(r"\S+", text))
    n = len(words)
    if n < 12 or seconds < 2.8 or n / seconds > 5.1:
        return text, []
    # Không suy đoán nhịp bên trong tên, mã, lời trích hoặc ngoặc.
    protected = [m.span() for m in _PROTECTED.finditer(text)]
    breaks = [i + 1 for i, w in enumerate(words[:-1]) if _BREAK.search(w[0])]
    # Dành tối thiểu hai giây mỗi nhịp. Tránh dồn thêm khoảng nghỉ vào
    # câu ngắn vốn đã ngắt nhiều lần hoặc có số và từ viết tắt đọc dài.
    limit = min(2 if n >= 28 else 1, int(seconds / 2) - len(breaks))
    if limit < 1:
        return text, []
    candidates = []
    for i in range(3, n - 5):
        pos = words[i].start()
        if any(a < pos < b for a, b in protected):
            continue
        head, tail = text[:pos].rstrip(), text[pos:]
        if not head[-1].isalnum() or not tail[0].isalpha() or tail[0].isupper():
            continue
        if _TENSE.match(tail):
            continue
        if any(abs(i - k) < 6 for k in breaks):
            continue
        if i <= 5 and (prefix := _PREFIX.match(text.lower())) and prefix.end() == len(head):
            rank, label = 4, "Sau cụm dẫn"
        elif i < 6:
            continue
        elif _FOCUS.match(tail):
            if tail.startswith("mà còn") and not re.search(r"\bkhông (?:chỉ|những)\b", head, re.IGNORECASE):
                continue
            rank, label = 3, "Nhấn ý tiếp theo"
        elif tail.startswith("thì ") and re.search(r"\b(?:nếu|khi|hễ|một khi|giả sử)\b[^.!?;]*$", head, re.IGNORECASE):
            rank, label = 3, "Tách điều kiện"
        elif _CAUSE.match(tail) and not re.search(r"\b(?:thay|chỉ|lý do|là|biết|hiểu|không|bởi|có)$", head, re.IGNORECASE):
            rank, label = 2, "Tách vế giải thích"
        elif _PARALLEL.match(tail) and i >= 8 and n - i >= 8:
            rank, label = 1, "Tách hai vế song song"
        else:
            continue
        candidates.append((rank, -abs(i - n / 2), i, label))

    if candidates:
        from dub.textnorm import count_syllables_bilingual, normalize_bilingual
        # Dành khoảng 180 ms cho mỗi dấu phẩy mới ở nhịp ước lượng 4,7 âm tiết/giây.
        syllables = count_syllables_bilingual(normalize_bilingual(text))
        spare_ms = round((seconds - syllables / 4.7) * 1000)
        limit = min(limit, spare_ms // 180)
        if limit < 1:
            return text, []
    chosen = {}
    for _, _, i, label in sorted(candidates, reverse=True):
        if any(abs(i - j) < 8 for j in chosen):
            continue
        chosen[i] = f"{label} sau “{' '.join(w[0] for w in words[i-3:i])}”"
        if len(chosen) == limit:
            break
    for i in sorted(chosen, reverse=True):
        offset = words[i-1].end()
        text = text[:offset] + "," + text[offset:]
    return text, [chosen[i] for i in sorted(chosen)]


def same_passage(left: dict, right: dict) -> bool:
    gap_ms = round((right["start"] - left["end"]) * 1000)
    gap_ms += left.get("voice_tail_ms", left.get("source_tail_ms", 0)) + right.get("source_head_ms", 0)
    return (left.get("speaker") == right.get("speaker") and not right.get("anchor")
            and left.get("pause_type") != "topic_shift" and -50 <= gap_ms <= 450)


def connect(rows: list[dict], segments: dict) -> None:
    """Lấy một phần nhiệt độ của hai câu kề, không lan dần sang câu thứ ba."""
    original = {key: seg["tts_temperature"] for key, seg in segments.items()}
    offsets = {key: 0. for key in segments}
    pairs = []
    for seg in segments.values():
        seg.pop("flow_next", None)
        seg.pop("flow_previous", None)
    simple = {"neutral", "explain", "continuation"}
    for left, right in itertools.pairwise(rows):
        a, b = str(left["id"]), str(right["id"])
        first, second = segments[a], segments[b]
        if not same_passage(left, right) or first["delivery"] not in simple or second["delivery"] not in simple:
            continue
        end = left["vi"].rstrip(" ”’»\"')")
        if end.endswith(("!", "?")) or right["vi"].rstrip(" ”’»\"')").endswith(("!", "?")):
            continue
        continuous = (first["delivery"] == "continuation" or end.endswith((",", ";", ":", "–", "—"))
                      or left.get("pause_type") in ("comma", "clause") or _JOIN.match(right["vi"]))
        # Hai câu giải thích sát giờ vẫn có thể kết thúc hai ý độc lập.
        if not continuous:
            continue
        delta = .22 * (original[b] - original[a])
        offsets[a] += delta
        offsets[b] -= delta
        pairs.append((a, b, delta))

    def adjusted(key, offset):
        return round(original[key] + max(-.03, min(.03, offset)), 2)

    for key, offset in offsets.items():
        if offset:
            segments[key]["tts_temperature"] = adjusted(key, offset)
    # Bỏ đóng góp từng cặp để tránh gắn nhãn do ảnh hưởng của câu thứ ba.
    for a, b, delta in pairs:
        if any(segments[k]["tts_temperature"] not in (original[k], adjusted(k, offsets[k] - d))
               for k, d in ((a, delta), (b, -delta))):
            segments[a]["flow_next"] = int(b)
            segments[b]["flow_previous"] = int(a)
