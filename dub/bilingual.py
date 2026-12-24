"""Giữ IPA của cụm tiếng Anh qua cả hai lượt chuẩn hóa của VieNeu v3 Turbo."""
from __future__ import annotations

import re
from functools import lru_cache

VERSION = 1

# Chỉ áp dụng cách đọc mặc định của chữ viết tắt khi đúng chữ HOA.
_INITIALS = {
    "AI": "ˈeɪ ˈaɪ", "API": "ˈeɪ pˈiː ˈaɪ", "CPU": "sˈiː pˈiː jˈuː",
    "GPU": "dʒˈiː pˈiː jˈuː", "RAM": "ɹˈæm", "SDK": "ˈɛs dˈiː kˈeɪ",
    "IDE": "ˈaɪ dˈiː ˈiː", "UI": "jˈuː ˈaɪ", "UX": "jˈuː ˈɛks",
    "USB": "jˈuː ˈɛs bˈiː", "SSD": "ˈɛs ˈɛs dˈiː", "PHP": "pˈiː ˈeɪtʃ pˈiː",
    "GPT": "dʒˈiː pˈiː tˈiː", "JS": "dʒˈeɪ ˈɛs", "IT": "ˈaɪ tˈiː",
}
# Tên ghép sau normalize_bilingual. Ưu tiên từ điển riêng và từ điển chung.
_NAMES = {
    "java script": "dʒˈɑːvəskɹˌɪpt", "type script": "tˈaɪpskɹˌɪpt",
    "mongo db": "mˈɑːŋɡoʊ dˈiː bˈiː", "postgre sql": "pˈoʊstɡɹɛs kjˈuː ˈɛl",
    "git hub": "ɡˈɪthʌb", "git lab": "ɡˈɪtlæb", "node js": "nˈoʊd dʒˈeɪ ˈɛs",
    "chat gpt": "tʃˈæt dʒˈiː pˈiː tˈiː", "open ai": "ˈoʊpən ˈeɪ ˈaɪ",
    "rabbit mq": "ɹˈæbɪt ˈɛm kjˈuː", "lang chain": "lˈæŋ tʃˈeɪn",
    "fast api": "fˈæst ˈeɪ pˈiː ˈaɪ", "asp dot net": "ˈeɪ ˈɛs pˈiː dˈɑːt nˈɛt",
}


@lru_cache(maxsize=16)
def _terms(keys: tuple[str, ...]):
    names = set(_NAMES) | {k.lower() for k in _INITIALS}
    names.update(k for k in keys if k.isascii() and len(k) >= 2 and re.fullmatch(r"[a-z][a-z. +#-]*[a-z]", k))
    for name in tuple(names):
        if " dot " in name:
            base, suffix = name.split(" dot ", 1)
            names.update(f"{form} dot {suffix}" for form in keys if form.replace(" ", "") == base)
    # Không để một khóa ngắn ăn mất phần đầu của cụm nhiều từ.
    pattern = "|".join(re.escape(k) for k in sorted(names, key=lambda k: (-len(k), k)))
    return re.compile(r"(?<!\w)(?<!\w['’])(?:" + pattern + r")(?!['’]?\w)", re.IGNORECASE)


def matches(text: str, dictionary: dict):
    """Danh sách khớp trước khi thư viện đổi tên thành chữ cái hoặc thẻ tiếng Anh."""
    if not dictionary:
        return
    for match in _terms(tuple(dictionary)).finditer(text):
        term = match[0]
        key = term.lower()
        if key in ("ai", "go") and term != "AI":
            continue
        if key in ("ram", "ui", "it") and not term.isupper():
            continue
        compact = key.replace(" ", "")
        if " dot " in key:
            compact = key.replace(" dot ", ".").replace(" ", "")
        ipa = dictionary.get(key) or dictionary.get(compact) or _NAMES.get(key) or _INITIALS.get(term)
        if ipa:
            yield match, ipa


def readings(text: str, dictionary: dict) -> dict[str, str]:
    return {m[0]: ipa for m, ipa in matches(text, dictionary)}


def prepare(texts: list[str], dictionary: dict) -> tuple[list[str], dict]:
    """Dùng bí danh cục bộ cho từng lô, không ghi bí danh vào lời, chỉ mục hoặc phụ đề.

    VieNeu khớp IPA sau chuẩn hóa và bỏ qua các đoạn <en>. Một từ chữ thường
    ổn định giúp đưa trọn cụm vào đúng một mục IPA trước khi thư viện tách câu.
    """
    if not dictionary:
        return texts, dictionary
    used = " ".join(texts).casefold()
    # Các từ đồng tự đã được nhận diện có phân biệt hoa/thường bên trên.
    # Không để lượt so khớp chữ thường của thư viện đổi cả "ram" hoặc "ui".
    combined = {k: v for k, v in dictionary.items() if k not in ("ai", "go", "ram", "ui", "it")}
    aliases = {}
    counter = 0
    output = []
    for text in texts:
        parts, pos = [], 0
        for m, ipa in matches(text, dictionary):
            if ipa not in aliases:
                while True:
                    counter += 1
                    token = "vdbph" + "".join(chr(97 + int(c, 16)) for c in f"{counter:04x}")
                    if token not in used and token not in combined:
                        break
                combined[token] = ipa
                aliases[ipa] = token
            parts.extend((text[pos:m.start()], aliases[ipa]))
            pos = m.end()
        output.append("".join(parts) + text[pos:])
    return output, combined
