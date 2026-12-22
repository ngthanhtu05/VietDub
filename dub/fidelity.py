"""Đối chiếu các chi tiết dễ mất khi dịch hoặc rút gọn. Cảnh báo để người dịch xét lại."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from dub.textnorm import localize_numbers, number_parts, read_int

_SCALES = {"thousand": 1000, "nghìn": 1000, "ngàn": 1000, "million": 10**6, "triệu": 10**6,
           "billion": 10**9, "tỷ": 10**9, "tỉ": 10**9, "trillion": 10**12}
_UNITS = {
    "%": "%|percent|per cent|phần trăm", "ms": "milliseconds?|ms|mili-giây|mili giây",
    "s": "seconds?|secs?|s|giây", "min": "minutes?|mins?|phút", "h": "hours?|hrs?|giờ|tiếng",
    "KB": "kilobytes?|kb", "MB": "megabytes?|mb", "GB": "gigabytes?|gb", "TB": "terabytes?|tb",
    "GHz": "gigahertz|ghz", "MHz": "megahertz|mhz", "Hz": "hertz|hz",
    "USD": "usd|dollars?|đô la|đô|\\$", "×": "times|x|×|lần",
}
_SMALL = {s: i for i, s in enumerate((
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty").split())}
_SMALL.update({read_int(i): i for i in range(21)})
_NUMBER = re.compile(
    r"(?<![\w.])(?P<currency>\$)?(?P<num>-?\d+\s*/\s*[1-9]\d*(?![\d/])|-?\d+(?:[.,]\d+)*|" +
    "(?:" + "|".join(sorted(_SMALL, key=len, reverse=True)) + r")\b)"
    r"(?:\s+(?P<scale>" + "|".join(_SCALES) + r")\b)?"
    r"(?:\s*(?P<unit>" + "|".join(_UNITS.values()) + r")(?!\w))?(?!\w)", re.I,
)


def _value(token: str, vietnamese: bool) -> Decimal:
    if token in _SMALL:
        return Decimal(_SMALL[token])
    if "/" in token:
        a, b = token.split("/")
        return Decimal(a) / Decimal(b)
    whole, frac = number_parts(token.removeprefix("-"), vietnamese)
    sign = "-" if token.startswith("-") else ""
    return Decimal(sign + whole + ("." + frac if frac else ""))


def _measurements(text: str, vietnamese: bool) -> tuple[str, list]:
    result = []
    text = re.sub(r"\ba (?=thousand|million|billion|trillion)", "one ", text.lower())
    text = text.replace("−", "-")
    text = re.sub(r"(?<=\d)(%?)\s*[-–—]\s*(?=-?\d)", r"\1 " + ("đến " if vietnamese else "to "), text)
    for match in _NUMBER.finditer(text):
        num, scale, unit = match.group("num", "scale", "unit")
        if unit == "s" and re.search(r"(?:the|early|mid|late|in)\s*$", text[:match.start()], re.I) and re.fullmatch(r"(?:19|20)?\d0", num):
            unit = None
        # Không coi "one of", "một", "năm" trong văn xuôi là số liệu độc lập.
        if num in _SMALL and not (scale or unit or match["currency"]):
            continue
        if num.count(".") + num.count(",") > 1 and not re.fullmatch(r"-?[1-9]\d{0,2}(?:[.,]\d{3})+", num):
            if not re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:\.\d{3})+,\d+", num):
                continue  # phiên bản, địa chỉ IP
        value = _value(num, vietnamese) * _SCALES.get(scale, 1)
        canonical = next((k for k, p in _UNITS.items() if re.fullmatch(p, unit or "")), None)
        result.append((value, "USD" if match["currency"] else canonical, match[0], match.start(), match.end()))
    return text, result


def quantities(text: str, vietnamese: bool) -> list[tuple]:
    return [m[:3] for m in _measurements(text, vietnamese)[1]]


# Giữ cả cụm model + phiên bản, tên file và đối số lệnh. Không coi mọi từ viết hoa là tên riêng.
_TECH = re.compile(
    r"(?<![\w-])(?:--[\w-]+(?:=[\w.-]+)?|"
    r"(?:git|npm|pnpm|pip|yarn|docker|kubectl|cargo)\s+(?:install|add|build|run|push|pull|clone|commit|reset|checkout|apply|deploy|start|test)|"
    r"[\w.-]*\.(?:md|env|json|ya?ml|toml|tsx?|jsx?|py|sh|sql|csv|html)|"
    r"(?:gpt|claude(?:\s+(?:opus|sonnet|haiku))?|gemini|llama|python|node(?:\.js)?|react|cuda|whisper|qwen)"
    r"[- ]?v?\d+(?:\.\d+)*[a-z]?(?:[- ](?:mini|nano|pro|flash|opus|sonnet|haiku))?|"
    r"v\d+(?:\.\d+)+|(?:\d+\.){2,}\d+|"
    r"chatgpt|openai|anthropic|claude|gemini|github|gitlab|pytorch|tensorflow|kubernetes|docker|node\.js|next\.js|typescript|javascript|python|fastapi|langchain|ollama|vue\.js|react\.js"
    r")(?!\w)", re.I,
)
_MODAL = (
    ("negation", r"\b(?:not(?! only| just)|never|cannot|without|no(?![,.!]| matter| (?:less|more) than)|nothing|neither)\b|n['’]t\b",
     r"\b(?:không|chẳng|chưa|đừng|chả|khỏi|cấm|tránh|thiếu|ngoại trừ|đâu|miễn|thay vì|chặn)\b", "có thể mất phủ định"),
    ("condition", r"\b(?:if(?! you (?:look|think|remember))|unless|provided that|as long as)\b", r"\b(?:nếu|khi|miễn|trừ|hễ|lỡ|liệu|giả sử|trường hợp|thì|chỉ cần|dù|xem|muốn|không biết)\b",
     "kiểm tra điều kiện"),
    ("certainty", r"\b(?:may(?!\s+\d)|might|could|possibly|perhaps|probably)\b",
     r"\b(?:có thể|có lẽ|có khi|biết đâu|khả năng|có vẻ|dễ|hẳn|chưa chắc|nhiều khả năng)\b",
     "kiểm tra mức độ chắc chắn"),
    ("certainty", r"\b(?:usually|often|typically|sometimes)\b",
     r"\b(?:thường|hay|đôi khi|đôi lúc|có lúc|đa số|nhiều khi|thỉnh thoảng|phần lớn)\b",
     "kiểm tra tần suất"),
)


_RELATIONS = (
    ("bound", r"at least|no less than|a minimum of", r"at most|no more than|a maximum of|up to",
     r"ít nhất|tối thiểu|không (?:ít hơn|dưới|thấp hơn)", r"tối đa|nhiều nhất|không (?:quá|trên|hơn|vượt quá)"),
    ("direction", r"(?:rose|rise[sn]?|grew|grow[sn]?|increas(?:e[ds]?|ing)|went up)",
     r"(?:fell|falls?|dropped|drops?|decreas(?:e[ds]?|ing)|declined|went down|reduced)",
     r"tăng|tăng trưởng|tăng thêm|nhích lên", r"giảm|sụt|sụt giảm|hạ|tụt"),
)
_NOTES = {"bound": "giới hạn tối thiểu hoặc tối đa", "direction": "chiều tăng giảm",
          "change": "mức thay đổi hoặc giá trị sau thay đổi"}


def _relations(text: str, numbers: list, vi: bool) -> tuple[dict, set]:
    """Chỉ kết luận khi con số và đơn vị xác định duy nhất cùng một cụm."""
    counts = Counter((v, u) for v, u, *_ in numbers)
    hints, ranges = {}, set()
    for i, (value, unit, raw, start, end) in enumerate(numbers):
        key = value, unit
        if counts[key] != 1:
            continue
        prev_end = numbers[i-1][4] if i else 0
        prefix = text[prev_end:start].rstrip()
        if i and re.fullmatch(r"\s*(?:đến|tới|lên|xuống|còn|xuống còn)" if vi else r"\s*to", prefix):
            v, u, _, a, _ = numbers[i-1]
            if (u == unit and counts[v, u] == 1 and
                    re.search(r"\btừ\s*$" if vi else r"\bfrom\s*$", text[:a])):
                ranges.add(((v, u), key))
        for kind, en_pos, en_neg, vi_pos, vi_neg in _RELATIONS:
            pos, neg = (vi_pos, vi_neg) if vi else (en_pos, en_neg)
            tail = ""
            if kind == "direction":
                tail = (r"(?:\s+(?:xuống còn|xuống|còn|lên|thêm|đi))?" if vi else r"(?:\s+(?:by|to))?")
            m = re.search(r"\b(?:(?P<pos>" + pos + ")|" + neg + ")" + tail +
                          (r"(?:\s+(?:khoảng|gần))?$" if vi else r"(?:\s+(?:about|roughly))?$"), prefix)
            if not m or re.search(r"\b(?:not|never|không|chưa|chẳng)\s*$", prefix[:m.start()]):
                continue
            hints[key, kind] = (bool(m["pos"]), raw)
            if kind == "direction":
                phrase = m[0]
                if re.search(r"\b(?:to|còn|xuống)\b", phrase):
                    hints[key, "change"] = (True, raw)
                elif re.search(r"\b(?:by|thêm|đi)\b", phrase):
                    hints[key, "change"] = (False, raw)
    return hints, ranges


def _compare_relations(en: str, vi: str, source: list, actual: list) -> list[dict]:
    expected, ranges = _relations(en, source, False)
    observed, translated = _relations(vi, actual, True)
    result = []
    for key, (positive, raw) in expected.items():
        if key in observed and observed[key][0] != positive:
            kind = key[1]
            result.append(dict(kind=kind, reason=f"kiểm tra {_NOTES[kind]} ở “{raw}”"))
    if any((b, a) in translated for a, b in ranges):
        result.append(dict(kind="range", reason="kiểm tra thứ tự hai mốc từ … đến …"))
    return result


def check(en: str, vi: str) -> list[dict]:
    issues = []
    modal_text = re.sub(r"\b(?:in|since|last|this|by|from|until|of) May\b", "", en, flags=re.I)
    for kind, source, target, note in _MODAL:
        m = re.search(source, modal_text, re.I)
        if m and not re.search(target, vi, re.I):
            issues.append(dict(kind=kind, reason=f"{note} ({m[0]})"))
    literals = re.findall(r"\x60([^\x60\n]+)\x60", en)
    for literal in literals:
        if literal not in vi:
            issues.append(dict(kind="technical", reason=f"kiểm tra đoạn mã “{literal}”"))
    for token in dict.fromkeys(m[0] for m in _TECH.finditer(en)):
        if any(token in literal for literal in literals):
            continue
        pattern = re.escape(token).replace(r"\ ", r"\s+")
        flags = 0 if token.startswith("--") else re.I
        if not re.search(r"(?<![\w-])" + pattern + r"(?!\w|[.-]\w)", vi, flags):
            issues.append(dict(kind="technical", reason=f"kiểm tra tên hoặc phiên bản “{token}”"))
    en_text, src = _measurements(en, False)
    vi_text, dst = _measurements(localize_numbers(vi, en), True)
    if src and dst:
        issues.extend(_compare_relations(en_text, vi_text, src, dst))
    actual = [m[:3] for m in dst]
    remain = Counter((n, u) for n, u, _ in actual)
    for value, unit, raw, *_ in src:
        if remain[value, unit]:
            remain[value, unit] -= 1
            continue
        if not unit and (any(n == value for n, _, _ in actual) or
                         (0 <= value <= 9999 and value == int(value) and
                          re.search(r"\b" + read_int(int(value)) + r"\b", vi, re.I))):
            continue
        kind = "unit" if any(n == value for n, _, _ in actual) else "number"
        what = "đơn vị" if kind == "unit" else "số liệu"
        issues.append(dict(kind=kind, reason=f"kiểm tra {what} “{raw}”"))
    return issues


def review(rows: list[dict]) -> list[dict]:
    return [{"id": r["id"], **issue} for r in rows for issue in check(r.get("en") or "", r.get("vi") or "")]
