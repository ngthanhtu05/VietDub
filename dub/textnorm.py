"""Chuẩn hóa văn bản tiếng Việt trước khi đưa vào TTS: số, đơn vị, tiền tệ, viết tắt, cách đọc tên riêng."""

from __future__ import annotations

import re

DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
GROUP_UNITS = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]

LETTERS = {
    "A": "ây", "B": "bi", "C": "xi", "D": "đi", "E": "i", "F": "ép", "G": "gi", "H": "ếch", "I": "ai",
    "J": "giây", "K": "kây", "L": "eo", "M": "em", "N": "en", "O": "âu", "P": "pi", "Q": "kiu", "R": "a",
    "S": "ét", "T": "ti", "U": "diu", "V": "vi", "W": "đắp liu", "X": "ích", "Y": "oai", "Z": "dét",
}

# Đơn vị đứng sau số. Thứ tự: dài trước, ngắn sau.
UNITS = [
    ("km/h", "ki lô mét trên giờ"), ("m/s", "mét trên giây"), ("mAh", "mi li am pe giờ"),
    ("GHz", "gi ga héc"), ("MHz", "mê ga héc"), ("kHz", "ki lô héc"), ("Hz", "héc"),
    ("TB", "tê ra bai"), ("GB", "gi ga bai"), ("MB", "mê ga bai"), ("KB", "ki lô bai"), ("kB", "ki lô bai"),
    ("fps", "khung hình trên giây"), ("°C", "độ xê"), ("°F", "độ ép"), ("°", "độ"),
    ("km²", "ki lô mét vuông"), ("m²", "mét vuông"), ("m2", "mét vuông"), ("m³", "mét khối"),
    ("km", "ki lô mét"), ("kg", "ki lô gam"), ("mg", "mi li gam"), ("ml", "mi li lít"), ("cm", "xen ti mét"),
    ("mm", "mi li mét"), ("ms", "mi li giây"), ("kW", "ki lô oát"), ("kWh", "ki lô oát giờ"),
    ("g", "gam"), ("m", "mét"), ("l", "lít"), ("W", "oát"), ("V", "vôn"), ("h", "giờ"), ("s", "giây"),
    ("K", "ca"), ("x", "lần"),
]
CURRENCY_BEFORE = {"$": "đô la", "€": "ơ rô", "£": "bảng Anh", "¥": "yên"}
CURRENCY_AFTER = {"USD": "đô la", "usd": "đô la", "VND": "đồng", "vnđ": "đồng", "VNĐ": "đồng", "đ": "đồng",
                  "EUR": "ơ rô"}
SCALES = {"k": "nghìn", "K": "nghìn", "nghìn": "nghìn", "ngàn": "nghìn", "triệu": "triệu", "tỷ": "tỷ", "tỉ": "tỷ",
          "million": "triệu", "billion": "tỷ", "M": "triệu", "B": "tỷ"}

NUM = r"\d+(?:[.,]\d+)*"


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


def read_number(token: str) -> str:
    """Đọc một chuỗi số có thể chứa dấu phân cách nghìn hoặc thập phân (kiểu Việt hoặc kiểu Anh)."""
    seps = set(re.findall(r"[.,]", token))
    int_part, frac = token, ""
    if len(seps) == 2:  # 1.234,5 hoặc 1,234.5: dấu cuối cùng là dấu thập phân
        last = max(token.rfind("."), token.rfind(","))
        int_part, frac = token[:last], token[last + 1:]
        int_part = re.sub(r"[.,]", "", int_part)
    elif len(seps) == 1:
        if re.fullmatch(r"[1-9]\d{0,2}(?:[.,]\d{3})+", token):  # nhóm nghìn: 1.000, 10,000 (không bắt đầu bằng 0)
            int_part = re.sub(r"[.,]", "", token)
        else:
            parts = re.split(r"[.,]", token)
            if len(parts) == 2:
                int_part, frac = parts
            else:  # chuỗi lạ như 1.2.3: đọc từng phần
                return " chấm ".join(read_number(p) for p in parts)
    if len(int_part) > 1 and int_part.startswith("0"):
        text = read_digits(int_part)
    elif len(int_part) > 15:
        text = read_digits(int_part)
    else:
        text = read_int(int(int_part))
    if frac:
        frac_text = read_digits(frac) if (frac.startswith("0") or len(frac) > 2) else read_int(int(frac))
        text += " phẩy " + frac_text
    return text


# ---------------------------------------------------------------- chuẩn hóa

def _sub_term(text: str, term: str, repl: str) -> str:
    """Thay cụm từ theo ranh giới từ. Viết tắt in hoa ngắn (<=4 chữ như AI, OS, RAM) khớp phân biệt
    hoa/thường để không đụng nhầm từ tiếng Việt (ví dụ "ai", "ram")."""
    pattern = r"(?<![\w])" + re.escape(term) + r"(?![\w])"
    flags = 0 if (term.isupper() and term.isascii() and len(term) <= 4) else re.IGNORECASE
    return re.sub(pattern, lambda _m: repl, text, flags=flags)


def apply_readings(text: str, glossary: list[dict]) -> str:
    """Thay tên riêng, thuật ngữ bằng cột "đọc là" trong glossary/từ điển phát âm (cụm dài thay trước)."""
    pairs = []
    seen = set()
    for row in glossary:
        reading = (row.get("doc_la") or "").strip()
        if not reading:
            continue
        for term in (row.get("vi", "").strip(), row.get("en", "").strip(), row.get("term", "").strip()):
            if not term:
                continue
            key = (term if (term.isupper() and term.isascii() and len(term) <= 4) else term.lower())
            if key not in seen:
                seen.add(key)
                pairs.append((term, reading))
    for term, reading in sorted(pairs, key=lambda p: -len(p[0])):
        text = _sub_term(text, term, reading)
    return text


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

FILE_EXTENSIONS = {
    "md": "chấm em đi",
    "py": "chấm pai",
    "js": "chấm giây ét",
    "ts": "chấm ti ét",
    "tsx": "chấm ti ét ích",
    "jsx": "chấm giây ét ích",
    "json": "chấm giây sơn",
    "yaml": "chấm da mồ",
    "yml": "chấm da mồ",
    "csv": "chấm xi ét vi",
    "txt": "chấm ti ích ti",
    "html": "chấm ếch ti em eo",
    "css": "chấm xi ét ét",
    "sh": "chấm ét ếch",
    "env": "chấm i en vi",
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


def expand_file_extensions(text: str) -> str:
    """Đọc đuôi tệp phổ biến đứng sau tên file (vd AGENTS.md -> AGENTS chấm em đi)."""
    ext_re = "|".join(sorted(FILE_EXTENSIONS, key=len, reverse=True))
    return re.sub(
        r"(?<=[A-Za-z0-9_-])\.(" + ext_re + r")(?![A-Za-z0-9_])",
        lambda m: " " + FILE_EXTENSIONS[m.group(1).lower()],
        text,
        flags=re.IGNORECASE,
    )


def spell_acronyms(text: str) -> str:
    """GPU -> "gi pi diu". Chỉ đánh vần viết tắt thực sự, tránh đánh vần từ tiếng Anh viết HOA (vd AGENTS, README)."""
    def _repl(m: re.Match) -> str:
        tok = m.group(0)
        if tok in UPPER_WORDS:
            return tok
        # Từ 5–6 chữ HOA có nguyên âm (AGENTS, README, MODEL...) thường là từ tiếng Anh viết hoa chứ không phải viết tắt
        if len(tok) >= 5 and any(ch in "AEIOU" for ch in tok):
            return tok
        return " ".join(LETTERS[ch] for ch in tok)

    return re.sub(r"(?<![\w])[A-Z]{2,6}(?![\w])", _repl, text)


def expand_numbers(text: str) -> str:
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
    text = re.sub(r"(?<![\w])((?:19|20)\d0|[5-9]0)s(?![\w])", lambda m: read_int(int(m.group(1))), text)
    # giờ:phút
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b",
                  lambda m: f"{read_int(int(m.group(1)))} giờ" + ("" if m.group(2) == "00"
                                                                  else f" {read_int(int(m.group(2)))}"), text)
    # tiền tệ đứng trước: $5, $5 triệu, $3.5M
    scale_re = "|".join(sorted(map(re.escape, SCALES), key=len, reverse=True))
    for sym, name in CURRENCY_BEFORE.items():
        text = re.sub(re.escape(sym) + r"\s?(" + NUM + r")(?:\s?(" + scale_re + r")(?![\w]))?",
                      lambda m, name=name: f"{read_number(m.group(1))}"
                      + (f" {SCALES[m.group(2)]}" if m.group(2) else "") + f" {name}", text)
    # tiền tệ đứng sau
    cur_re = "|".join(sorted(map(re.escape, CURRENCY_AFTER), key=len, reverse=True))
    text = re.sub(r"(" + NUM + r")\s?(" + cur_re + r")(?![\w])",
                  lambda m: f"{read_number(m.group(1))} {CURRENCY_AFTER[m.group(2)]}", text)
    # phần trăm
    text = re.sub(r"(" + NUM + r")\s?%", lambda m: f"{read_number(m.group(1))} phần trăm", text)
    # khoảng: 5-10, 5–10
    text = re.sub(r"(?<![\w.,])(" + NUM + r")\s?[-–]\s?(" + NUM + r")(?![\w])",
                  lambda m: f"{m.group(1)} đến {m.group(2)}", text)
    # tách gạch nối giữa chữ và số (vd GPT-4o -> GPT 4o, Llama-3.1 -> Llama 3.1)
    text = re.sub(r"(?<=[A-Za-z])-(?=\d)", " ", text)
    # số âm
    text = re.sub(r"(?<![\w.,])-(\d)", r"âm \1", text)
    # đơn vị
    for unit, name in UNITS:
        text = re.sub(r"(?<![A-Za-z])(" + NUM + r")\s?" + re.escape(unit) + r"(?![\w])",
                      lambda m, name=name: f"{read_number(m.group(1))} {name}", text)
    # x2 -> nhân hai
    text = re.sub(r"(?<![\w])x(\d+)\b", lambda m: f"nhân {read_number(m.group(1))}", text)
    # còn lại: mọi con số (chèn khoảng trắng nếu số dính sát chữ như Web3, MP4, 5G, 3D, GPT 4o, H2O)
    def _repl_num(m: re.Match) -> str:
        s, e = m.start(), m.end()
        pre = " " if s > 0 and text[s - 1].isalpha() else ""
        post = " " if e < len(text) and text[e].isalpha() else ""
        return pre + read_number(m.group(0)) + post

    text = re.sub(NUM, _repl_num, text)
    return text


SYMBOLS = {"&": " và ", "+": " cộng ", "=": " bằng ", "@": " a còng ", "%": " phần trăm ", "#": " ",
           "*": " ", "_": " ", "~": " ", "|": " ", "/": " ", "\\": " "}


def normalize(text: str, glossary: list[dict] | None = None, acronyms: bool = True,
              lowercase: bool = False) -> str:
    text = text.replace("…", "...").replace("“", "").replace("”", "").replace('"', "")
    text = re.sub(r"[«»\[\]{}()]", ",", text)
    if glossary:
        text = apply_readings(text, glossary)
    if acronyms:
        text = expand_file_extensions(text)
    if glossary or lowercase:
        split_text = split_camel_case(text)
        if split_text != text:
            text = apply_readings(split_text, glossary) if glossary else split_text
    text = expand_numbers(text)
    # Ngôn ngữ lập trình C++, C#, F# (xử lý trước khi SYMBOLS xóa '#' hoặc tách '+')
    text = re.sub(r"(?<![\w])([Cc])\+\+(?![\w+])", r"\1 cộng cộng", text)
    text = re.sub(r"(?<![\w])([CFcf])#(?![\w#])", r"\1 thăng", text)
    for sym, rep in SYMBOLS.items():
        text = text.replace(sym, rep)
    if acronyms:
        text = spell_acronyms(text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", " ", text)  # emoji
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)  # bỏ khoảng trắng trước dấu
    text = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)  # dấu phẩy lặp
    text = re.sub(r"[,;:]\s*([.!?])", r"\1", text)  # phẩy ngay trước dấu kết câu
    text = re.sub(r"([,;:.!?])(?=[^\s\d.,!?;:])", r"\1 ", text)  # cách sau dấu
    # Không chèn khoảng trắng vào giữa tên file và đuôi mở rộng (vd AGENTS.md, config.yaml)
    text = re.sub(r"(?<=[A-Za-z0-9_-])\.\s+(?=(?:md|py|js|ts|tsx|jsx|json|ya?ml|html|css|csv|txt|sh|env)\b)", ".", text)
    text = re.sub(r"^[\s,;:.]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if lowercase:
        text = text.lower()
    return text


BILINGUAL_PRE_FIXES = [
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


def normalize_bilingual(text: str) -> str:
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
    masked = _fix_bilingual_extensions(masked)
    masked = _fix_bilingual_allcaps(masked)
    out = split_camel_case(normalize(masked, None, acronyms=False, lowercase=False))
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
    if len(toks) >= 2 and any("ˈ" not in t and "ˌ" not in t and len(t) >= 2 for t in toks):
        return True
    return False


def ipa_skeleton(ipa: str) -> str:
    """Rút gọn khung âm vị (bỏ trọng âm, độ dài, khoảng trắng, quy đồng âm vị gần nhau) để so sánh đồng âm."""
    s = sanitize_ipa(ipa)
    s = re.sub(r"[\sˈˌː]", "", s)
    for src_ch, dst_ch in (("ɾ", "t"), ("ᵻ", "ɪ"), ("ɐ", "ə"), ("ɚ", "ɜ"), ("ɹ̩", "ɜ"), ("z", "s")):
        s = s.replace(src_ch, dst_ch)
    return re.sub(r"(.)\1+", r"\1", s)


def count_syllables(text: str) -> int:
    """Số âm tiết = số tiếng (chữ) sau khi đã chuẩn hóa số thành chữ."""
    return len(re.findall(r"[^\W\d_]+", text))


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

        expanded = re.sub(r"(?<!\w)(?<!\w['’])(?:" + alts + r")(?!['’]?\w)", count_ipa, expanded, flags=re.I)
    for tok in re.findall(r"[^\W\d_]+", expanded):
        if tok.isascii() and (len(tok) >= 5 or (tok.isupper() and 2 <= len(tok) <= 4)):
            total += _en_word_syllables(tok)
        else:
            total += 1
    return total
