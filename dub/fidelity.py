"""Đối chiếu các chi tiết dễ mất khi dịch hoặc rút gọn. Cảnh báo để người dịch xét lại."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from dub.textnorm import (
    DATA_PREFIXES,
    EN_SMALL,
    UNIT_ALIASES,
    UNIT_NAMES,
    UNIT_PATTERN,
    english_durations,
    localize_numbers,
    number_parts,
    read_int,
)

_SCALES = {"thousand": 1000, "nghìn": 1000, "ngàn": 1000, "million": 10**6, "triệu": 10**6,
           "billion": 10**9, "tỷ": 10**9, "tỉ": 10**9, "trillion": 10**12}
_UNITS = {
    "km/h": r"kilomet(?:er|re)s? per hour|kilômét trên giờ|kph",
    "m/s": r"met(?:er|re)s? per second|mét trên giây",
    "km": r"kilomet(?:er|re)s?|kilômét", "m": r"met(?:er|re)s?|mét",
    "cm": r"centimet(?:er|re)s?", "mm": r"millimet(?:er|re)s?",
    "kg": r"kilograms?|kilos?|kilôgam", "g": "grams?|gam", "mg": "milligrams?",
    "l": "lit(?:er|re)s?|lít", "ml": "millilit(?:er|re)s?",
    "°C": r"degrees? celsius", "°F": r"degrees? fahrenheit",
    "fps": r"frames? per second|khung hình (?:trên|mỗi) giây",
    "%": "%|percent|per cent|phần trăm", "ms": "milliseconds?|ms|mili-giây|mili giây",
    "s": "seconds?|secs?|s|giây", "min": "minutes?|mins?|phút", "h": "hours?|hrs?|giờ|tiếng",
    "GHz": "gigahertz|ghz", "MHz": "megahertz|mhz", "Hz": "hertz|hz",
    "USD": "usd|dollars?|đô la|đô|\\$", "x": "times|x|×|lần",
}
for _prefix, _word, _ in DATA_PREFIXES:
    for _symbol, _kind in (("b", "bit"), ("B", "byte")):
        _key = _prefix + _symbol
        _UNITS[_key + "/s"] = _word + _kind + r"s? per second"
        _UNITS[_key] = _word + _kind + "s?"

# Dùng cách đọc Việt của TTS cho cả các đơn vị đã được viết bằng chữ.
_SPOKEN_UNITS = {name: UNIT_ALIASES.get(key, key) for key, name in UNIT_NAMES.items()}
_SPOKEN_UNITS.update({"độ c": "°C", "độ f": "°F"})
_UNIT_WORDS = "|".join(sorted(map(re.escape, _SPOKEN_UNITS), key=len, reverse=True))
_PER_SECOND = r"(?-i:[kKMGT][bB])\s+(?:per second|mỗi giây|trên giây)"


def _canonical_unit(unit: str | None) -> str | None:
    if not unit:
        return None
    if re.fullmatch(_PER_SECOND, unit, re.IGNORECASE):
        unit = unit[:2] + "/s"
    if unit in UNIT_NAMES:
        return UNIT_ALIASES.get(unit, unit)
    folded = unit.lower()
    if folded in _SPOKEN_UNITS:
        return _SPOKEN_UNITS[folded]
    return next((k for k, p in _UNITS.items() if re.fullmatch(p, folded)), None)


_SMALL = {s: i for i, s in enumerate((*EN_SMALL, "twenty"))}
_SMALL.update({read_int(i): i for i in range(100)})
_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MONTHS = {name: i for i, name in enumerate(_MONTH_NAMES, 1)}
_MONTH = "|".join(_MONTHS)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_MONTH_NUM = r"(?:0?[1-9]|1[0-2])"
_EN_DATE = re.compile(
    rf"\b(?:({_MONTH})\s+({_DAY})(?:st|nd|rd|th)?|({_DAY})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})),?\s+(\d{{4}})\b", re.IGNORECASE)


def _dates(text: str, vietnamese: bool) -> str:
    """Quy ngày có đủ ba thành phần về cùng thứ tự trước khi xét phân số và khoảng."""
    text = re.sub(rf"\b(\d{{4}})-({_MONTH_NUM})-({_DAY})\b", r"\3/\2/\1", text)
    if vietnamese:
        return re.sub(rf"\b({_DAY})\s+tháng\s+({_MONTH_NUM})\s+năm\s+(\d{{4}})\b",
                      r"\1/\2/\3", text, flags=re.IGNORECASE)
    # Chỉ đảo tháng/ngày dạng Mỹ nếu số thứ hai chắc chắn không phải tháng.
    text = re.sub(rf"\b({_MONTH_NUM})/(1[3-9]|2\d|3[01])/(\d{{4}})\b", r"\2/\1/\3", text)
    return _EN_DATE.sub(lambda m: f"{m[2] or m[3]}/{_MONTHS[(m[1] or m[4]).lower()]}/{m[5]}", text)


_NUMBER = re.compile(
    rf"(?<![\w/])(?P<date>{_DAY}/{_MONTH_NUM}/\d{{4}})(?![\w/])|"
    r"(?<![\w.])(?P<currency>\$)?(?P<num>(?<!/)-?\d+\s*/\s*[1-9]\d*(?![\d/])|-?\d+(?:[.,]\d+)*|" +
    "(?:" + "|".join(sorted(_SMALL, key=len, reverse=True)) + r")\b)"
    r"(?:\s+(?P<scale>" + "|".join(_SCALES) + r")\b)?"
    r"(?:\s*(?P<unit>" + _PER_SECOND + "|(?-i:" + UNIT_PATTERN + ")|" + _UNIT_WORDS + "|" +
    "|".join(_UNITS.values()) + r")(?!\w))?(?!\w)", re.IGNORECASE,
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
    text = _dates(text, vietnamese)
    if not vietnamese:
        text, _ = english_durations(text)
    else:
        text = re.sub(r"(?<![\w:])(\d{1,6}):([0-5]\d):([0-5]\d)(?![\w:])",
                      r"\1 giờ \2 phút \3 giây", text)
    # Cùng một cách nói về dịch vụ liên tục, tránh coi 24/7 là phép chia.
    text = re.sub(r"\b24\s*(?:hours? (?:a|per) day|giờ (?:mỗi|một) ngày),?\s+"
                  r"7\s*(?:days? (?:a|per) week|ngày (?:mỗi|một) tuần)\b", "24/7", text, flags=re.IGNORECASE)
    text = re.sub(r"\ba (?=thousand|million|billion|trillion)", "one ", text, flags=re.IGNORECASE)
    text = text.replace("−", "-")
    text = re.sub(r"(?<=\d)(%?)\s*[-–—]\s*(?=-?\d)", r"\1 " + ("đến " if vietnamese else "to "), text)
    for match in _NUMBER.finditer(text):
        if match["date"]:
            day, month, year = map(int, match["date"].split("/"))
            result.append((Decimal(year * 10000 + month * 100 + day), "date", match[0], match.start(), match.end()))
            continue
        num, scale, unit = match.group("num", "scale", "unit")
        num = num.lower()
        if unit == "s" and re.search(r"(?:the|early|mid|late|in)\s*$", text[:match.start()], re.IGNORECASE) and re.fullmatch(r"(?:19|20)?\d0", num):
            unit = None
        # Không coi "one of", "một", "năm" trong văn xuôi là số liệu độc lập.
        if num in _SMALL and not (scale or unit or match["currency"]):
            continue
        if (num.count(".") + num.count(",") > 1
                and not re.fullmatch(r"-?[1-9]\d{0,2}(?:[.,]\d{3})+", num)
                and not re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:\.\d{3})+,\d+", num)):
            continue  # phiên bản, địa chỉ IP
        if num == "24/7" and not unit and not re.search(r"\b(?:fraction|phân số|phép chia|ngày)\s*$",
                                                        text[:match.start()], re.IGNORECASE):
            result.append((Decimal(24), "24/7", match[0], match.start(), match.end()))
            continue
        value = _value(num, vietnamese) * _SCALES.get((scale or "").lower(), 1)
        canonical = _canonical_unit(unit)
        unit = "USD" if match["currency"] else canonical
        # Trong “từ 20 xuống 10 đô la”, đơn vị cuối thuộc cả hai đầu khoảng.
        if result and unit and result[-1][1] is None:
            n, _, raw, a, b = result[-1]
            connector = text[b:match.start()].strip().lower()
            if (connector in ("đến", "tới", "lên", "xuống", "xuống còn", "to")
                    and re.search(r"\b(?:from|từ)\s*$", text[:a], re.IGNORECASE)):
                result[-1] = (n, unit, raw, a, b)
        result.append((value, unit, match[0], match.start(), match.end()))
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
    r"sqlite|postgresql|postgres|mysql|mongodb|redis|rabbitmq|graphql|langgraph|iot|"
    r"chatgpt|openai|anthropic|claude|gemini|github|gitlab|pytorch|tensorflow|kubernetes|docker|node\.js|next\.js|typescript|javascript|python|fastapi|langchain|ollama|vue\.js|react\.js"
    r")(?!\w)", re.IGNORECASE,
)
_MODAL = (
    ("negation", r"\b(?:not(?! only| just)|never|cannot|without|no(?![,.!]| matter| (?:less|more) than)|nothing|neither|none|nobody|nowhere)\b|n['’]t\b",
     r"\b(?:không|chẳng|chưa|đừng|chả|khỏi|cấm|tránh|thiếu|ngoại trừ|đâu|miễn|thay vì|chặn)\b", "có thể mất phủ định"),
    ("condition", r"\b(?:if(?! you (?:look|think|remember))|unless|provided that|as long as)\b", r"\b(?:nếu|khi|miễn|trừ|hễ|lỡ|liệu|giả sử|hình dung|tưởng tượng|trường hợp|thì|chỉ cần|dù|xem|muốn|không biết)\b",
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
                tail = (r"(?:\s+(?:xuống còn|xuống|còn|lên|thêm|đi|từ))?" if vi
                        else r"(?:\s+(?:by|to|from))?")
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
        # Danh từ đứng sau số, chẳng hạn “a 50% drop”. Không vượt sang cụm số kế.
        if not vi and (key, "direction") not in hints and unit == "%":
            noun = re.match(r"[\s-]+(increase|rise|gain|growth|drop|fall|decline|decrease|reduction)\b", text[end:])
            if noun and not re.search(r"\b(?:no|not|never)(?: a)?$", prefix):
                hints[key, "direction"] = (noun[1] in {"increase", "rise", "gain", "growth"}, raw)
    return hints, ranges


def _compare_relations(en: str, vi: str, source: list, actual: list) -> list[dict]:
    expected, ranges = _relations(en.lower(), source, False)
    observed, translated = _relations(vi.lower(), actual, True)
    result = []
    for key, (positive, raw) in expected.items():
        if key in observed and observed[key][0] != positive:
            kind = key[1]
            result.append({"kind": kind, "reason": f"kiểm tra {_NOTES[kind]} ở “{raw}”"})
    if any((b, a) in translated for a, b in ranges):
        result.append({"kind": "range", "reason": "kiểm tra thứ tự hai mốc từ … đến …"})
    return result


_LABEL_EN = re.compile(
    r"\b([a-z][a-z0-9_-]*)(?:\s*[:=]|\s+(?:takes?|uses?|needs?|costs?|has|is|requires?)(?:\s+only)?)\s*$", re.IGNORECASE)
_LABEL_VI = re.compile(
    r"\b([a-z][a-z0-9_-]*)(?:\s*[:=]|\s+(?:chỉ\s+)?(?:mất|dùng|sử dụng|cần|tốn|có|là|giá))\s*$", re.IGNORECASE)
_SHORT_LABEL = re.compile(r"\b([A-Z])\s+$")  # “A mất 5 ms, B 10 ms”


def _labelled_values(text: str, numbers: list, pattern: re.Pattern) -> dict:
    """Chỉ ghép nhãn đứng sát phép đo. Nhãn lặp có thể chỉ nhiều lần đo khác nhau."""
    labels = {}
    previous_end = 0
    for value, unit, raw, start, end in numbers:
        match = pattern.search(text, previous_end, start) or _SHORT_LABEL.search(text, previous_end, start)
        if match:
            key = match[1].lower()
            labels[key] = None if key in labels else (value, unit, match[1], raw)
        previous_end = end
    return {k: v for k, v in labels.items() if v is not None}


def _swapped_values(en: str, vi: str, source: list, actual: list) -> list[dict]:
    if min(len(source), len(actual)) < 2:
        return []
    expected = _labelled_values(en, source, _LABEL_EN)
    observed = _labelled_values(vi, actual, _LABEL_VI)
    changed = [k for k in expected if k in observed and expected[k][:2] != observed[k][:2]]
    # Chỉ báo đổi chỗ khi chính các nhãn chung giữ đủ cùng bộ số và đơn vị.
    if len(changed) < 2:
        return []
    if Counter(expected[k][:2] for k in changed) != Counter(observed[k][:2] for k in changed):
        return []
    pairs = ", ".join(f"{expected[k][2]} {expected[k][3]}" for k in changed)
    return [{"kind": "number", "reason": f"kiểm tra số liệu có bị đổi chỗ giữa các đối tượng (gốc {pairs})"}]


def _duration_advice(en: str, vi: str, source: list, actual: list) -> dict | None:
    """So trọn từng cặp số khi nguồn ghi đơn vị nhưng bản dịch viết tắt nhiều mốc."""
    if vi.count(":") < 2 or len(source) != len(actual) or any(unit for _, unit, *_ in actual):
        return None
    pairs = re.findall(r"(?<![\w:])(\d{1,6}):([0-5]\d)(?![\w:])", vi)
    if len(pairs) < 2 or 2 * len(pairs) != len(actual):
        return None
    _, durations = english_durations(en)
    if len(durations) != len(pairs):
        return None
    expected = Counter((a, b) for a, b, _ in durations)
    changed = expected != Counter((int(a), int(b)) for a, b in pairs)
    marks = ", ".join(dict.fromkeys(f"{a}:{b}" for a, b in pairs))
    reason = "kiểm tra lại số liệu" if changed else "tránh nhầm đơn vị"
    return {"kind": "number" if changed else "unit",
            "reason": f"nhiều mốc thời lượng ({marks}), hãy ghi rõ giờ, phút hoặc giây để {reason}"}


_NEGATIVE_PREFIX = (
    r"\b(?:không|chưa|chẳng|đừng|chả)\s+(?:(?:hề|bao giờ|từng|thực sự)\s+)?"
    r"(?:(?:thể(?: nào)?|cần(?: phải)?|nên|được(?: phép)?|phải(?: là)?|còn|cho phép)\s+)?")
_NEGATED_ACTION = re.compile(
    _NEGATIVE_PREFIX +
    r"(?:bật|tắt|chạy|dùng|sử dụng|hỗ trợ|hoạt động|trực tuyến|cài đặt|kết nối|lưu|xóa|"
    r"thành công|tồn tại|cho phép|kích hoạt|truy cập|tăng|giảm|cần|phải|nên|thể)\b", re.IGNORECASE)
_NEGATIVE_CONTEXT = re.compile(
    r"\b(?:not|never|cannot|without|no|none|nobody|nowhere|nothing|neither|unless|except|avoid\w*|fail\w*|"
    r"disabled?|offline|is down|inactive|unavailable|unable|unsupported|impossible|disallow\w*|prevent\w*|"
    r"optional|unnecessary|needless|free|lack\w*|stop\w*|forbid\w*|refus\w*)\b|n['’]t\b", re.IGNORECASE)

# Chỉ xét khi có từ tương ứng ở nguồn. “Unsafe” hoặc “as a guest” có thể dịch bằng phủ định.
_POLARITY_PAIRS = (
    (r"\b(?:(?:log(?:s|ged|ging)?|sign(?:s|ed|ing)?)\s+in(?:to)?|login)\b", r"đăng nhập"),
    (r"\b(?:safe|secure)\b", r"an toàn|bảo mật"),
    (r"\bavailable\b", r"khả dụng|có sẵn|sẵn có|sẵn sàng"),
    (r"\b(?:allow(?:ed|s)?|permitted|may|can)\b", r"được phép"),
    (r"\b(?:required|mandatory|necessary|must)\b", r"bắt buộc|cần thiết"),
    (r"\b(?:valid|correct)\b", r"hợp lệ|đúng|chính xác"),
    (r"\b(?:possible|feasible)\b", r"khả thi|thể"),
    (r"\b(?:sign up|register)\b", r"đăng ký"),
)

# So từng hành động khi một vế khác có phủ định, kể cả khi bản dịch đổi thứ tự vế.
_LOGIN = r"(?:log(?:ged)?|sign(?:ed)?)\s+in(?:to)?|login"
_ACTIONS = (
    (_LOGIN, "đăng nhập"),
    (r"sign up|register", "đăng ký"),
    ("edit", "chỉnh sửa|sửa"),
    ("view", "xem"),
    ("save", "lưu"),
    ("delete", "xóa|xoá"),
    ("access", "truy cập"),
    ("connect", "kết nối"),
    ("download", "tải xuống|tải về"),
    ("use", "sử dụng|dùng"),
    ("run", "chạy"),
)
_DENIED = re.compile(r"\b(?:cannot|can['’]t|never|(?:can|may|must|do|but)\s+not|don['’]t)\s+$", re.IGNORECASE)
_ACTION_WORDS = "|".join(source for source, _ in _ACTIONS)
_ALLOWED = re.compile(rf"\b(?:can|may)\s+(?:still\s+)?(?:(?:{_ACTION_WORDS})\s+(?:and|or)\s+)?$", re.IGNORECASE)
_BEFORE_ACTION = re.compile(_NEGATIVE_PREFIX + "$", re.IGNORECASE)
_AFTER_ACTION = re.compile(r"\s+(?:không|chẳng|chưa|chả)\s+(?:được|nổi|thành công)\b", re.IGNORECASE)


def _unique_match(pattern: str, text: str) -> re.Match | None:
    matches = re.finditer(r"\b(?:" + pattern + r")\b", text, re.IGNORECASE)
    first = next(matches, None)
    return first if next(matches, None) is None else None


def _negated_vi(text: str, word: re.Match) -> bool:
    return bool(_BEFORE_ACTION.search(text[:word.start()]) or _AFTER_ACTION.match(text, word.end()))


def _positive_requirement(en: str, vi: str) -> bool:
    """“Cannot … without/unless …” có thể chuyển thành “chỉ … khi …” hoặc “phải … mới …”."""
    requirement = re.fullmatch(r"(?:you\s+)?(?:cannot|can not|can['’]t)\s+([^,;.!?]+?)\s+"
                               r"(?:without|unless)\s+([^,;.!?]+)[.!]?", en.strip(), re.IGNORECASE)
    if not requirement or _NEGATIVE_CONTEXT.search(requirement[2]):
        return False
    if re.search(r"\b(?:không|chưa|chẳng|chả|đừng|cấm|thiếu)\b", vi, re.IGNORECASE):
        return False
    target = next((vi_word for en_word, vi_word in _ACTIONS if re.fullmatch(en_word, requirement[1], re.IGNORECASE)), None)
    if not target:
        return False
    action = rf"(?:(?:được(?: phép)?|có thể)\s+)?(?:{target})(?:\s+được)?"
    match = re.search(rf"\bchỉ\s+{action}\s+khi\s+([^,;.!?]+)|"
                      rf"\b(chỉ khi|phải|cần)\s+([^;.!?]+?)\s+mới\s+{action}\b", vi, re.IGNORECASE)
    if not match:
        return False
    # Chỉ bỏ cảnh báo khi cả điều kiện cũng khớp. “Đăng xuất” không thay được “đăng nhập”.
    condition = match[1] or match[3]
    for source, target in _ACTIONS:
        if re.fullmatch(rf"(?:you\s+)?(?:{source})", requirement[2], re.IGNORECASE):
            return _unique_match(target, condition) is not None
    if re.fullmatch(r"(?:a |the |your )?password", requirement[2], re.IGNORECASE):
        return bool(re.search(r"\b(?:có|nhập|dùng|biết) mật khẩu\b", condition, re.IGNORECASE)
                    or ((match[2] or "").lower() == "cần" and condition.lower() == "mật khẩu"))
    return False


def _action_warning(en: str, vi: str) -> str | None:
    for source, target in _ACTIONS:
        verb = _unique_match(source, en)
        if not verb:
            continue
        word = _unique_match(target, vi)
        if not word:
            continue
        before = en[:verb.start()]
        # “Unless you can …” có thể tương ứng “nếu không …” đã xét ở điều kiện.
        if re.search(r"\bunless\b[^,;.!?]*$", before, re.IGNORECASE) and re.search(r"\bnếu\b", vi, re.IGNORECASE):
            continue
        left, right = vi[:word.start()], vi[word.end():]
        denied = _negated_vi(vi, word)
        if denied and _ALLOWED.search(before):
            if (re.search(r"\bwithout\b", en[verb.end():], re.IGNORECASE)
                    and re.search(r"\bkhông cần\s+$", left, re.IGNORECASE) and re.match(r"\s+bằng\b", right, re.IGNORECASE)):
                continue
            return f"kiểm tra phủ định ở hành động “{word[0]}”"
        if not denied and _DENIED.search(before) and (
                re.search(r"\b(?:có thể|được phép|chỉ được|mới được|vẫn)\s+$", left, re.IGNORECASE)
                or re.match(r"\s+được\b", right, re.IGNORECASE)):
            return f"có thể mất phủ định ở hành động “{word[0]}”"
    return None


# Hai cách diễn đạt trái nghĩa trong cùng một điều kiện, chẳng hạn “fails”
# có thể dịch là “có lỗi” hoặc “không thành công”.
_CONDITIONS = (
    (r"(?:have|has)(?! (?:to|been)\b)", "có", "thiếu"),
    (r"fails?|failed", r"(?:(?:có|gặp|xảy ra) )?lỗi|thất bại", "thành công"),
    (r"works?", "hoạt động|chạy", None),
    ("enabled", "bật|kích hoạt", "tắt"),
    (_LOGIN, "đăng nhập", None),
)


def _condition_parts(text: str, marker: re.Match, separator: str) -> tuple[str, str]:
    parts = re.split(separator, text[marker.end():], maxsplit=1, flags=re.IGNORECASE)
    rest = text[:marker.start()] + " " + (parts[1] if len(parts) > 1 else "")
    return parts[0].strip(), rest.strip()


def _compare_condition(en: str, vi: str) -> tuple[str, str, str | None]:
    """Trả phần còn phải rà phủ định và gợi ý về điều kiện nếu có."""
    marker = _unique_match("if|unless", en)
    translated = _unique_match("nếu|trừ khi", vi)
    if not marker or not translated:
        return en, vi, None
    source, en_rest = _condition_parts(en, marker, r"[,;.!?]|\bthen\b")
    target, vi_rest = _condition_parts(vi, translated, r"[,;.!?]|\bthì\b")
    # Một vế có thể chứa nhiều hành động. Giữ cả vế để rà từng hành động.
    compound = re.search(r"\b(?:and|or|but)\b", source, re.IGNORECASE) or re.search(r"\b(?:và|hoặc|nhưng)\b", target, re.IGNORECASE)
    unless = marker[0].lower() == "unless"
    except_vi = translated[0].lower() == "trừ khi"
    for en_word, vi_word, opposite in _CONDITIONS:
        verb = _unique_match(en_word, source)
        if not verb:
            continue
        word = _unique_match(vi_word, target)
        inverse = _unique_match(opposite, target) if opposite else None
        if bool(word) == bool(inverse):
            continue
        negative = bool(re.search(r"(?:\b(?:not|never|cannot)|n['’]t)\s+$", source[:verb.start()], re.IGNORECASE)
                        or re.match(r"\s+no\b", source[verb.end():], re.IGNORECASE))
        # Đưa cả hai vế về cùng cách nói với “nếu” trước khi so sánh.
        expected = not negative if unless else negative
        observed = _negated_vi(target, word or inverse)
        if inverse:
            observed = not observed
        if except_vi:
            observed = not observed
        warning = f"kiểm tra điều kiện “{marker[0]} {source}”" if expected != observed else None
        # Không tính lại phủ định của “if not” khi đã đối chiếu với “trừ khi”.
        # Nếu chưa tách được cả hai vế kết quả, giữ nguyên câu để rà tiếp.
        if en_rest and vi_rest and not compound:
            return en_rest, vi_rest, warning
        return en, vi, warning
    if unless and not except_vi and not re.search(r"\b(?:không|chẳng|chưa|trừ khi)\b", target, re.IGNORECASE):
        return en, vi, "kiểm tra điều kiện ngoại lệ “unless” dịch thành “nếu”"
    return en, vi, None


def _check_polarity(en: str, vi: str) -> list[dict]:
    """Chỉ gợi ý khi có hành động cụ thể, tránh câu hỏi đuôi “có ... không?”."""
    if warning := _action_warning(en, vi):
        return [{"kind": "negation", "reason": warning}]
    if _NEGATIVE_CONTEXT.search(en):
        return []
    for source, target in _POLARITY_PAIRS:
        if not re.search(source, en, re.IGNORECASE):
            continue
        m = re.search(_NEGATIVE_PREFIX + r"(?:" + target + r")\b", vi, re.IGNORECASE)
        if m:
            return [{"kind": "negation", "reason": f"có thể thêm phủ định “{m[0]}”"}]
    if m := _NEGATED_ACTION.search(vi):
        return [{"kind": "negation", "reason": f"có thể thêm phủ định “{m[0]}”"}]
    return []


def check(en: str, vi: str) -> list[dict]:
    issues = []
    modal_text = re.sub(r"\b(?:in|since|last|this|by|from|until|of) May\b", "", en, flags=re.IGNORECASE)
    if re.search(r"\btháng (?:0?5|năm)\b", vi, re.IGNORECASE):
        modal_text = re.sub(r"\bat May\b", "", modal_text, flags=re.IGNORECASE)
    if re.search(r"\bnhìn (?:lại|vào)\b", vi, re.IGNORECASE):
        modal_text = re.sub(r"\bif we look at\b", "", modal_text, flags=re.IGNORECASE)
    modal_text = re.sub(r"\bwhatever (?:that|it) (?:may|might) be\b", "", modal_text, flags=re.IGNORECASE)
    # Giá trị None được giữ nguyên trong hướng dẫn lập trình.
    if re.search(r"\bNone\b", vi):
        modal_text = re.sub(r"\bNone\b", "", modal_text)
    en_scope, vi_scope, condition = _compare_condition(modal_text, vi)
    if condition:
        issues.append({"kind": "condition", "reason": condition})
    requirement = _positive_requirement(en_scope, vi_scope)
    for kind, source, target, note in _MODAL:
        if requirement and kind in ("negation", "condition"):
            continue
        left, right = (en_scope, vi_scope) if kind == "negation" else (modal_text, vi)
        m = re.search(source, left, re.IGNORECASE)
        if m and not re.search(target, right, re.IGNORECASE):
            issues.append({"kind": kind, "reason": f"{note} ({m[0]})"})
    if not requirement:
        for issue in _check_polarity(en_scope, vi_scope):
            if not any(i["kind"] == issue["kind"] for i in issues):
                issues.append(issue)
    # So sánh riêng thứ tự hai vế, vì so sánh các số rời không phát hiện đảo tỷ lệ.
    pair = r"(?<![\w:])(\d+)\s*:\s*(\d+)(?![\w:])"
    if re.search(r"\bratio\b", en, re.IGNORECASE) or re.search(r"\bt[ỉỷ] lệ\b", vi, re.IGNORECASE):
        pairs = Counter(re.findall(pair, en))
        actual_pairs = Counter(re.findall(pair, vi))
        for a, b in pairs - actual_pairs:
            if (b, a) in actual_pairs:
                issues.append({"kind": "ratio", "reason": f"kiểm tra tỷ lệ {a}:{b} bị đảo thành {b}:{a}"})
    literals = re.findall(r"\x60([^\x60\n]+)\x60", en)
    for literal in literals:
        if literal not in vi:
            issues.append({"kind": "technical", "reason": f"kiểm tra đoạn mã “{literal}”"})
    for token in dict.fromkeys(m[0] for m in _TECH.finditer(en)):
        if any(token in literal for literal in literals):
            continue
        pattern = re.escape(token).replace(r"\ ", r"\s+")
        if token.lower() in ("postgres", "postgresql"):
            pattern = r"postgres(?:ql)?"
        flags = 0 if token.startswith("--") else re.IGNORECASE
        if not re.search(r"(?<![\w-])" + pattern + r"(?!\w|[.-]\w)", vi, flags):
            issues.append({"kind": "technical", "reason": f"kiểm tra tên hoặc phiên bản “{token}”"})
    en_text, src = _measurements(en, False)
    vi_text, dst = _measurements(localize_numbers(vi, en), True)
    if src and dst:
        issues.extend(_compare_relations(en_text, vi_text, src, dst))
        issues.extend(_swapped_values(en_text, vi_text, src, dst))
        if advice := _duration_advice(en, vi, src, dst):
            return issues + [advice]
    actual = [m[:3] for m in dst]
    remain = Counter((n, u) for n, u, _ in actual)
    for value, unit, raw, *_ in src:
        if remain[value, unit]:
            remain[value, unit] -= 1
            continue
        if not unit and (any(n == value for n, _, _ in actual) or
                         (0 <= value <= 9999 and value == int(value) and
                          re.search(r"\b" + read_int(int(value)) + r"\b", vi, re.IGNORECASE))):
            continue
        kind = "unit" if any(n == value for n, _, _ in actual) else "number"
        what = "đơn vị" if kind == "unit" else "số liệu"
        issues.append({"kind": kind, "reason": f"kiểm tra {what} “{raw}”"})
    return issues


def review(rows: list[dict]) -> list[dict]:
    return [{"id": r["id"], **issue} for r in rows for issue in check(r.get("en") or "", r.get("vi") or "")]
