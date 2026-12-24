"""Chuẩn hóa văn bản tiếng Việt trước khi đưa vào TTS: số, đơn vị, tiền tệ, viết tắt, cách đọc tên riêng."""

from __future__ import annotations

import re

DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
GROUP_UNITS = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]

# Đơn vị đứng sau số. UNIT_PATTERN sẽ xếp ký hiệu dài trước.
UNITS = [
    ("km/h", "ki lô mét trên giờ"), ("m/s", "mét trên giây"), ("mAh", "mi li am pe giờ"),
    ("GHz", "gi ga héc"), ("MHz", "mê ga héc"), ("kHz", "ki lô héc"), ("Hz", "héc"),
    ("fps", "khung hình trên giây"), ("°C", "độ xê"), ("°F", "độ ép"), ("°", "độ"),
    ("km²", "ki lô mét vuông"), ("m²", "mét vuông"), ("m2", "mét vuông"), ("m³", "mét khối"),
    ("km", "ki lô mét"), ("kg", "ki lô gam"), ("mg", "mi li gam"), ("ml", "mi li lít"), ("cm", "xen ti mét"),
    ("mm", "mi li mét"), ("ms", "mi li giây"), ("min", "phút"), ("kW", "ki lô oát"), ("kWh", "ki lô oát giờ"),
    ("g", "gam"), ("m", "mét"), ("l", "lít"), ("W", "oát"), ("V", "vôn"), ("h", "giờ"), ("s", "giây"),
    ("K", "ca"), ("x", "lần"),
]

# Chữ b/B quyết định bit hay byte. Dùng chung ký hiệu chuẩn khi đọc và khi rà nghĩa.
DATA_PREFIXES = (("K", "kilo", "ki lô"), ("M", "mega", "mê ga"), ("G", "giga", "gi ga"), ("T", "tera", "tê ra"))
UNIT_ALIASES = {"FPS": "fps", "L": "l", "mL": "ml", "m2": "m²"}
for _prefix, _, _spoken in DATA_PREFIXES:
    for _symbol, _name in (("b", "bít"), ("B", "bai")):
        _base = _prefix + _symbol
        UNITS.extend([(_base, f"{_spoken} {_name}"), (_base + "/s", f"{_spoken} {_name} trên giây")])
        UNIT_ALIASES[_base + "ps"] = _base + "/s"
        if _prefix == "K":
            UNIT_ALIASES["k" + _symbol] = _base
            UNIT_ALIASES["k" + _symbol + "ps"] = _base + "/s"
            UNIT_ALIASES["k" + _symbol + "/s"] = _base + "/s"
    UNIT_ALIASES[_prefix.lower() + "bps"] = _prefix + "b/s"
UNIT_NAMES = dict(UNITS)
UNIT_NAMES.update({alias: UNIT_NAMES[symbol] for alias, symbol in UNIT_ALIASES.items()})
CURRENCY_BEFORE = {"$": "đô la", "€": "ơ rô", "£": "bảng Anh", "¥": "yên"}
CURRENCY_AFTER = {"USD": "đô la", "usd": "đô la", "VND": "đồng", "vnđ": "đồng", "VNĐ": "đồng", "đ": "đồng",
                  "EUR": "ơ rô"}
SCALES = {"k": "nghìn", "K": "nghìn", "nghìn": "nghìn", "ngàn": "nghìn", "triệu": "triệu", "tỷ": "tỷ", "tỉ": "tỷ",
          "million": "triệu", "billion": "tỷ", "M": "triệu", "B": "tỷ"}

NUM = r"\d+(?:[.,]\d+)*"
UNIT_PATTERN = "|".join(sorted(map(re.escape, UNIT_NAMES), key=len, reverse=True))
NUMBER_WITH_UNIT = re.compile(r"(?<!\w)(?<!\d[.,])(" + NUM + r")\s?(" + UNIT_PATTERN + r")(?!\w)")


# ---------------------------------------------------------------- đọc số

def _triple(n: int, full: bool) -> list[str]:
    h, t, u = n // 100, (n // 10) % 10, n % 10
    out: list[str] = []
    if h or full:
        out += [DIGITS[h], "trăm"]
    if t == 0:
        if u:
            out += (["linh"] if (h or full) else []) + [DIGITS[u]]
    elif t == 1:
        out.append("mười")
        if u == 5:
            out.append("lăm")
        elif u:
            out.append(DIGITS[u])
    else:
        out += [DIGITS[t], "mươi"]
        out += {0: [], 1: ["mốt"], 4: ["tư"], 5: ["lăm"]}.get(u, [DIGITS[u]])
    return out


def read_int(n: int) -> str:
    if n < 0:
        return "âm " + read_int(-n)
    if n == 0:
        return "không"
    if n >= 10 ** (3 * len(GROUP_UNITS)):
        return read_digits(str(n))
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    words: list[str] = []
    top = len(groups) - 1
    for i in range(top, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        words += _triple(g, full=i < top)
        if GROUP_UNITS[i]:
            words.append(GROUP_UNITS[i])
    return " ".join(words)


def read_digits(s: str) -> str:
    return " ".join(DIGITS[int(d)] for d in s if d.isdigit())


def number_parts(token: str, vietnamese: bool | None = None) -> tuple[str, str]:
    """Tách phần nguyên và thập phân cho cả đối chiếu nghĩa và lời đọc."""
    seps = set(re.findall(r"[.,]", token))
    if len(seps) == 2:  # 1.234,5 hoặc 1,234.5: dấu cuối cùng là dấu thập phân
        last = max(token.rfind("."), token.rfind(","))
        return re.sub(r"[.,]", "", token[:last]), token[last + 1:]
    if seps:
        sep = seps.pop()
        if (re.fullmatch(r"[1-9]\d{0,2}(?:[.,]\d{3})+", token)
                and (token.count(sep) > 1 or vietnamese is None or sep == ("." if vietnamese else ","))):
            return token.replace(sep, ""), ""
        if token.count(sep) == 1:
            whole, frac = token.split(sep)
            return whole, frac
    return token, ""


def localize_numbers(vi: str, en: str) -> str:
    """Dùng ngữ cảnh nguồn cho thời lượng và số có ba chữ số sau dấu phân cách."""
    if en and ":" in vi:
        vi = _localize_duration(vi, en)
    if not en or not re.search(r"\d[.,]\d{3}", vi):
        return vi
    pattern = r"(?<![\w.,])([1-9]\d{0,2})([.,])(\d{3})(?!\d|[.,]\d)"
    copied = {m[0] for m in re.finditer(pattern, en)}

    def convert(m):
        if m[0] not in copied:
            return m[0]
        return m[1] + ("," if m[2] == "." else "") + m[3]

    return re.sub(pattern, convert, vi)


def read_number(token: str, *, vietnamese: bool | None = None) -> str:
    """Khi chưa biết ngôn ngữ, giữ tương thích với cả hai kiểu nhóm nghìn."""
    if token.startswith(("-", "−")):
        return "âm " + read_number(token[1:], vietnamese=vietnamese)
    int_part, frac = number_parts(token, vietnamese)
    if not int_part.isdecimal():  # phiên bản như 1.2.3
        return " chấm ".join(read_number(p) for p in re.split(r"[.,]", token))
    if len(int_part) > 15 or (len(int_part) > 1 and int_part.startswith("0")):
        text = read_digits(int_part)
    else:
        text = read_int(int(int_part))
    if frac:
        frac_text = read_digits(frac) if (frac.startswith("0") or len(frac) > 2) else read_int(int(frac))
        text += " phẩy " + frac_text
    return text


# ---------------------------------------------------------------- chuẩn hóa

# Các từ tiếng Anh phổ biến có thể viết IN HOA toàn bộ (ví dụ AGENTS.md, README.md, CODE): không đánh vần từng chữ
UPPER_WORDS = {
    "CODE", "DOCS", "FILE", "DATA", "TEST", "MAIN", "TRUE", "INFO", "WARN", "HELP", "OPEN", "USER",
    "TEAM", "WORK", "RULE", "TODO", "DONE", "NOTE", "PLAY", "STOP", "NEXT", "BACK", "HOME", "EDIT",
    "SAVE", "LOAD", "TIME", "NAME", "TYPE", "LIST", "MODE", "CORE", "BASE", "ROOT", "NODE", "EDGE",
    "FAST", "FREE", "LIVE", "REAL", "HIGH", "GOOD", "BEST", "MORE", "LESS", "ZERO", "BETA", "CHAT",
    "BLOG", "NEWS", "PAGE", "SITE", "LINK", "MENU", "ICON", "LOGO", "TEXT", "SIZE", "GAME", "HERO",
    "BOSS", "KING", "GOLD", "DARK", "DEEP", "SAFE", "LOCK", "HASH", "SEED", "TREE", "GRID", "CELL",
    "ZONE", "LINE", "LOOP", "PIPE", "FLOW", "WAVE", "PING", "PUSH", "PULL", "FORK", "DIFF", "LOGS",
    "BUGS", "APPS", "JOBS", "META", "SPEC", "MOCK", "HOOK", "DEPS", "ARGS", "FLAG", "VARS", "KEYS",
    "ROWS", "COLS", "REFS", "TAGS", "TIPS", "BITS", "BYTE", "WORD", "CHAR", "BOOL", "ENUM", "FUNC",
    "EXEC", "EVAL", "CALL", "EXIT", "WAIT", "KILL", "JOIN", "READ", "TRIM", "SORT", "FIND", "MAKE",
    "LINT", "PROD", "DUNE", "GROK", "SLOP",
}


def split_camel_case(text: str) -> str:
    """Tách định danh tiếng Anh camelCase/PascalCase (vd useEffect -> use Effect, ElectronMain -> Electron Main)."""
    def _split(m: re.Match) -> str:
        tok = m.group(0)
        if len(tok) < 6:
            return tok
        out = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tok)
        out = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", out)
        return out

    return re.sub(r"\b[A-Za-z]*[a-z][A-Z][A-Za-z]*\b", _split, text)


_RATIO_CUE = re.compile(
    r"\b(?:t[ỉỷ] (?:lệ|số)|khung hình|khung ảnh|màn hình)"
    r"(?:\s+[\w-]+){0,4}\s*[:=]?\s*$", re.IGNORECASE)
_PAIR = re.compile(r"(?<![\w:])(\d{1,6})\s*:\s*(\d{1,6})(?![\w:])")
_DURATION_CUE = re.compile(
    r"\b(?:thời lượng|kéo dài|(?:video|clip|đoạn phim|bài hát) dài)"
    r"(?:\s+(?:là|khoảng|của video))?\s*[:=]?\s*$", re.IGNORECASE)
_CLOCK_SUFFIX = re.compile(r"\s*(?:sáng|trưa|chiều|tối(?!\s+(?:ưu|đa|thiểu)\b)|đêm|[ap]m|phút)\b", re.IGNORECASE)

EN_SMALL = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
)
_EN_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_EN_VALUES = {word: i for i, word in enumerate(EN_SMALL)}
_EN_VALUES.update({word: i * 10 for i, word in enumerate(_EN_TENS, 2)})
_EN_VALUES.update({"a": 1, "an": 1})
_COUNT = (r"(?:\d{1,6}|(?:(?:" + "|".join(_EN_TENS) + r")(?:[-\s]+(?:" + "|".join(EN_SMALL[1:10])
          + r"))?|" + "|".join(EN_SMALL) + r"|an?)\b)")
_EN_DURATION = re.compile(
    rf"(?<![\w.])({_COUNT})\s*(hours?|hrs?|h|minutes?|mins?|m)\s*,?\s*(?:and\s+)?"
    rf"({_COUNT})\s*(minutes?|mins?|m|seconds?|secs?|s)\b", re.IGNORECASE)


def english_durations(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Quy cụm giờ–phút và phút–giây về số để đọc và đối chiếu cùng một cách."""
    durations = []
    text = re.sub(r"\b(?:an? hour and a half|one (?:hour and a half|and a half hours))\b",
                  "1 hour 30 minutes", text, flags=re.IGNORECASE)

    def count(token: str) -> int:
        return int(token) if token.isdecimal() else sum(_EN_VALUES[w] for w in re.split(r"[-\s]+", token.lower()))

    def replace(m: re.Match) -> str:
        pair = (m[2][0] + m[4][0]).lower()
        if pair not in ("hm", "ms"):
            return m[0]
        left, right = ("hour", "minute") if pair == "hm" else ("minute", "second")
        a, b = count(m[1]), count(m[3])
        durations.append((a, b, pair))
        return f"{a} {left}{'s' if a != 1 else ''} {b} {right}{'s' if b != 1 else ''}"

    return _EN_DURATION.sub(replace, text), durations


def _localize_duration(vi: str, en: str) -> str:
    """Chỉ thêm đơn vị khi xác định được một mốc. Giữ nguyên giá trị phía Việt để rà số."""
    pairs = list(_PAIR.finditer(vi))
    if len(pairs) != 1:
        return vi
    m = pairs[0]
    if (not _DURATION_CUE.search(vi[:m.start()]) or not re.fullmatch(r"[0-5]\d", m[2])
            or _CLOCK_SUFFIX.match(vi[m.end():])):
        return vi
    a, b = int(m[1]), int(m[2])
    # Không thay con số phía Việt bằng số nguồn, kể cả khi bản dịch sai.
    _, durations = english_durations(en)
    if len(durations) > 1:
        return vi
    units = None
    if durations:
        first, second, units = durations[0]
        # Bản ghi số và phần giải thích bằng chữ có thể cùng chỉ một mốc.
        if any((int(p[1]), int(p[2])) != (first, second) for p in _PAIR.finditer(en)):
            return vi
    if units == "ms":
        value = f"{a} phút {b} giây"
    elif units == "hm" or re.search(r"\bhh?:mm\b(?!:ss)", en, re.IGNORECASE):
        value = f"{a} giờ {b} phút"
    else:
        return vi
    return vi[:m.start()] + value + vi[m.end():]


def _read_pairs(text: str) -> str:
    ratio_end = None

    def replace(match: re.Match) -> str:
        nonlocal ratio_end
        left, right = match.groups()
        prefix, suffix = text[:match.start()], text[match.end():]
        continued = ratio_end is not None and re.fullmatch(
            r"\s*(?:,|,?\s*(?:và|hoặc|hay))\s*", text[ratio_end:match.start()], re.IGNORECASE)
        ratio_end = None
        clock = _CLOCK_SUFFIX.match(suffix) or re.search(r"\b(?:lúc|vào|đến|từ)\s*$", prefix, re.IGNORECASE)
        valid_seconds = len(right) == 2 and int(right) < 60
        if valid_seconds and not clock and _DURATION_CUE.search(prefix):
            minutes, seconds = int(left), int(right)
            parts = [read_int(minutes) + " phút"] if minutes else []
            if seconds or not minutes:
                parts.append(read_int(seconds) + " giây")
            return " ".join(parts)
        ratio = not clock and (continued or _RATIO_CUE.search(prefix))
        if ratio or not valid_seconds or int(left) > 23:
            if ratio:
                ratio_end = match.end()
            return f"{read_number(left)} trên {read_number(right)}"
        hour = read_int(int(left)) + " giờ"
        if right == "00":
            return hour
        if right.startswith("0"):
            unit = "" if re.match(r"\s*phút\b", suffix, re.IGNORECASE) else " phút"
            return hour + " lẻ " + read_int(int(right)) + unit
        return hour + " " + read_int(int(right))

    return _PAIR.sub(replace, text)


def _read_date(m: re.Match) -> str:
    if not m[1] and not m[4]:
        return m[0]  # Hai số thiếu chữ “ngày” còn có thể là phân số hoặc 24/7.
    date = f"{m[1] or 'ngày'} {read_int(int(m[2]))} tháng {read_int(int(m[3]))}"
    return date + (f" năm {read_int(int(m[4]))}" if m[4] else "")


def expand_numbers(text: str) -> str:
    def number(token: str) -> str:
        return read_number(token, vietnamese=True)

    # thứ 1, thứ 4
    text = re.sub(r"\bthứ\s+1\b", "thứ nhất", text, flags=re.IGNORECASE)
    text = re.sub(r"\bthứ\s+4\b", "thứ tư", text, flags=re.IGNORECASE)
    # ngày chuẩn ISO: 2024-05-01 (tránh dính quy tắc khoảng 5-10)
    text = re.sub(
        r"(?:\b(?:ngày|năm)\s+)?\b((?:19|20)\d{2})-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])\b",
        lambda m: f"ngày {read_int(int(m.group(3)))} tháng {read_int(int(m.group(2)))} năm {read_int(int(m.group(1)))}",
        text,
        flags=re.IGNORECASE,
    )
    # thập niên: 1990s, 2000s, 80s (tránh dính đơn vị "s" = giây)
    text = re.sub(r"\b(thập niên|thập kỷ|những năm|đầu những năm|cuối những năm)\s+(\d{1,3}0)s\b",
                  lambda m: m[1] + " " + read_int(int(m[2])), text, flags=re.IGNORECASE)
    text = re.sub(r"\b((?:19|20)\d0)s\b", lambda m: read_int(int(m[1])), text)
    # Tỷ lệ và giờ có chung dấu hai chấm. Không tách một phần của mốc giờ có giây.
    text = re.sub(r"(?<![\w:])([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)(?![\w:])",
                  lambda m: f"{read_int(int(m[1]))} giờ {read_int(int(m[2]))} phút {read_int(int(m[3]))} giây", text)
    # Đọc trọn địa chỉ IPv4 trước khi tách tỷ lệ, giờ hoặc số nhóm nghìn.
    text = re.sub(r"(?<![\w.])((?:\d{1,3}\.){3}\d{1,3}):(\d{1,5})(?![\w:])",
                  lambda m: " chấm ".join(map(read_number, m[1].split("."))) + " cổng " + read_number(m[2]), text)
    text = _read_pairs(text)
    text = re.sub(r"(?<![\w/])(?:(ngày)\s+)?(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?:/(\d{4}))?(?![\w/])",
                  _read_date, text, flags=re.IGNORECASE)
    # Xử lý khoảng và dấu âm trước khi thay số kèm đơn vị thành chữ.
    text = text.replace("−", "-")
    text = re.sub(r"(?<=\d)(\s*(?:%|" + UNIT_PATTERN + r"))?\s*[-–—]\s*(?=-?\d)", r"\1 đến ", text)
    text = re.sub(r"(?<=[A-Za-z])-(?=\d)", " ", text)
    text = re.sub(r"([$€£¥])-(?=\d)", r"âm \1", text)
    text = re.sub(r"(?<!\w)-\s*(?=[$€£¥]?\d)", "âm ", text)
    # Giữ ngày tháng và đường dẫn, chỉ đọc phân số độc lập.
    def fraction(m: re.Match) -> str:
        if m[0] == "24/7" and not re.search(r"\b(?:phân số|phép chia)\s*$", m.string[:m.start()], re.IGNORECASE):
            return "hai mươi tư trên bảy"
        denominator = "tư" if m[2] == "4" else number(m[2])
        unit = " " + UNIT_NAMES[m[3]] if m[3] else ""
        return f"{number(m[1])} phần {denominator}{unit}"

    text = re.sub(r"(?<![\w/])(\d+)\s*/\s*([1-9]\d*)(?:\s?(" + UNIT_PATTERN + r"))?(?![\w/])",
                  fraction, text)
    # tiền tệ đứng trước: $5, $5 triệu, $3.5M
    scale_re = "|".join(sorted(map(re.escape, SCALES), key=len, reverse=True))
    for sym, name in CURRENCY_BEFORE.items():
        text = re.sub(re.escape(sym) + r"\s?(" + NUM + r")(?:\s?(" + scale_re + r")(?![\w]))?",
                      lambda m, name=name: f"{number(m.group(1))}"
                      + (f" {SCALES[m.group(2)]}" if m.group(2) else "") + f" {name}", text)
    # tiền tệ đứng sau
    cur_re = "|".join(sorted(map(re.escape, CURRENCY_AFTER), key=len, reverse=True))
    text = re.sub(r"(" + NUM + r")\s?(" + cur_re + r")(?![\w])",
                  lambda m: f"{number(m.group(1))} {CURRENCY_AFTER[m.group(2)]}", text)
    # phần trăm
    text = re.sub(r"(" + NUM + r")\s?%", lambda m: f"{number(m.group(1))} phần trăm", text)
    # đơn vị
    text = NUMBER_WITH_UNIT.sub(lambda m: f"{number(m[1])} {UNIT_NAMES[m[2]]}", text)
    # x2 -> nhân hai
    text = re.sub(r"(?<![\w])x(\d+)\b", lambda m: f"nhân {read_number(m.group(1))}", text)
    # còn lại: mọi con số (chèn khoảng trắng nếu số dính sát chữ như Web3, MP4, 5G, 3D, GPT 4o, H2O)
    def _repl_num(m: re.Match) -> str:
        s, e = m.start(), m.end()
        pre = " " if s > 0 and text[s - 1].isalpha() else ""
        post = " " if e < len(text) and text[e].isalpha() else ""
        return pre + number(m.group(0)) + post

    text = re.sub(NUM, _repl_num, text)
    return text


SYMBOLS = {"&": " và ", "+": " cộng ", "=": " bằng ", "@": " a còng ", "%": " phần trăm ", "#": " ",
           "*": " ", "_": " ", "~": " ", "|": " ", "/": " ", "\\": " "}


def _normalize_text(text: str) -> str:
    text = text.replace("…", "...").replace("“", "").replace("”", "").replace('"', "")
    text = re.sub(r"[«»\[\]{}()]", ",", text)
    text = expand_numbers(text)
    # Ngôn ngữ lập trình C++, C#, F# (xử lý trước khi SYMBOLS xóa '#' hoặc tách '+')
    text = re.sub(r"(?<![\w])([Cc])\+\+(?![\w+])", r"\1 cộng cộng", text)
    text = re.sub(r"(?<![\w])([CFcf])#(?![\w#])", r"\1 thăng", text)
    for sym, rep in SYMBOLS.items():
        text = text.replace(sym, rep)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", " ", text)  # emoji
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)  # bỏ khoảng trắng trước dấu
    text = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)  # dấu phẩy lặp
    text = re.sub(r"[,;:]\s*([.!?])", r"\1", text)  # phẩy ngay trước dấu kết câu
    text = re.sub(r"([,;:.!?])(?=[^\s\d.,!?;:])", r"\1 ", text)  # cách sau dấu
    # Không chèn khoảng trắng vào giữa tên file và đuôi mở rộng (vd AGENTS.md, config.yaml)
    text = re.sub(r"(?<=[A-Za-z0-9_-])\.\s+(?=(?:md|py|js|ts|tsx|jsx|json|ya?ml|html|css|csv|txt|sh|env)\b)", ".", text)
    text = re.sub(r"^[\s,;:.]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


BILINGUAL_PRE_FIXES = [
    (r"\bASP\.NET\b", "ASP dot NET"),
    (r"(?<!\w)\.NET\b", "dot NET"),
    (r"\bVSCode\b", "VS Code"),
    (r"\bNext\.js\b", "Next JS"),
    (r"\bNode\.js\b", "Node JS"),
    (r"\bVue\.js\b", "Vue JS"),
    (r"\bNuxt\.js\b", "Nuxt JS"),
    (r"\bReact\.js\b", "React JS"),
    (r"\bThree\.js\b", "Three JS"),
    (r"\bExpress\.js\b", "Express JS"),
    (r"\bD3\.js\b", "D3 JS"),
    (r"\bxAI\b", "Ex AI"),
    (r"\bSpaceX\b", "Space ex"),
    (r"\bOAuth\b", "oauth"),
]

# Đuôi tệp mà sea-g2p hay biến dấu chấm thành dấu phẩy/chấm hết câu (vd index.tsx -> "index, tsx", .env -> ", env")
_BILINGUAL_BROKEN_EXTS = ("tsx", "jsx", "ts", "css", "html", "env", "toml", "sql")
_BILINGUAL_DOTFILES = ("env", "gitignore", "eslintrc", "prettierrc", "dockerignore", "npmrc", "bashrc", "zshrc")
# Viết tắt kỹ thuật viết HOA >= 4 chữ giữ nguyên dạng in hoa (không hạ chữ thường như từ thường)
_BILINGUAL_KEEP_UPPER = {
    "HTTPS", "HTTP", "ASCII", "MYSQL", "OAUTH", "JSON", "HTML", "YAML", "TOML", "WASM",
    "ONNX", "GGUF", "SIMD", "LLVM", "NVME", "VRAM", "GRPC", "CRUD", "CORS", "REST",
    "SAAS", "PAAS", "IAAS", "PNPM", "CUDA", "LORA", "OPENAI",
}


def _fix_bilingual_allcaps(text: str) -> str:
    """Hạ chữ thường các từ tiếng Anh viết HOA toàn bộ đứng độc lập (vd AGENTS, CLAUDE, README)
    để sea-g2p không đánh vần từng chữ cái tiếng Việt ('a gờ e nờ tê ét'). Không đụng tên tệp có đuôi (.md)."""
    def _repl(m: re.Match) -> str:
        tok = m.group(1)
        if tok in _BILINGUAL_KEEP_UPPER:
            return tok
        if tok in UPPER_WORDS or (len(tok) >= 5 and any(ch in "AEIOU" for ch in tok)):
            return tok.lower()
        return tok

    return re.sub(r"(?<![\w.])([A-Z]{4,})(?![\w.])", _repl, text)


def _fix_bilingual_extensions(text: str) -> str:
    """Sửa các đuôi tệp & dotfile bị sea-g2p biến dấu chấm thành ngắt câu (index.tsx -> index dot tsx, .env -> dot env)."""
    dot_re = "|".join(_BILINGUAL_DOTFILES)
    text = re.sub(rf"(?<![A-Za-z0-9_])\.({dot_re})(?![A-Za-z0-9_])", r"dot \1", text, flags=re.IGNORECASE)
    ext_re = "|".join(_BILINGUAL_BROKEN_EXTS)
    text = re.sub(rf"(?<=[A-Za-z0-9_-])\.({ext_re})(?![A-Za-z0-9_])", r" dot \1", text, flags=re.IGNORECASE)
    return text


EMOTION_CUES_RE = re.compile(
    r"\[(?:cười|thở dài|hắng giọng|chuckle|sigh|clear throat)\]",
    re.IGNORECASE,
)


def normalize_bilingual(text: str, *, legacy_allcaps: bool = False) -> str:
    """Chuẩn hóa nhẹ cho TTS song ngữ Việt–Anh (VieNeu v3 Turbo): giữ nguyên tiếng Anh,
    giữ nguyên thẻ biểu cảm gốc ([cười], [thở dài], [hắng giọng]), sửa cụm dễ bị sea-g2p Việt hóa sai."""
    cues: list[str] = []

    def _tag(i: int) -> str:
        return "xemotag" + "".join(chr(ord("a") + ((i >> (4 * s)) & 15)) for s in range(3)) + "x"

    def _stash(m: re.Match) -> str:
        cues.append(m.group(0))
        return f" {_tag(len(cues) - 1)} "

    masked = EMOTION_CUES_RE.sub(_stash, text)
    for pat, rep in BILINGUAL_PRE_FIXES:
        masked = re.sub(pat, rep, masked, flags=re.IGNORECASE)
    # Tên miền là một cụm đọc. Không để dấu chấm bị nhận thành cuối câu.
    masked = re.sub(r"\b([A-Za-z][A-Za-z0-9-]*)\.(com|net|org|dev|io|ai|edu|vn|app)\b",
                    r"\1 dot \2", masked, flags=re.IGNORECASE)
    masked = _fix_bilingual_extensions(masked)
    if not legacy_allcaps:
        masked = _fix_bilingual_allcaps(masked)
    out = split_camel_case(_normalize_text(masked))
    for i, cue in enumerate(cues):
        out = re.sub(rf"\b{_tag(i)}\b", cue, out)
    return re.sub(r"\s+", " ", out).strip()


def sanitize_ipa(ipa: str) -> str:
    """Làm sạch chuỗi IPA (từ ChatGPT/từ điển Oxford) về chuẩn âm vị của VieNeu-TTS v3 Turbo (sea-g2p/espeak).

    - Bỏ dấu gạch chéo /.../, ngoặc [...], dấu chấm tách âm tiết (.), dấu nối tie-bar
    - Chuẩn hóa ký tự hay lệch/OOV trong tokenizer VieNeu: ':' -> 'ː', 'g' -> 'ɡ', 'ɝ' -> 'ɜː', 'ər' -> 'ɚ', 'r' -> 'ɹ', 'ɫ' -> 'l', 'ɒ' -> 'ɑː'
    """
    s = str(ipa or "").strip()
    if not s:
        return ""
    s = s.strip("/[]\"'“”")
    s = s.replace("/", " ").replace("[", " ").replace("]", " ").replace(".", "")
    s = s.replace("\u0361", "").replace("\u035c", "")  # bỏ dấu nối t͡ʃ / d͡ʒ gây vỡ token BPE
    s = s.replace(":", "ː")
    s = s.replace("g", "ɡ")
    s = s.replace("ɝː", "ɜː").replace("ɝ", "ɜː")  # ɝ (U+025D) là OOV trong tokenizer VieNeu v3 Turbo
    s = s.replace("ɫ", "l").replace("ɒ", "ɑː")
    s = s.replace("ər", "ɚ").replace("əɹ", "ɚ")
    s = s.replace("r", "ɹ")
    return re.sub(r"\s+", " ", s).strip()


_VN_IPA_MARKER_RE = re.compile(r"[23456]|ɜ(?!ː)|[ɗɓɣ]")
_OXFORD_CONSONANT_STRESS_RE = re.compile(r"[ˈˌ](?=[bcdfghjklmnpqrstvwxyzɡɹɾʃʒθðŋ])")


def validate_ipa_table(raw: dict) -> dict[str, str]:
    """Kiểm tra trọn bảng trước khi áp dụng. Chỉ {} mới xóa hết IPA."""
    from dub.utils import require_json_type

    require_json_type(raw, dict, "Bảng IPA phonemes phải là một đối tượng JSON. Dùng {} nếu muốn xóa hết các mục.")
    clean, names = {}, {}
    for term, value in raw.items():
        if not isinstance(term, str) or not term.strip():
            raise ValueError("Tên trong bảng IPA phonemes không được để trống.")
        term = term.strip()
        ipa = sanitize_ipa(value) if isinstance(value, str) else ""
        if not ipa:
            raise ValueError(f"Phiên âm của “{term}” trong phonemes cần là văn bản không trống.")
        key = term.lower()
        if key in names:
            raise ValueError(f"Trùng tên trong phonemes “{names[key]}” và “{term}”. Hãy giữ một cách đọc.")
        names[key] = term
        clean[term] = ipa
    return clean


def is_native_english_ipa(ipa: str) -> bool:
    """Kiểm tra chuỗi IPA sinh bởi sea-g2p đã là phát âm tiếng Anh sạch (không dính thanh điệu/âm vị Việt)."""
    s = str(ipa or "").strip()
    if not s or "," in s or "." in s:
        return False
    return not bool(_VN_IPA_MARKER_RE.search(s))


def looks_like_oxford_ipa(ipa: str) -> bool:
    """Phát hiện chuỗi IPA viết theo kiểu từ điển Oxford thay vì chuẩn espeak/VieNeu:
    - Đặt dấu trọng âm ˈ/ˌ trước phụ âm (vd ˈsɜːvɚ, kənˈsuːm, ˌsiː ɛl ˈaɪ) thay vì trước nguyên âm (sˈɜːvɚ, kənsˈuːm)
    - Hoặc thiếu hẳn dấu trọng âm ˈ/ˌ ở từ nội dung (vd faɪl, koʊd, ɹɛst) hoặc có âm tiết tiếng Anh tách rời không trọng âm (ˌeɪ piː ˈaɪ).
    """
    s = sanitize_ipa(ipa)
    if not s:
        return False
    if "ˈ" not in s and "ˌ" not in s:
        return True
    if _OXFORD_CONSONANT_STRESS_RE.search(s):
        return True
    toks = s.split()
    return len(toks) >= 2 and any("ˈ" not in t and "ˌ" not in t and len(t) >= 2 for t in toks)


def ipa_skeleton(ipa: str) -> str:
    """Rút gọn khung âm vị (bỏ trọng âm, độ dài, khoảng trắng, quy đồng âm vị gần nhau) để so sánh đồng âm."""
    s = sanitize_ipa(ipa)
    s = re.sub(r"[\sˈˌː]", "", s)
    for src_ch, dst_ch in (("ɾ", "t"), ("ᵻ", "ɪ"), ("ɐ", "ə"), ("ɚ", "ɜ"), ("ɹ̩", "ɜ"), ("z", "s")):
        s = s.replace(src_ch, dst_ch)
    return re.sub(r"(.)\1+", r"\1", s)


def _en_word_syllables(word: str) -> int:
    """Ước lượng số âm tiết của một từ tiếng Anh ASCII (vd Application -> 4, API -> 3)."""
    if word.isupper() and 2 <= len(word) <= 5 and not any(ch in "AEIOU" for ch in word) or word in {"API", "URL", "ASR", "IDE", "GUI", "AI", "UI", "UX", "OS", "IO", "IP", "ID", "CI", "CD", "QA"}:
        return len(word)
    if word.isupper() and 2 <= len(word) <= 4 and word not in UPPER_WORDS:
        return len(word)
    w = word.lower()
    if len(w) <= 4:
        return 1
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups)
    # Âm e câm cuối từ (như interface, codebase, pipe) trừ 1 nếu không phải đuôi -le sau phụ âm (tuple)
    if w.endswith("e") and n > 1 and not (w.endswith("le") and len(w) > 2 and w[-3] not in "aeiouy"):
        n -= 1
    return max(1, n)


def count_syllables_bilingual(text: str, phonemes: dict[str, str] | None = None) -> int:
    """Đếm âm tiết cho câu song ngữ Việt–Anh (từ tiếng Anh đa âm tiết như Application được tính đúng số âm)."""
    clean = EMOTION_CUES_RE.sub(" ", text)
    expanded = expand_numbers(clean)
    total = 0
    if phonemes:
        # Mỗi hạt nhân nguyên âm là một âm tiết. Giữ nguyên nguyên âm đôi của tiếng Anh.
        alts = "|".join(re.escape(k) for k in sorted(phonemes, key=len, reverse=True))

        def count_ipa(match):
            nonlocal total
            ipa = phonemes.get(match[0].lower(), "")
            nuclei = re.findall(r"eɪ|aɪ|ɔɪ|aʊ|oʊ|əʊ|[aeiouɑæɒɛɪɔʊʌəɚɜɝ]", ipa)
            if not nuclei:
                return match[0]
            total += len(nuclei)
            return " "

        expanded = re.sub(r"(?<!\w)(?<!\w['’])(?:" + alts + r")(?!['’]?\w)", count_ipa, expanded, flags=re.IGNORECASE)
    for tok in re.findall(r"[^\W\d_]+", expanded):
        if tok.isascii() and (len(tok) >= 5 or (tok.isupper() and 2 <= len(tok) <= 4)):
            total += _en_word_syllables(tok)
        else:
            total += 1
    return total
