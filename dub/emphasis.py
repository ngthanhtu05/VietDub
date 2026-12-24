"""Nhấn một cụm trên WAV giọng Việt, giữ độ dài, thanh điệu và RMS của cả câu."""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

from dub.textnorm import normalize_bilingual
from dub.utils import (
    atomic_output,
    log,
    read_optional_json,
    read_wav,
    valid_wav,
    wav_stamp,
    write_json,
    write_wav,
)

VERSION = 1
OFF = "-"
_RULES = [
    re.compile(r"\b(?:không cần phải|không cần|không được|không bao giờ|không thể|không phải|"
               r"chưa bao giờ|bắt buộc phải|chỉ cần|duy nhất)\b", re.IGNORECASE),
    re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)?\s?(?:%|GB|MB|TB|GHz|MHz|giây|phút|lần|đô la)(?!\w)", re.IGNORECASE),
    re.compile(r"\b(?:điều quan trọng nhất|điểm mấu chốt|điều cốt lõi|quan trọng nhất|"
               r"khác biệt lớn nhất|đặc biệt quan trọng|lợi ích lớn nhất)\b", re.IGNORECASE),
    re.compile(r"\b(?:gọi là|chính là|đó là|ví dụ như) ([A-Z][A-Za-z0-9.+-]*\w(?: [A-Z][A-Za-z0-9.+-]*\w){0,2})(?!\w)"),
]


def valid_phrase(text: str, phrase: str) -> bool:
    if not isinstance(phrase, str) or not 1 <= len(phrase.split()) <= 8 or len(phrase) > 90 or phrase != phrase.strip():
        return False
    if not re.search(r"\w", phrase) or re.search(r"[\n;!?]|[.,](?!\d|\w)", phrase):
        return False
    matches = list(re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.IGNORECASE))
    return len(matches) == 1 and matches[0][0] == phrase and phrase != text.strip(" .?!…")


def choose(row: dict, text: str, automatic: bool) -> str:
    selection = row.get("emphasis", "")
    if selection:
        return selection if selection != OFF and valid_phrase(text, selection) else ""
    if not automatic or len(text.split()) < 6 or row.get("delivery") in ("calm", "sarcastic"):
        return ""
    for rule in _RULES:
        for m in rule.finditer(text):
            phrase = m[1] if m.lastindex else m[0]
            if valid_phrase(text, phrase):
                return phrase
    return ""


def _key(text):
    # So sánh cả DockerCompose / Docker Compose, số và dạng viết bằng chữ.
    return "".join(re.findall(r"\w+", normalize_bilingual(text).casefold()))


def locate(words: list, phrase: str, duration: float) -> tuple[float, float] | None:
    """Chỉ lấy đúng một chuỗi từ trọn vẹn có độ tin cậy đủ, không nội suy từ số ký tự."""
    target = _key(phrase)
    if not target:
        return None
    tokens = [(_key(w[0]), *w[1:]) for w in words]
    hits = []
    for i, (token, start, _, _) in enumerate(tokens):
        if not token or not target.startswith(token):
            continue
        current = ""
        probs = []
        prev = start
        for part, a, b, p in tokens[i:i+20]:
            if not (0 <= a < b <= duration + .05 and -.04 <= a - prev <= .25 and 0 <= p <= 1):
                break
            current += part
            if not target.startswith(current):
                break
            probs.append(p)
            prev = b
            if current == target:
                hits.append((start, min(duration, b), probs))
                break
    if len(hits) != 1:
        return None
    start, end, probs = hits[0]
    if min(probs) < .25 or sum(probs) / len(probs) < .6 or not .12 <= end - start <= min(3., .75 * duration):
        return None
    return start, end


def shape(wav: np.ndarray, sr: int, span: tuple) -> np.ndarray:
    """Đường bao cosine mềm, tối đa 2,2 dB tương đối, không kéo giãn hay dịch cao độ."""
    start, end = (round(s * sr) for s in span)
    if not 0 <= start < end <= len(wav) or end - start < 4:
        return wav
    ramp = min(round(.085 * sr), (end - start) // 3)
    curve = np.ones(end - start, dtype=np.float32)
    fade = .5 - .5 * np.cos(np.linspace(0, np.pi, ramp, dtype=np.float32))
    curve[:ramp], curve[-ramp:] = fade, fade[::-1]
    norm = float(np.linalg.norm(wav))
    if not norm or not math.isfinite(norm):
        return wav
    out = wav.copy()
    out[start:end] *= np.power(10., .11 * curve)
    out *= norm / float(np.linalg.norm(out))
    peak = float(np.max(np.abs(out)))
    if peak > .99:
        # Giảm tương phản khi tín hiệu sát trần, không cắt đỉnh âm.
        original = float(np.max(np.abs(wav)))
        fraction = max(0., (.99 - original) / (peak - original)) if peak > original else 0.
        out = wav + fraction * (out - wav)
        out *= norm / float(np.linalg.norm(out))
        if np.max(np.abs(out)) > 1.:
            return wav
    return out


class Locator:
    """Whisper chỉ được nạp cho các WAV cần đo, sau khi VieNeu nhả GPU."""

    def __init__(self, cfg):
        from dub.tts import Listener
        self.reader = Listener(cfg.get("qc", {}).get("whisper_model", "large-v3-turbo"))

    def words(self, path):
        self.reader.load()
        parts, _ = self.reader.model.transcribe(str(path), language="vi", word_timestamps=True,
                                               beam_size=1, condition_on_previous_text=False, vad_filter=False)
        return [[w.word, float(w.start), float(w.end), float(w.probability)]
                for part in parts for w in (part.words or [])]

    def close(self):
        if self.reader.model is not None:
            self.reader.unload()


def render(work: Path, rows: list, shortened: dict, cfg: dict) -> tuple[dict, dict]:
    """Tạo đầu vào riêng cho khâu căn giờ. Luôn giữ nguyên tts/*.wav và chỉ mục QC."""
    from dub.tts import effective_text

    bases, status = {}, {}
    path = work / "tts_fit/emphasis.json"
    cache = read_optional_json(path, {})
    locator = Locator(cfg)
    try:
        for row in rows:
            sid = row["id"]
            spoken = effective_text(row, shortened)
            phrase = choose(row, spoken, cfg.get("natural_reading", False))
            if not phrase:
                continue
            src = work / "tts" / f"{sid:04d}.wav"
            dst = work / "tts_fit" / f"{sid:04d}.focus.wav"
            status[sid] = {"phrase": phrase, "applied": False}
            if not src.is_file():
                continue
            key = [VERSION, wav_stamp(src), locator.reader.model_name]
            item = cache.get(str(sid), {})
            if item.get("key") != key:
                log.info("Đo mốc từ để nhấn cụm ở câu %s…", sid)
                try:
                    words = locator.words(src)
                except (RuntimeError, OSError, ValueError) as exc:
                    log.warning("Không đo được mốc từ câu %s, giữ giọng cũ. %s", sid, exc)
                    continue
                item = {"key": key, "words": words}
                cache[str(sid)] = item
                write_json(path, cache)
            wav, sr = read_wav(src)
            duration = len(wav) / sr
            span = locate(item["words"], phrase, duration)
            if not span:
                log.info("Câu %s chưa rõ mốc cụm «%s», giữ giọng cũ.", sid, phrase)
                continue
            if item.get("phrase") != phrase or not item.get("stamp") or not valid_wav(dst, duration, item.get("stamp")):
                shaped = shape(wav, sr, span)
                if np.array_equal(shaped, wav):
                    continue
                with atomic_output(dst) as tmp:
                    write_wav(tmp, shaped, sr)
                item.update(phrase=phrase, stamp=wav_stamp(dst))
                write_json(path, cache)
            status[sid]["applied"] = True
            bases[sid] = dst
    finally:
        locator.close()
    return bases, status
