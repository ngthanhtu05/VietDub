"""Khâu 6 — đọc tiếng Việt bằng VieNeu-TTS (v3 Turbo song ngữ 48 kHz, giọng có sẵn hoặc nhân bản từ giọng mẫu).

Mỗi câu một file wav đã cắt khoảng lặng hai đầu. File chỉ được đọc lại khi văn bản, tốc độ hoặc
cấu hình giọng thay đổi, nên sửa tay `translated.json` rồi chạy lại chỉ đọc lại những câu đã sửa.
Có kiểm tra chất lượng: độ dài bất thường so với số âm tiết, khoảng lặng giữa câu, và cho Whisper nghe lại.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import statistics
import time
import unicodedata
from functools import lru_cache
from pathlib import Path

from dub.textnorm import (count_syllables, count_syllables_bilingual, expand_numbers, normalize,
                          normalize_bilingual, sanitize_ipa)
from dub.utils import (fmt_time, free_gpu, is_oom, log, max_internal_silence, read_json, read_wav, trim_silence,
                       write_json, write_wav)

SR = 48000

def _file_hash(path: Path) -> str:
    if not path.exists():
        return "-"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# ---------------------------------------------------------------- engine

_EXPAND_STOPWORDS = {"đây", "là", "trong", "và", "của", "một", "có", "cho", "với", "từ", "ở"}


def expand_phoneme_keys(raw: dict[str, str]) -> dict[str, str]:
    """Chuẩn hóa IPA và tự mở rộng khóa khớp theo sea-g2p.Normalizer để người dùng cứ viết tên gốc
    (vd 'YouTube', 'TensorFlow', 'URL', 'CLI', 'pip') mà VieNeu-TTS luôn khớp 100% ở mọi ngữ cảnh câu."""
    if not raw:
        return {}
    clean_entries: list[tuple[str, str]] = []
    for k, v in raw.items():
        term = str(k).strip()
        ipa = sanitize_ipa(str(v))
        if term and ipa:
            clean_entries.append((term, ipa))
    if not clean_entries:
        return {}

    norm = None
    try:
        from vieneu_utils.phonemize_text import _get_normalizer

        norm = _get_normalizer()
    except Exception:  # noqa: BLE001
        norm = None

    derived: dict[str, str] = {}
    explicit: dict[str, str] = {}

    def _add(target: dict[str, str], key: str, ipa: str) -> None:
        k = " ".join(key.strip().lower().split()).strip(".,!?;:")
        if len(k) < 2 or "<en>" in k or "</en>" in k or k in _EXPAND_STOPWORDS:
            return
        target[k] = ipa

    for term, ipa in clean_entries:
        _add(explicit, term, ipa)
        bi = normalize_bilingual(term)
        if bi and bi.lower() != term.lower():
            _add(derived, bi, ipa)
        if norm is not None:
            probes = [term, bi]
            if term.isascii() and 2 <= len(term) <= 6 and term.isalnum():
                if term.upper() not in probes:
                    probes.append(term.upper())
                if term.lower() not in probes:
                    probes.append(term.lower())
            for variant in probes:
                if not variant:
                    continue
                try:
                    for pn in (False, True):
                        iso = norm.normalize(variant, punc_norm=pn)
                        _add(derived, iso, ipa)
                    framed = norm.normalize(f"đây là {variant} trong", punc_norm=False)
                    m = re.search(r"đây là\s+(.+?)\s+trong\b", framed, flags=re.IGNORECASE)
                    if m:
                        _add(derived, m.group(1), ipa)
                    ended = norm.normalize(f"mở tệp {variant}.", punc_norm=True)
                    m_end = re.search(r"mở tệp\s+(.+?)[.!?]*$", ended, flags=re.IGNORECASE)
                    if m_end:
                        _add(derived, m_end.group(1), ipa)
                except Exception:  # noqa: BLE001
                    continue

    # Khóa người dùng ghi tường minh luôn thắng khóa tự suy ra
    return {**derived, **explicit}


@lru_cache(maxsize=1)
def _technical_ipa() -> dict[str, str]:
    # Các tên dễ bị chuẩn hóa thành chuỗi tên chữ cái tiếng Việt.
    return expand_phoneme_keys({
        "AWS": "ˈeɪ dˈʌbəljuː ˈɛs", "VS Code": "vˈiː ˈɛs kˈoʊd",
        "dot NET": "dˈɑːt nˈɛt", "K8s": "kˈeɪ ˈeɪt ˈɛs",
        "G O": "ɡˈoʊ", "Vue JS": "vjˈuː dʒˈeɪ ˈɛs",
    })


def voice_ipa(expanded: dict[str, str]) -> dict[str, str]:
    """Tách AI/Go khỏi các tiếng Việt đồng tự vì VieNeu so khớp IPA sau khi hạ chữ thường."""
    mapping = {**_technical_ipa(), **expanded}
    if "ai" in mapping:
        mapping["a i"] = mapping.pop("ai")
    if "go" in mapping:
        mapping.update(expand_phoneme_keys({"G O": mapping.pop("go")}))
    return mapping


def voice_text(text: str, dictionary: dict[str, str]) -> str:
    """Chỉ thay đầu vào G2P. Giữ nguyên phụ đề, lời tham chiếu của Whisper và cách viết để sửa."""
    if not dictionary:
        return text
    if "a i" in dictionary:
        text = re.sub(r"\bAI\b", "A I", text)
    if text == "Go" or re.search(r"\b(?:ngôn ngữ|lập trình|viết bằng|dùng|mã nguồn|compiler|backend|python|rust|java|golang)\b", text, re.I):
        text = re.sub(r"\bGo\b", "G O", text)
    return re.sub(r"\b[Gg]o(?= (?:build|run|test|mod|get|fmt|install)\b)", "G O", text)


def relevant_ipa(text: str, dictionary: dict[str, str]) -> dict[str, str]:
    """So khớp từ/cụm dài trước trên văn bản đã chuẩn hóa như VieNeu."""
    if not dictionary:
        return {}
    variants = {text}
    try:
        from vieneu_utils.phonemize_text import _get_normalizer

        norm = _get_normalizer()
        variants.update(norm.normalize(text, punc_norm=pn) for pn in (False, True))
    except Exception:
        # Không xác định được dạng thật mà engine đọc, ưu tiên đọc lại an toàn.
        return dictionary
    alts = "|".join(re.escape(k) for k in sorted(dictionary, key=len, reverse=True))
    pattern = re.compile(r"(?<!\w)(?<!\w['’])(?:" + alts + r")(?!['’]?\w)")
    return {m[0]: dictionary[m[0]] for sentence in variants
            for m in pattern.finditer(" ".join(unicodedata.normalize("NFC", sentence).lower().split()))}


def affected_ipa_ids(work: Path, root: Path, cfg: dict, overrides: dict) -> list[int]:
    from dub.translate import load_ipa_phonemes

    v = cfg.get("vieneu", {})
    if (not v.get("use_ipa_dict", True) or v.get("use_pronunciation_dict") or
            v.get("mode", "v3turbo") != "v3turbo" or not (work / "translated.json").exists()):
        return []
    old = voice_ipa(expand_phoneme_keys(load_ipa_phonemes(root, work)))
    new = voice_ipa(expand_phoneme_keys(load_ipa_phonemes(root, work, overrides=overrides)))
    if old == new:
        return []
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    changed = []
    for row in read_json(work / "translated.json"):
        text = normalize_bilingual(effective_text(row, shortened))
        if relevant_ipa(voice_text(text, old), old) != relevant_ipa(voice_text(text, new), new):
            changed.append(row["id"])
    return changed


class VieNeuEngine:
    """VieNeu-TTS v3 Turbo / Nano (Apache 2.0, 48 kHz, đọc song ngữ Việt–Anh tự nhiên)."""

    name = "vieneu"
    lowercase = False

    def __init__(self, cfg: dict, root: Path, work: Path | None = None):
        from dub.translate import load_ipa_phonemes

        self.cfg = cfg
        v = cfg.get("vieneu", {})
        self.mode = str(v.get("mode", "v3turbo"))
        self.voice = v.get("voice") or "Hải Đăng"
        self.use_ref_audio = bool(v.get("use_ref_audio", False))
        self.ref_audio = root / cfg.get("ref_audio", "voices/ref_vi.wav")
        if self.use_ref_audio and not self.ref_audio.exists():
            raise FileNotFoundError(
                f"Đã bật tts.vieneu.use_ref_audio nhưng không thấy giọng mẫu {self.ref_audio}. "
                f"Hãy chạy 'python -m dub prepare-voice <file>' hoặc đặt use_ref_audio: false để dùng giọng có sẵn."
            )
        self.device = str(v.get("device", "auto"))
        self.backend = str(v.get("backend", "auto"))
        self.precision = str(v.get("precision", "fp32"))
        self.batch_size = max(1, int(v.get("batch_size", 8)))
        self.temperature = float(v.get("temperature", 0.68))
        self.repetition_penalty = float(v.get("repetition_penalty", 1.2))
        self.babble_retries = int(v.get("babble_retries", 2))
        self.bilingual = (self.mode == "v3turbo") and not bool(v.get("use_pronunciation_dict", False))
        self.use_ipa_dict = bool(v.get("use_ipa_dict", True)) and self.bilingual
        raw_ipa = load_ipa_phonemes(root, work) if self.use_ipa_dict else {}
        self.raw_phonemes = raw_ipa
        self.legacy_dict = expand_phoneme_keys(raw_ipa)
        self.phoneme_dict = voice_ipa(self.legacy_dict) if self.use_ipa_dict else {}
        self.tts = None

    def load(self) -> None:
        if self.tts is not None:
            return
        try:
            from vieneu import Vieneu
        except ImportError as exc:
            raise RuntimeError(
                "Chưa cài VieNeu-TTS. Cài bằng:\n"
                "  pip install -c constraints.txt sea-g2p kaldi-native-fbank onnxruntime soxr\n"
                "  pip install vieneu --no-deps"
            ) from exc

        t0 = time.perf_counter()
        target_label = self.ref_audio.name if self.use_ref_audio else self.voice
        log.info("Nạp VieNeu-TTS %s (device=%s, backend=%s, giọng=%s)...",
                 self.mode, self.device, self.backend, target_label)
        kwargs = {
            "mode": self.mode,
            "device": self.device,
            "backend": self.backend,
            "precision": self.precision,
            "max_batch_size": self.batch_size,
            "babble_retries": self.babble_retries,
        }
        if self.mode == "v3nano":
            kwargs = {"mode": self.mode, "precision": self.precision}
        self.tts = Vieneu(**kwargs)
        backend_used = getattr(self.tts, "backend", self.backend)
        log.info("Đã nạp xong VieNeu-TTS %s (backend=%s, %d Hz) sau %.1fs.",
                 self.mode, backend_used, getattr(self.tts, "sample_rate", SR), time.perf_counter() - t0)

    def unload(self) -> None:
        if self.tts is not None:
            try:
                self.tts.close()
            except Exception:  # noqa: BLE001
                pass
        self.tts = None
        free_gpu()

    def _to_sr(self, wav):
        import numpy as np

        arr = np.asarray(wav, dtype=np.float32).reshape(-1)
        src_sr = int(getattr(self.tts, "sample_rate", SR))
        if arr.size == 0 or src_sr == SR:
            return arr
        import soxr

        return np.ascontiguousarray(soxr.resample(arr, src_sr, SR), dtype=np.float32)

    def _infer_kwargs(self, temperature: float | None = None) -> dict:
        kw = {
            "temperature": self.temperature if temperature is None else float(temperature),
            "repetition_penalty": self.repetition_penalty,
            "apply_watermark": False,
        }
        if self.phoneme_dict:
            kw["phoneme_dict"] = self.phoneme_dict
        if self.use_ref_audio:
            kw["ref_audio"] = str(self.ref_audio)
        else:
            kw["voice"] = self.voice
        return kw

    def _seed_torch(self, seed: int | None) -> None:
        if seed is None:
            return
        try:
            import torch

            torch.manual_seed(int(seed))
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(int(seed))
        except Exception:  # noqa: BLE001
            pass

    def _infer_batch(self, texts: list[str], seed: int | None, temperature: float | None = None) -> list:
        assert self.tts is not None
        self._seed_torch(seed)
        kw = self._infer_kwargs(temperature=temperature)
        texts = [voice_text(text, self.phoneme_dict) for text in texts]
        if hasattr(self.tts, "infer_batch") and len(texts) > 1:
            wavs = self.tts.infer_batch(texts, batch_size=len(texts), **kw)
            return [self._to_sr(w) for w in wavs]
        return [self._to_sr(self.tts.infer(t, **kw)) for t in texts]

    def _safe_infer_batch(self, texts: list[str], seed: int | None, temperature: float | None = None) -> list:
        try:
            return self._infer_batch(texts, seed, temperature=temperature)
        except RuntimeError as exc:
            if not is_oom(exc) or len(texts) <= 1:
                raise
            log.warning("VieNeu-TTS hết VRAM ở batch %d; tự chia đôi batch.", len(texts))
            free_gpu()
            half = len(texts) // 2
            return (self._safe_infer_batch(texts[:half], seed, temperature=temperature)
                    + self._safe_infer_batch(texts[half:], seed, temperature=temperature))

    def synth(self, text: str, speed: float = 1.0, seed: int | None = None, temperature: float | None = None):
        self.load()
        return self._safe_infer_batch([text], seed, temperature=temperature)[0]

    def synth_many(self, jobs: list[dict], on_done, seed: int | None = None) -> None:
        if not jobs:
            return
        self.load()
        bs = self.batch_size
        # CPU/ONNX không ghép batch phần cứng nên chạy từng câu để cập nhật tiến trình ngay
        if getattr(self.tts, "backend", "") == "onnx":
            bs = 1
        # Gom nhóm theo temperature (đã làm tròn 0.02) để vừa giữ batch GPU nhanh vừa áp độ biểu cảm từng câu
        groups: dict[float, list[dict]] = {}
        for j in jobs:
            t_val = round(float(j["temperature"]), 2) if j.get("temperature") is not None else round(self.temperature, 2)
            groups.setdefault(t_val, []).append(j)
        for t_val, grp in groups.items():
            for start in range(0, len(grp), bs):
                batch = grp[start : start + bs]
                batch_seed = (seed + int(batch[0].get("id", start))) if seed is not None else None
                waves = self._safe_infer_batch([j["text"] for j in batch], batch_seed, temperature=t_val)
                for job, wav in zip(batch, waves):
                    on_done(job, wav)

    def signature(self, text: str | None = None, dictionary: dict | None = None) -> str:
        voice_tag = f"ref:{_file_hash(self.ref_audio)}" if self.use_ref_audio else f"voice:{self.voice}"
        ipa = self.legacy_dict if dictionary is None else dictionary
        if text is not None:
            ipa = relevant_ipa(voice_text(text, self.phoneme_dict), self.phoneme_dict)
        ipa_hash = hashlib.sha256(
            "|".join(f"{k}={v}" for k, v in sorted(ipa.items())).encode("utf-8")
        ).hexdigest()[:10] if ipa else "-"
        return "|".join(map(str, ["vieneu", self.mode, voice_tag, self.temperature, self.repetition_penalty,
                                  self.bilingual, ipa_hash, f"sr={SR}"]))


def list_vieneu_voices_meta(mode: str = "v3turbo") -> list[dict]:
    """Đọc danh sách giọng preset có sẵn kèm giới tính/vùng miền (không cần tải model)."""
    import json

    try:
        import vieneu
    except ImportError:
        return []
    fname = "voices_v3_nano.json" if mode == "v3nano" else "voices_v3_turbo.json"
    path = Path(vieneu.__file__).parent / "assets" / fname
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    presets = data.get("presets", {})
    items = sorted(presets.items(), key=lambda kv: (kv[1].get("featured") is None, kv[1].get("featured") or 0))
    return [
        {
            "name": name,
            "desc": str(meta.get("description") or ""),
            "gender": str(meta.get("gender") or "").lower() or None,
            "region": str(meta.get("region") or ""),
            "aliases": list(meta.get("aliases") or []),
        }
        for name, meta in items
    ]


def list_vieneu_voices(mode: str = "v3turbo") -> list[tuple[str, str]]:
    """Đọc danh sách giọng preset có sẵn trong gói vieneu (không cần tải model)."""
    return [(v["name"], v["desc"]) for v in list_vieneu_voices_meta(mode)]


def voice_gender(voice_name: str | None, mode: str = "v3turbo") -> str | None:
    """Tra cứu giới tính ('male' | 'female' | None) của một giọng preset VieNeu."""
    target = (voice_name or "").strip().lower()
    if not target:
        return None
    for v in list_vieneu_voices_meta(mode):
        names = [v["name"].lower(), *(str(a).lower() for a in v.get("aliases") or [])]
        if target in names:
            return v.get("gender")
    return None


def make_engine(cfg: dict, root: Path, work: Path):
    engine = cfg.get("engine", "vieneu")
    if engine == "vieneu":
        return VieNeuEngine(cfg, root, work)
    raise ValueError(f"tts.engine không hợp lệ: {engine} (chỉ hỗ trợ vieneu)")


# ---------------------------------------------------------------- kiểm tra chất lượng

def _plain(text: str) -> str:
    text = expand_numbers(text)
    text = unicodedata.normalize("NFC", text.lower())
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def cer(ref: str, hyp: str) -> float:
    """Tỉ lệ sai ký tự (Levenshtein / độ dài văn bản gốc)."""
    a, b = _plain(ref), _plain(hyp)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1] / len(a)


class Listener:
    """Cho Whisper nghe lại câu vừa đọc."""

    def __init__(self, model_name: str, beam_size: int = 1):
        self.model_name = model_name
        self.beam_size = max(1, int(beam_size))
        self.model = None
        self._device = "cuda"

    def load(self) -> None:
        if self.model is None:
            from dub.asr import load_whisper

            try:
                self.model = load_whisper(self.model_name, self._device,
                                          "int8_float16" if self._device == "cuda" else "int8")
            except RuntimeError as exc:
                if self._device == "cpu":
                    raise
                log.warning("Whisper QC lỗi nạp trên GPU (%s); chuyển sang CPU.", str(exc).splitlines()[0])
                self._device = "cpu"
                free_gpu()
                self.model = load_whisper(self.model_name, "cpu", "int8")

    def unload(self) -> None:
        self.model = None
        free_gpu()

    def transcribe(self, path: Path) -> str:
        self.load()
        kw = {
            "language": "vi",
            "beam_size": self.beam_size,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "without_timestamps": True,
        }
        try:
            segments, _ = self.model.transcribe(str(path), **kw)
            return " ".join(s.text.strip() for s in segments)
        except RuntimeError as exc:
            if self._device == "cpu":
                raise
            log.warning("Whisper QC lỗi trên GPU (%s); thử lại trên CPU.", str(exc).splitlines()[0])
            self.unload()
            self._device = "cpu"
            self.load()
            segments, _ = self.model.transcribe(str(path), **kw)
            return " ".join(s.text.strip() for s in segments)


# ---------------------------------------------------------------- bộ đọc có bộ nhớ đệm

def qc_complete(entry: dict, qc: dict) -> bool:
    """Index cũ không có qc_key. Chỉ dùng lại khi câu cần nghe đã có kết quả Whisper."""
    needs_cer = qc.get("whisper", True) and entry.get("syllables", 0) >= int(qc.get("min_whisper_syllables", 3))
    return entry.get("qc_key", True) is not None and (not needs_cer or entry.get("cer") is not None)


class Synth:
    """Đọc các câu vào một thư mục, có index để không đọc lại câu không đổi."""

    def __init__(self, cfg: dict, root: Path, work: Path, glossary: list[dict]):
        self.cfg = cfg
        self.root = root
        self.work = work
        self.glossary = glossary
        self.engine = make_engine(cfg, root, work)
        self.seed = cfg.get(self.engine.name, {}).get("seed")
        qc = cfg.get("qc", {})
        self.qc_key = hashlib.sha256(json.dumps(qc, sort_keys=True).encode()).hexdigest()[:16]
        self.qc_duration = bool(qc.get("duration_check", True))
        self.qc_whisper = bool(qc.get("whisper", True))
        self.max_cer = float(qc.get("max_cer", 0.35))
        self.max_silence = float(qc.get("max_internal_silence", 1.2))
        self.retries = int(qc.get("retries", 2))
        self.min_whisper_syllables = int(qc.get("min_whisper_syllables", 3))
        whisper_beam = int(qc.get("whisper_beam_size", 1))
        self.listener = Listener(qc.get("whisper_model", "large-v3-turbo"), beam_size=whisper_beam) if self.qc_whisper else None

    def normalize(self, vi: str) -> str:
        if getattr(self.engine, "bilingual", False):
            # VieNeu v3 Turbo tự đọc tiếng Anh song ngữ: giữ nguyên tiếng Anh, sửa các cụm dễ bị sea-g2p Việt hóa sai
            return normalize_bilingual(vi)
        return normalize(vi, self.glossary, acronyms=bool(self.cfg.get("spell_acronyms", True)),
                         lowercase=self.engine.lowercase)

    def _syllables(self, text: str) -> int:
        if getattr(self.engine, "bilingual", False):
            return count_syllables_bilingual(text, self.engine.phoneme_dict)
        return count_syllables(text)

    def _key(self, text: str, speed: float, temperature: float | None = None,
             legacy_signature: str | None = None) -> str:
        base_t = getattr(self.engine, "temperature", None)
        t_part = (f"|t={float(temperature):.2f}"
                  if (temperature is not None and (base_t is None or abs(float(temperature) - float(base_t)) >= 1e-3))
                  else "")
        sig = legacy_signature or self.engine.signature(text)
        raw = f"{sig}|{text}|{speed:.3f}{t_part}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _gen(self, text: str, speed: float, seed: int | None, out: Path,
             temperature: float | None = None) -> tuple[float, float]:
        wav = trim_silence(self.engine.synth(text, speed=speed, seed=seed, temperature=temperature), SR)
        write_wav(out, wav, SR)
        return wav.size / SR, max_internal_silence(wav, SR)

    def ensure(self, jobs: list[dict], subdir: str = "tts") -> dict:
        """jobs: [{"id", "text" (đã chuẩn hóa), "speed", optional "temperature"}]. Trả về index của thư mục."""
        from tqdm import tqdm

        folder = self.work / subdir
        folder.mkdir(parents=True, exist_ok=True)
        index_path = folder / "index.json"
        index = read_json(index_path) if index_path.exists() else {}
        todo = []
        recheck = []
        migrated = False
        legacy_file = folder / "legacy_ipa.json"
        legacy_ipa = expand_phoneme_keys(read_json(legacy_file)) if legacy_file.exists() else None
        legacy_sig = self.engine.signature(dictionary=legacy_ipa)
        for job in jobs:
            key = self._key(job["text"], job.get("speed", 1.0), job.get("temperature"))
            entry = index.get(str(job["id"]))
            path = folder / f"{job['id']:04d}.wav"
            if entry and (path.is_file() or not job["text"]):
                if "qc_key" not in entry:
                    old_key = self._key(job["text"], job.get("speed", 1.0), job.get("temperature"), legacy_sig)
                    old_dict = self.engine.legacy_dict if legacy_ipa is None else legacy_ipa
                    spoken = voice_text(job["text"], self.engine.phoneme_dict)
                    if (entry.get("key") == old_key and spoken == job["text"] and
                            relevant_ipa(spoken, old_dict) == relevant_ipa(spoken, self.engine.phoneme_dict)):
                        entry["key"] = key
                        migrated = True
                        if qc_complete(entry, self.cfg.get("qc", {})):
                            entry["qc_key"] = self.qc_key
                if entry.get("key") == key:
                    if job["text"] and (entry.get("qc_key") != self.qc_key or
                                        not qc_complete(entry, self.cfg.get("qc", {}))):
                        recheck.append({**job, "key": key, "path": path})
                    continue
            todo.append({**job, "key": key, "path": path})
        if not todo and not recheck:
            if migrated:
                write_json(index_path, index)
            return index
        active = [j for j in todo if j["text"]]
        empty = [j for j in todo if not j["text"]]
        for job in empty:
            job["path"].unlink(missing_ok=True)
            index[str(job["id"])] = {
                "key": job["key"], "text": "", "speed": job.get("speed", 1.0),
                "syllables": 0, "seed": self.seed, "duration": 0.0, "qc_key": self.qc_key,
            }
        if empty:
            write_json(index_path, index)
        if not active and not recheck:
            return index

        concurrency = getattr(self.engine, "concurrency", 1)
        batch_size = getattr(self.engine, "batch_size", 1)
        parallel = max(concurrency, batch_size)
        use_batch = hasattr(self.engine, "synth_many") and parallel > 1 and len(active) > 1
        if use_batch:
            unit_lbl = "luồng" if concurrency > 1 else "câu/lô"
            log.info("Đọc %d câu (%s, %d %s)...", len(active), self.engine.name, min(parallel, len(active)), unit_lbl)
        elif active:
            log.info("Đọc %d câu (%s)...", len(active), self.engine.name)
        flush_every = max(1, min(8, parallel))
        done_since_flush = 0
        try:
            if use_batch:
                with tqdm(total=len(active), desc="Đọc", unit="câu", leave=False) as bar:
                    def on_done(job: dict, wav) -> None:
                        nonlocal done_since_flush
                        trimmed = trim_silence(wav, SR)
                        write_wav(job["path"], trimmed, SR)
                        gap = round(max_internal_silence(trimmed, SR), 3)
                        entry = {
                            "key": job["key"], "text": job["text"], "speed": job.get("speed", 1.0), "qc_key": None,
                            "syllables": self._syllables(job["text"]), "seed": self.seed,
                            "duration": round(trimmed.size / SR, 3),
                        }
                        if gap >= 0.4:
                            entry["max_gap"] = gap
                        index[str(job["id"])] = entry
                        done_since_flush += 1
                        if done_since_flush >= flush_every:
                            write_json(index_path, index)
                            done_since_flush = 0
                        bar.update(1)

                    self.engine.synth_many(active, on_done)
                    if done_since_flush:
                        write_json(index_path, index)
            else:
                for job in tqdm(active, desc="Đọc", unit="câu", leave=False):
                    dur, gap = self._gen(job["text"], job.get("speed", 1.0), self.seed, job["path"],
                                         temperature=job.get("temperature"))
                    entry = {"key": job["key"], "text": job["text"], "speed": job.get("speed", 1.0), "qc_key": None,
                             "syllables": self._syllables(job["text"]), "seed": self.seed,
                             "duration": round(dur, 3)}
                    if gap >= 0.4:
                        entry["max_gap"] = round(gap, 3)
                    index[str(job["id"])] = entry
                    done_since_flush += 1
                    if done_since_flush >= flush_every:
                        write_json(index_path, index)
                        done_since_flush = 0
                if done_since_flush:
                    write_json(index_path, index)
            for job in recheck:
                entry = index[str(job["id"])]
                for field in ("heard", "cer", "qc_warning"):
                    entry.pop(field, None)
                entry["qc_key"] = None
            self._quality_control(active + recheck, index, folder)
            for job in active + recheck:
                index[str(job["id"])]["qc_key"] = self.qc_key
            if legacy_file.exists() and all("qc_key" in e for e in index.values()):
                legacy_file.unlink(missing_ok=True)
        finally:
            self.engine.unload()
            if self.listener:
                self.listener.unload()
            write_json(index_path, index)
        return index

    # -- kiểm tra chất lượng và đọc lại câu lỗi
    def _rate(self, index: dict) -> float | None:
        rates = [
            e["syllables"] / (e["duration"] * e.get("speed", 1.0))
            for e in index.values()
            if e.get("duration") and e.get("syllables", 0) >= 5 and 0.5 <= e.get("speed", 1.0) <= 1.5
        ]
        return statistics.median(rates) if len(rates) >= 5 else None

    def _duration_badness(self, entry: dict, rate: float | None) -> float:
        dur = float(entry.get("duration") or 0.0)
        if entry.get("text") and dur <= 0.05:
            return 10.0  # audio rỗng / gần rỗng cho câu có chữ -> phạt nặng
        if not rate or entry.get("syllables", 0) < 4 or dur <= 0:
            return 0.0
        expected = entry["syllables"] / (rate * entry.get("speed", 1.0))
        return abs(math.log(dur / expected))

    def _score(self, entry: dict, rate: float | None) -> float:
        gap_pen = 0.4 * max(0.0, entry.get("max_gap", 0.0) - self.max_silence) if self.max_silence > 0 else 0.0
        return entry.get("cer", 0.0) + 0.5 * self._duration_badness(entry, rate) + gap_pen

    def _is_bad(self, entry: dict, rate: float | None) -> bool:
        if entry.get("text") and float(entry.get("duration") or 0.0) <= 0.05:
            return True
        if self.qc_whisper and entry.get("cer", 0.0) > self.max_cer:
            return True
        if self.qc_duration and self.max_silence > 0 and entry.get("max_gap", 0.0) > self.max_silence:
            return True
        return self.qc_duration and self._duration_badness(entry, rate) > math.log(1.8)

    def _listen(self, jobs: list[dict], index: dict, paths: dict) -> None:
        if not self.listener:
            return
        from tqdm import tqdm

        valid = [
            j for j in jobs
            if index[str(j["id"])]["text"]
            and paths[j["id"]].exists()
            and index[str(j["id"])].get("syllables", 0) >= self.min_whisper_syllables
        ]
        if not valid:
            return
        self.engine.unload()
        log.info("Cho Whisper nghe kiểm tra chất lượng %d câu...", len(valid))
        self.listener.load()
        t0 = time.perf_counter()
        cers = []
        try:
            for job in tqdm(valid, desc="Kiểm tra Whisper", unit="câu", leave=False):
                entry = index[str(job["id"])]
                heard = self.listener.transcribe(paths[job["id"]])
                entry["heard"] = heard
                c = round(cer(entry["text"], heard), 3)
                entry["cer"] = c
                cers.append(c)
        finally:
            self.listener.unload()
        if cers:
            over = sum(1 for c in cers if c > self.max_cer)
            log.info("Whisper kiểm tra xong %d câu sau %s (CER trung bình %.3f, %d câu vượt %.2f).",
                     len(cers), fmt_time(time.perf_counter() - t0), sum(cers) / len(cers), over, self.max_cer)

    def _quality_control(self, todo: list[dict], index: dict, folder: Path) -> None:
        if not (self.qc_duration or self.qc_whisper):
            return
        jobs = [j for j in todo if j["text"]]
        self._listen(jobs, index, {j["id"]: j["path"] for j in jobs})
        rate = self._rate(index)
        bad = [j for j in jobs if self._is_bad(index[str(j["id"])], rate)]
        for attempt in range(1, self.retries + 1):
            if not bad:
                break
            log.info("Đọc lại %d câu nghi lỗi (lần %d)...", len(bad), attempt)
            cand_paths, cand_entries = {}, {}
            seed = (self.seed or 0) + attempt * 1000
            if getattr(self.engine, "batch_size", 1) > 1 and len(bad) > 1 and hasattr(self.engine, "synth_many"):
                def on_retry(job: dict, wav) -> None:
                    tmp = folder / f"{job['id']:04d}.retry.wav"
                    trimmed = trim_silence(wav, SR)
                    write_wav(tmp, trimmed, SR)
                    entry = dict(index[str(job["id"])])
                    entry["duration"] = round(trimmed.size / SR, 3)
                    gap = round(max_internal_silence(trimmed, SR), 3)
                    if gap >= 0.4:
                        entry["max_gap"] = gap
                    else:
                        entry.pop("max_gap", None)
                    entry["seed"] = seed
                    cand_paths[job["id"]], cand_entries[str(job["id"])] = tmp, entry

                self.engine.synth_many(bad, on_retry, seed=seed)
            else:
                for job in bad:
                    tmp = folder / f"{job['id']:04d}.retry.wav"
                    entry = dict(index[str(job["id"])])
                    dur, gap = self._gen(job["text"], job.get("speed", 1.0), seed, tmp,
                                         temperature=job.get("temperature"))
                    entry["duration"] = round(dur, 3)
                    if gap >= 0.4:
                        entry["max_gap"] = round(gap, 3)
                    else:
                        entry.pop("max_gap", None)
                    entry["seed"] = seed
                    cand_paths[job["id"]], cand_entries[str(job["id"])] = tmp, entry
            self._listen(bad, cand_entries, cand_paths)
            still = []
            for job in bad:
                old, new = index[str(job["id"])], cand_entries[str(job["id"])]
                if self._score(new, rate) < self._score(old, rate):
                    shutil.move(str(cand_paths[job["id"]]), job["path"])
                    index[str(job["id"])] = new
                else:
                    cand_paths[job["id"]].unlink(missing_ok=True)
                if self._is_bad(index[str(job["id"])], rate):
                    still.append(job)
            bad = still
        for job in bad:
            e = index[str(job["id"])]
            e["qc_warning"] = True
            log.warning("Câu %d vẫn nghi lỗi sau khi đọc lại (CER %.2f): %s", job["id"], e.get("cer", 0), e["text"])


# ---------------------------------------------------------------- khâu TTS

def effective_text(row: dict, shortened: dict) -> str:
    """Câu sẽ đọc: bản rút gọn nếu còn khớp bản dịch hiện tại, không thì bản dịch."""
    short = shortened.get(str(row["id"]))
    if short and short.get("src") == text_hash(row["vi"]):
        return short["vi"]
    return row["vi"]


def text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:12]


def run(work: Path, cfg: dict, root: Path, cfg_align: dict | None = None,
        cfg_translate: dict | None = None, topic: str | None = None,
        cfg_prosody: dict | None = None) -> None:
    from dub.translate import load_tts_readings

    rows = read_json(work / "translated.json")
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    synth = Synth(cfg, root, work, load_tts_readings(root, topic, work=work))
    if cfg_align and cfg_translate:
        from dub.align import pre_shorten

        shortened = pre_shorten(work, rows, synth, cfg_align, cfg_translate, root, shortened)
    prosody_segs: dict = {}
    if cfg_prosody and cfg_prosody.get("enabled", True) and cfg_prosody.get("adaptive_temperature", True):
        from dub.prosody import analyze_video_prosody, infer_speaker_gender

        pdata = analyze_video_prosody(work, rows, cfg_prosody,
                                      base_temperature=float(getattr(synth.engine, "temperature", 0.68)))
        prosody_segs = pdata.get("segments") or {}
        if not getattr(synth.engine, "use_ref_audio", False):
            med_f0 = (pdata.get("baseline") or {}).get("median_f0_hz")
            spk_gender = infer_speaker_gender(med_f0)
            v_name = getattr(synth.engine, "voice", None)
            v_mode = getattr(synth.engine, "mode", "v3turbo")
            v_gender = voice_gender(v_name, v_mode)
            if spk_gender and v_gender and spk_gender != v_gender:
                spk_lbl = "nữ" if spk_gender == "female" else "nam"
                v_lbl = "nữ" if v_gender == "female" else "nam"
                rec = "Trúc Ly / Ngọc Huyền" if spk_gender == "female" else "Hải Đăng / Thiện Minh"
                log.warning(
                    "Cảnh báo lệch giới tính giọng: diễn giả gốc giọng %s (F0=%.0f Hz), "
                    "nhưng đang chọn giọng %s '%s'. Gợi ý đổi sang %s (--voice hoặc trên Web UI).",
                    spk_lbl, float(med_f0 or 0.0), v_lbl, v_name, rec,
                )
    jobs = []
    for r in rows:
        norm_text = synth.normalize(effective_text(r, shortened))
        # VieNeu luôn đọc ở nhịp tự nhiên 1.0x; khâu căn thời gian lo phần nhanh/chậm còn lại
        job: dict = {"id": r["id"], "text": norm_text, "speed": 1.0}
        p_seg = prosody_segs.get(str(r["id"]))
        if p_seg and p_seg.get("tts_temperature") is not None:
            job["temperature"] = p_seg["tts_temperature"]
        jobs.append(job)
    index = synth.ensure(jobs)
    # Dọn các khóa cũ trong tts/index.json nếu số câu thay đổi sau khi chia lại câu
    valid_ids = {str(r["id"]) for r in rows}
    stale = [k for k in index if k not in valid_ids]
    if stale:
        for k in stale:
            index.pop(k, None)
        write_json(work / "tts" / "index.json", index)
    total = sum(e.get("duration", 0) for e in index.values())
    sample = {k: e for k, e in index.items() if not e.get("qc_warning") and e.get("syllables", 0) >= 5
              and e.get("duration", 0) > 0}
    rate = synth._rate(sample)
    rate_path = work / "tts" / "rate.json"
    if rate and not synth.engine.use_ref_audio and len(sample) >= 10:
        write_json(rate_path, {"voice": synth.engine.voice, "mode": synth.engine.mode,
                               "rate": round(rate, 3), "samples": len(sample)})
    else:
        rate_path.unlink(missing_ok=True)
    warn = sum(1 for e in index.values() if e.get("qc_warning"))
    log.info("TTS xong: %d câu, %.0f giây tiếng Việt%s.", len(jobs), total,
             f", {warn} câu cần nghe lại" if warn else "")


# ---------------------------------------------------------------- tiện ích: đo tốc độ, chuẩn bị giọng mẫu

SAMPLE_SENTENCES = [
    "Xin chào các bạn, hôm nay mình sẽ giới thiệu một công cụ rất thú vị.",
    "Trước tiên, chúng ta cần cài đặt phần mềm và chuẩn bị dữ liệu.",
    "Điều quan trọng nhất là hiểu rõ vấn đề trước khi bắt tay vào làm.",
    "Nếu bạn gặp lỗi ở bước này, hãy kiểm tra lại đường dẫn của tệp.",
    "Kết quả cho thấy tốc độ xử lý nhanh hơn gần gấp đôi so với trước.",
    "Mình đã thử nhiều cách khác nhau và đây là cách hiệu quả nhất.",
    "Hãy tưởng tượng bạn đang đứng giữa một thành phố hoàn toàn xa lạ.",
    "Câu hỏi đặt ra là làm sao để tiết kiệm thời gian mà vẫn giữ chất lượng.",
    "Phần tiếp theo sẽ đi sâu vào cách hoạt động bên trong của hệ thống.",
    "Đừng quên lưu lại công việc thường xuyên để tránh mất dữ liệu.",
    "Nhiều người nghĩ rằng việc này rất khó, nhưng thực ra khá đơn giản.",
    "Chúng ta sẽ cùng xem xét từng ví dụ cụ thể để dễ hình dung hơn.",
    "Đây là một sai lầm phổ biến mà người mới bắt đầu hay mắc phải.",
    "Sau khi hoàn tất, bạn chỉ cần nhấn nút lưu và chờ trong giây lát.",
    "Thật ra, câu trả lời nằm ngay trong những điều chúng ta đã biết.",
    "Mình rất muốn nghe ý kiến của các bạn ở phần bình luận bên dưới.",
    "Công nghệ thay đổi rất nhanh, vì vậy hãy luôn cập nhật kiến thức.",
    "Bây giờ, hãy cùng chuyển sang phần quan trọng nhất của video này.",
    "Nếu thấy hữu ích, đừng ngại chia sẻ video cho bạn bè của mình nhé.",
    "Cảm ơn các bạn đã theo dõi, hẹn gặp lại trong video tiếp theo.",
]


def measure_rate(cfg: dict, root: Path) -> float:
    """Cho TTS đọc 20 câu mẫu rồi chia tổng số âm tiết cho tổng thời gian."""
    work = root / "work" / "_rate"
    synth = Synth({**cfg, "qc": {"duration_check": False, "whisper": False}}, root, work, [])
    jobs = [{"id": i + 1, "text": synth.normalize(s), "speed": 1.0} for i, s in enumerate(SAMPLE_SENTENCES)]
    index = synth.ensure(jobs)
    syl = sum(e["syllables"] for e in index.values())
    dur = sum(e["duration"] for e in index.values())
    rate = syl / dur
    write_json(work / "rate.json", {"syllables": syl, "seconds": dur, "syllables_per_second": rate,
                                    "engine": synth.engine.signature()})
    return rate


_VN_SYL_RE = re.compile(
    r"^(?:ngh|ng|nh|ch|tr|th|ph|kh|gh|gi|qu|[bcdghklmnpqrstvx])?"
    r"[aeiouy]{1,3}"
    r"(?:ng|nh|ch|[cmnpt])?$",
    re.IGNORECASE,
)
_VN_TONE_IPA_RE = re.compile(r"[23456]|[ɗɓɣ]")


def _is_english_term(tok: str, known_lower: set[str]) -> bool:
    """Nhận diện từ tiếng Anh / tên riêng ASCII trong câu tiếng Việt (tránh nhầm từ Việt không dấu)."""
    if not tok or not tok.isascii():
        return False
    low = tok.lower()
    if low in known_lower:
        return True
    if not re.search(r"[A-Za-z]", tok) or len(tok) < 2:
        return False
    # Viết hoa toàn bộ (API, URL, HTTP) hoặc có hoa ở giữa (YouTube, TensorFlow, OpenCV, useEffect)
    if tok.isupper() and len(tok) >= 2:
        return True
    if any(ch.isupper() for ch in tok[1:]):
        return True
    if "." in tok or "'" in tok:
        return True
    # Không khớp âm tiết tiếng Việt không dấu (chứa f/j/w/z, cụm phụ âm Anh, đuôi -r/-l/-s/-k/-d...)
    if not _VN_SYL_RE.match(low):
        return True
    return False


def audit_terms(work: Path, root: Path, cfg_tts: dict, preview: bool = False) -> dict:
    """Quét toàn bộ thuật ngữ tiếng Anh trong translated.json bằng sea-g2p + bảng IPA hiện tại,
    phát hiện từ bị Việt hóa sai, bất nhất quán IPA giữa các câu, hoặc lệch số nhiều/chính tả."""
    from dub.translate import load_ipa_phonemes, load_video_readings

    trans_path = work / "translated.json"
    if not trans_path.exists():
        raise FileNotFoundError(f"Chưa thấy {trans_path}. Hãy dịch hoặc import-translate trước.")
    rows = read_json(trans_path)
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    raw_ipa = load_ipa_phonemes(root, work)
    raw_ipa_lower = {k.lower() for k in raw_ipa}
    expanded_ipa = voice_ipa(expand_phoneme_keys(raw_ipa))
    vid_readings = {r.get("term", "").lower() for r in load_video_readings(work) if r.get("term")}
    known_lower = raw_ipa_lower | set(expanded_ipa.keys()) | vid_readings

    try:
        from vieneu_utils.phonemize_text import _get_normalizer, phonemize_text_with_emotions

        norm = _get_normalizer()
        has_g2p = True
    except Exception:  # noqa: BLE001
        norm = None
        phonemize_text_with_emotions = None
        has_g2p = False

    # Nhóm theo dạng chữ thường, đồng thời ưu tiên cụm nhiều từ có trong bảng IPA/readings
    multi_phrases = sorted([k for k in known_lower if " " in k], key=len, reverse=True)
    term_stats: dict[str, dict] = {}

    def _record(key: str, surface: str, sid: int) -> None:
        st = term_stats.setdefault(key, {"term": surface, "forms": set(), "count": 0, "sids": []})
        st["forms"].add(surface)
        st["count"] += 1
        if sid not in st["sids"]:
            st["sids"].append(sid)
        # Ưu tiên giữ dạng viết có chữ hoa làm nhãn hiển thị
        if any(c.isupper() for c in surface) and not any(c.isupper() for c in st["term"]):
            st["term"] = surface

    for r in rows:
        sid = r["id"]
        vi = effective_text(r, shortened)
        masked = vi
        for ph in multi_phrases:
            pat = re.compile(r"(?<!\w)" + re.escape(ph) + r"(?!\w)", re.IGNORECASE)
            for m in pat.finditer(masked):
                _record(ph, m.group(0), sid)
            masked = pat.sub(" ", masked)
        for m in re.finditer(r"\b(?:[A-Za-z][A-Za-z0-9._'-]*[A-Za-z0-9]|[A-Za-z]{2,})\b", masked):
            tok = m.group(0).strip(".'-")
            if tok.lower() == "ai" and tok != "AI":
                continue
            if tok.lower() == "go":
                if tok == "Go" and "G O" in voice_text(vi, expanded_ipa):
                    _record("go", tok, sid)
                continue
            if _is_english_term(tok, known_lower):
                _record(tok.lower(), tok, sid)

    # Kiểm tra cụm gốc số ít/số nhiều (vd API vs APIs, agent vs agents)
    stems: dict[str, list[str]] = {}
    for k in term_stats:
        stem = k[:-1] if len(k) >= 4 and k.endswith("s") and not k.endswith("ss") else k
        stems.setdefault(stem, []).append(k)
    variant_keys = {k for grp in stems.values() if len(grp) > 1 for k in grp}

    def _ipa_core(p: str) -> str:
        return re.sub(r"[\sˈˌː]", "", p)

    pre_n = len(phonemize_text_with_emotions("đây là", phoneme_dict=expanded_ipa).strip().rstrip(".").split()) if (has_g2p and phonemize_text_with_emotions) else 2
    suf_n = len(phonemize_text_with_emotions("trong", phoneme_dict=expanded_ipa).strip().rstrip(".").split()) if (has_g2p and phonemize_text_with_emotions) else 1

    items = []
    for k, st in sorted(term_stats.items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        forms = sorted(st["forms"])
        ipas: list[str] = []
        ipa_cores: set[str] = set()
        g2p_keys: set[str] = set()
        if has_g2p and phonemize_text_with_emotions is not None and norm is not None:
            for form in forms:
                b = voice_text(normalize_bilingual(form), expanded_ipa)
                framed = phonemize_text_with_emotions(f"đây là {b} trong", phoneme_dict=expanded_ipa).strip().rstrip(".")
                toks = framed.split()
                p_ctx = " ".join(toks[pre_n: len(toks) - suf_n]).strip() if len(toks) > pre_n + suf_n else ""
                ended = phonemize_text_with_emotions(f"đây là {b}.", phoneme_dict=expanded_ipa).strip().rstrip(".")
                etoks = ended.split()
                p_end = " ".join(etoks[pre_n:]).strip() if len(etoks) > pre_n else ""
                p_iso = phonemize_text_with_emotions(b, phoneme_dict=expanded_ipa).strip().rstrip(".") if not (p_ctx or p_end) else ""
                for cand in (p_ctx, p_end, p_iso):
                    if cand and _ipa_core(cand) not in ipa_cores and cand not in ipas:
                        ipas.append(cand)
                        ipa_cores.add(_ipa_core(cand))
                fn = norm.normalize(f"đây là {b} trong", punc_norm=False)
                m = re.search(r"đây là\s+(.+?)\s+trong\b", fn, flags=re.IGNORECASE)
                g2p_keys.add(m.group(1).strip() if m else b.lower())
        # Bỏ qua trường hợp chỉ khác viết hoa chữ cái đầu câu (vd Code vs code)
        non_cap_forms = {f for f in forms if f != f.lower() and f != f.capitalize()}
        real_case_diff = len(forms) > 1 and (bool(non_cap_forms) and len({f.lower() for f in forms}) == 1)
        flags = []
        if len(ipa_cores) > 1:
            flags.append("bất nhất quán IPA")
        if any(_VN_TONE_IPA_RE.search(p) for p in ipas):
            flags.append("bị Việt hóa")
        if k in variant_keys or real_case_diff:
            flags.append("lệch dạng viết/số nhiều")
        items.append({
            "term": st["term"],
            "forms": forms,
            "count": st["count"],
            "sids": st["sids"][:10],
            "g2p_keys": sorted(g2p_keys),
            "ipas": ipas,
            "in_dict": k in raw_ipa_lower or any(gk in expanded_ipa for gk in g2p_keys),
            "flags": flags,
        })

    preview_path = None
    if preview and items:
        import numpy as np

        vcfg = {**cfg_tts, "engine": "vieneu"}
        eng = VieNeuEngine(vcfg, root, work)
        try:
            eng.load()
            terms_to_read = [normalize_bilingual(it["term"]) for it in items]
            wavs = eng._safe_infer_batch(terms_to_read, seed=42)
            pause = np.zeros(int(SR * 0.45), dtype=np.float32)
            parts = []
            for w in wavs:
                tw = trim_silence(w, SR)
                if tw.size:
                    parts.extend([tw, pause])
            if parts:
                preview_path = work / "out" / "terms_preview.wav"
                write_wav(preview_path, np.concatenate(parts), SR)
        finally:
            eng.unload()

    report = {
        "total_terms": len(items),
        "flagged": sum(1 for it in items if it["flags"]),
        "preview_path": str(preview_path) if preview_path else None,
        "items": items,
    }
    write_json(work / "terms_audit.json", report)
    return report


def prepare_voice(src: Path, root: Path, cfg: dict, start: float | None = None, end: float | None = None) -> None:
    """Đổi file ghi âm thành voices/ref_vi.wav (mono 24 kHz) và nhờ Whisper chép lời vào ref_vi.txt."""
    from dub.utils import run_ffmpeg

    out_wav = root / cfg.get("ref_audio", "voices/ref_vi.wav")
    out_txt = root / cfg.get("ref_text", "voices/ref_vi.txt")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    args = []
    if start is not None:
        args += ["-ss", f"{start:.3f}"]
    if end is not None:
        args += ["-to", f"{end:.3f}"]
    tmp = out_wav.with_name("ref_tmp.wav")
    try:
        run_ffmpeg([*args, "-i", src, "-ac", "1", "-ar", str(SR), "-af", "highpass=f=70,loudnorm=I=-20:TP=-2", tmp],
                   "chuyển giọng mẫu")
        wav, sr = read_wav(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    wav = trim_silence(wav, sr, pad=0.15)
    dur = wav.size / sr
    if dur > 12:
        log.warning("Giọng mẫu dài %.1f giây; nên cắt còn 5–10 giây bằng --start/--end, cắt ở chỗ ngắt câu.", dur)
    elif dur < 3:
        log.warning("Giọng mẫu chỉ %.1f giây, quá ngắn; nên 5–10 giây.", dur)
    write_wav(out_wav, wav, sr)
    listener = Listener(cfg.get("qc", {}).get("whisper_model", "large-v3-turbo"), beam_size=5)
    try:
        text = listener.transcribe(out_wav)
    finally:
        listener.unload()
    out_txt.write_text(text.strip() + "\n", encoding="utf-8")
    log.info("Đã lưu %s (%.1f giây) và %s:\n  \"%s\"\nHãy mở %s, sửa cho đúng từng chữ bạn đã đọc.",
             out_wav, dur, out_txt, text.strip(), out_txt)
