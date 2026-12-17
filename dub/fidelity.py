"""Đối chiếu các chi tiết dễ mất khi dịch hoặc rút gọn. Cảnh báo để người dịch xét lại."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from dub.textnorm import read_int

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
    r"(?<![\w.])(?P<currency>\$)?(?P<num>-?\d+(?:[.,]\d+)*|" +
    "(?:" + "|".join(sorted(_SMALL, key=len, reverse=True)) + r")\b)"
    r"(?:\s+(?P<scale>" + "|".join(_SCALES) + r")\b)?"
    r"(?:\s*(?P<unit>" + "|".join(_UNITS.values()) + r")(?!\w))?(?!\w)", re.I,
)


def _value(token: str, vietnamese: bool) -> Decimal:
    if token in _SMALL:
        return Decimal(_SMALL[token])
    sep = "." if vietnamese else ","
    if "." in token and "," in token:
        sep = "," if token.rfind(".") > token.rfind(",") else "."
        return Decimal(token.replace(sep, "").replace(",", "."))
    if token.count(".") + token.count(",") > 1 or re.fullmatch(r"-?[1-9]\d{0,2}" + re.escape(sep) + r"\d{3}", token):
        return Decimal(token.replace(".", "").replace(",", ""))
    return Decimal(token.replace(",", "."))


def quantities(text: str, vietnamese: bool) -> list[tuple]:
    result = []
    text = re.sub(r"\ba (?=thousand|million|billion|trillion)", "one ", text.lower())
    for match in _NUMBER.finditer(text):
        num, scale, unit = match.group("num", "scale", "unit")
        if unit == "s" and re.search(r"(?:the|early|mid|late|in)\s*$", text[:match.start()], re.I) and re.fullmatch(r"(?:19|20)?\d0", num):
            unit = None
        # Không coi "one of", "một", "năm" trong văn xuôi là số liệu độc lập.
        if num in _SMALL and not (scale or unit or match["currency"]):
            continue
        if num.count(".") + num.count(",") > 1 and not re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num):
            if not re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:\.\d{3})+,\d+", num):
                continue  # phiên bản, địa chỉ IP
        value = _value(num, vietnamese) * _SCALES.get(scale, 1)
        canonical = next((k for k, p in _UNITS.items() if re.fullmatch(p, unit or "")), None)
        result.append((value, "USD" if match["currency"] else canonical, match[0]))
    return result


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
    ("negation", r"\b(?:not(?! only| just)|never|cannot|without|no(?![,.!]| matter)|nothing|neither)\b|n['’]t\b",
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
    actual = quantities(vi, True)
    remain = Counter((n, u) for n, u, _ in actual)
    for value, unit, raw in quantities(en, False):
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


def introduces_error(en: str, before: str, after: str) -> bool:
    """Chỉ từ chối thay đổi tự động khi phát sinh cảnh báo mới."""
    if before == after:
        return False
    new = check(en, after)
    if not new:
        return False
    old = check(en, before)
    return any(issue not in old for issue in new)
