"""Giai đoạn 7 — Chuyển giao ngữ điệu gốc (Prosody Transfer).

Trích xuất đặc trưng ngữ điệu thực tế của diễn giả gốc (năng lượng từng câu & đường bao năng lượng
trong câu, cao độ F0 theo bán cung, độ biến thiên ngữ điệu, độ dốc cuối câu, tốc độ nói cục bộ)
và chuyển giao có kiểm soát sang giọng TTS tiếng Việt (an toàn thanh điệu tiếng Việt):
  1. Điều chỉnh độ biểu cảm (temperature) của VieNeu-TTS theo sắc thái từng câu (trầm / thường / nhấn mạnh / câu hỏi).
  2. Dịch chuyển thanh ghi cao độ F0 mức câu (±1,5 bán cung, bảo toàn formant bằng FFmpeg rubberband)
     để giữ đúng độ tươi/trầm của câu gốc mà KHÔNG làm méo 6 thanh điệu tiếng Việt.
  3. Chuyển giao dải động năng lượng từng câu (±3,5 dB) + đường bao nhấn nhẹ trong câu (±1,5 dB)
     để giọng lồng tiếng có cao trào, độ nhấn và dải LRA tự nhiên như người thuyết trình thật.
"""

from __future__ import annotations

import itertools
import math
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from dub import rhythm
from dub.sync import digest
from dub.utils import (
    ffmpeg_exe,
    log,
    read_json,
    read_wav,
    run_ffmpeg,
    soft_limit,
    time_stretch,
    write_json,
    write_wav,
)

# ---------------------------------------------------------------- trích xuất F0 (FFT-YIN) & năng lượng thuần NumPy

def fast_yin_stats(seg: np.ndarray, sr: int, fmin: float = 70.0, fmax: float = 420.0) -> tuple[float, float, float]:
    """Ước lượng (median_f0_hz, f0_std_semitones, end_slope_semitones) bằng YIN-FFT thuần NumPy."""
    if seg.ndim > 1:
        seg = seg.mean(axis=1)
    step = max(1, sr // 16000)
    raw = np.asarray(seg, dtype=np.float64)
    if step > 1 and raw.size >= step * 3:
        # Lọc thông thấp nhẹ trước khi hạ mẫu để giảm aliasing từ âm xát tần số cao vào dải F0
        kernel = np.ones(step, dtype=np.float64) / step
        raw = np.convolve(raw, kernel, mode="same")
    y = raw[::step]
    s = sr / step
    frame = 1024
    hop = 256
    if y.size < frame:
        return 0.0, 0.0, 0.0

    n_frames = 1 + (y.size - frame) // hop
    idx = np.arange(frame)[None, :] + (np.arange(n_frames) * hop)[:, None]
    frames = y[idx]
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    rms_thr = max(1e-4, float(np.percentile(rms, 30)) * 0.6)
    tau_min = max(2, int(s / fmax))
    tau_max = min(frame // 2, int(s / fmin))
    if tau_max <= tau_min:
        return 0.0, 0.0, 0.0

    half = frame // 2
    x = frames[:, :half]
    fft_n = 1 << (frame - 1).bit_length()
    ac = np.fft.irfft(
        np.fft.rfft(x, n=fft_n, axis=1).conj() * np.fft.rfft(frames, n=fft_n, axis=1),
        n=fft_n, axis=1,
    )[:, : tau_max + 1]
    e0 = np.sum(x ** 2, axis=1, keepdims=True)
    cs = np.concatenate([np.zeros((n_frames, 1)), np.cumsum(frames ** 2, axis=1)], axis=1)
    etau = cs[:, half : half + tau_max + 1] - cs[:, : tau_max + 1]
    diff = np.maximum(0.0, e0 + etau - 2.0 * ac)
    diff[:, 0] = 1.0
    cum = np.cumsum(diff[:, 1:], axis=1)
    taus = np.arange(1, tau_max + 1)[None, :]
    cmndf = np.ones_like(diff)
    cmndf[:, 1:] = diff[:, 1:] * taus / np.maximum(cum, 1e-12)

    f0s = np.zeros(n_frames, dtype=np.float64)
    for k in range(n_frames):
        if rms[k] < rms_thr:
            continue
        sub = cmndf[k, tau_min : tau_max + 1]
        below = np.flatnonzero(sub < 0.15)
        if below.size:
            t_idx = int(below[0])
            while t_idx + 1 < sub.size and sub[t_idx + 1] < sub[t_idx]:
                t_idx += 1
            tau = float(tau_min + t_idx)
            ti = int(tau)
            if 1 <= ti < tau_max:
                a, b, c = cmndf[k, ti - 1], cmndf[k, ti], cmndf[k, ti + 1]
                denom = a - 2.0 * b + c
                if abs(denom) > 1e-12:
                    tau = tau + 0.5 * (a - c) / denom
            if tau > 0:
                f0s[k] = s / tau

    voiced = f0s[f0s > 0]
    if voiced.size < 3:
        return 0.0, 0.0, 0.0
    med = float(np.median(voiced))
    st_arr = 12.0 * np.log2(voiced / med)
    cut = max(1, int(voiced.size * 0.75))
    end_slope = float(np.median(st_arr[cut:]) - np.median(st_arr[:cut])) if cut < voiced.size else 0.0
    return round(med, 2), round(float(np.std(st_arr)), 2), round(end_slope, 2)


def extract_energy_profile(seg: np.ndarray) -> tuple[float, list[float]]:
    """Trả về (active_rms_db, [start_rel_db, mid_rel_db, end_rel_db]) của một phân đoạn thoại."""
    if seg.ndim > 1:
        seg = seg.mean(axis=1)
    y = np.asarray(seg, dtype=np.float32)
    if y.size < 32:
        return -60.0, [0.0, 0.0, 0.0]
    peak = float(np.max(np.abs(y)))
    if peak < 1e-5:
        return -60.0, [0.0, 0.0, 0.0]
    # Chỉ đo trên các mẫu vượt ngưỡng yên lặng để không bị khoảng lặng đầu/cuối kéo tụt RMS
    active = y[np.abs(y) >= peak * 0.05]
    base_rms = float(np.sqrt(np.mean((active if active.size >= 32 else y) ** 2)) + 1e-9)
    base_db = 20.0 * math.log10(base_rms)

    n = y.size
    z1, z2 = int(n * 0.30), int(n * 0.70)
    zones = [y[:max(1, z1)], y[z1:max(z1 + 1, z2)], y[z2:]]
    arc = []
    for z in zones:
        r = float(np.sqrt(np.mean(z ** 2)) + 1e-9)
        rel = float(np.clip(20.0 * math.log10(r) - base_db, -6.0, 6.0))
        arc.append(round(rel, 2))
    return round(base_db, 2), arc


def extract_utterance_prosody(seg: np.ndarray, sr: int) -> dict:
    """Trích xuất đầy đủ năng lượng, đường bao 3 vùng và đặc trưng F0 cho một câu gốc."""
    energy_db, arc = extract_energy_profile(seg)
    f0_hz, f0_std, end_slope = fast_yin_stats(seg, sr)
    return {
        "energy_db": energy_db,
        "energy_arc": arc,
        "f0_hz": f0_hz,
        "f0_std_st": f0_std,
        "end_slope_st": end_slope,
    }


def infer_speaker_gender(median_f0_hz: float | None) -> str | None:
    """Ước lượng từ F0 trung vị (Hz) để gợi ý giọng khi người dùng yêu cầu.

    Chỉ kết luận khi F0 rõ ràng (>= 175 Hz -> nữ, <= 135 Hz -> nam); vùng giao thoa 135–175 Hz trả None.
    """
    if median_f0_hz is None or median_f0_hz <= 0:
        return None
    if median_f0_hz >= 175.0:
        return "female"
    if median_f0_hz <= 135.0:
        return "male"
    return None


def classify_style(rel_energy_db: float, rel_pitch_st: float, f0_std_st: float,
                   end_slope_st: float, text: str = "") -> str:
    """Phân loại sắc thái giọng nói của câu gốc: excited | question | calm | neutral."""
    t = (text or "").strip().rstrip("\"')]”’»")
    if t.endswith("!") or rel_energy_db >= 1.5 or rel_pitch_st >= 1.8:
        return "excited"
    if t.endswith("?") or end_slope_st >= 1.2:
        return "question"
    if rel_energy_db <= -1.5 and f0_std_st < 3.0:
        return "calm"
    return "neutral"


# Hiệu chỉnh nhẹ trên tín hiệu đo được (temperature, bán cung, dB).
DELIVERY_BIAS = {
    "neutral": (0, 0, 0), "explain": (-.015, 0, 0), "continuation": (0, .12, 0),
    "emphatic": (.065, .35, .85), "question": (.04, .3, .1), "rhetorical": (.02, .16, -.15),
    "transition": (.025, .25, .3), "excited": (.075, .4, .65), "calm": (-.045, -.3, -.45),
    "humorous": (.05, .25, .15), "sarcastic": (.015, -.28, -.1),
}


def delivery_for(row: dict) -> str:
    label = row.get("delivery")
    if isinstance(label, str) and label in DELIVERY_BIAS:
        return label
    text = (row.get("vi") or row.get("text") or row.get("en") or "").strip().rstrip("\"')]”’»")
    if text.endswith("?"):
        return "question"
    if text.endswith((",", ";", ":", "—", "–")):
        return "continuation"
    if re.match(r"(?:tiếp theo|chuyển sang|sang phần|cuối cùng|bây giờ hãy)\b", text, re.IGNORECASE):
        return "transition"
    if re.match(r"(?:điểm quan trọng|điều cốt lõi|hãy nhớ|lưu ý)\b", text, re.IGNORECASE):
        return "emphatic"
    if re.match(r"(?:nghĩa là|tức là|nói cách khác|ví dụ)\b", text, re.IGNORECASE):
        return "explain"
    return "neutral"


CONTOUR_VERSION = 1


def _smooth_continuations(sentences: list[dict], segments: dict, min_pitch: float) -> None:
    """Lấy một phần nhỏ mức âm và cao độ của câu kề, không truyền hiệu ứng qua nhiều câu."""
    original = {k: dict(v) for k, v in segments.items()}
    for left, right in itertools.pairwise(sentences):
        a, b = str(left["id"]), str(right["id"])
        if (original[a]["delivery"] != "continuation"
                or original[b]["delivery"] not in ("neutral", "continuation", "explain")
                or any(row.get("emphasis") or str(row.get("vi", "")).rstrip().endswith(("?", "!"))
                       for row in (left, right))
                or not rhythm.same_passage(left, right)):
            continue
        for current, neighbor in ((a, b), (b, a)):
            for key in ("target_pitch_st", "target_energy_db"):
                value = segments[current][key] + .18 * (original[neighbor][key] - original[current][key])
                segments[current][key] = 0.0 if key == "target_pitch_st" and abs(value) < min_pitch else round(value, 2)
        if any(segments[k][field] != original[k][field] for k in (a, b)
               for field in ("target_pitch_st", "target_energy_db")):
            segments[a]["linked_to_next"] = True


def analyze_video_prosody(work: Path, sentences: list[dict], cfg_prosody: dict | None = None,
                           base_temperature: float = 0.68, *, save: bool = True,
                           natural_reading: bool = False, cached_only: bool = False) -> dict:
    """Phân tích ngữ điệu toàn video từ vocals.wav (hoặc audio.wav) và lưu work/prosody.json."""
    c = cfg_prosody or {}
    if not c.get("enabled", True) or not sentences:
        return {"enabled": False, "segments": {}}

    vocals = work / "stems" / "vocals.wav"
    vad = read_json(work / "vad.json") if (work / "vad.json").is_file() else {}
    audio_path = vocals if vocals.exists() and vad.get("source") != "audio.wav" else work / "audio.wav"
    if not audio_path.exists():
        return {"enabled": False, "segments": {}}

    cache_path = work / "prosody.json"
    st = audio_path.stat()
    contextual = c.get("contextual", True)
    sent_digest = digest([[s.get(k) for k in ("id", "start", "end", "en", "vi", "text", "delivery",
                                               "speaker", "anchor", "pause_type")] for s in sentences])
    sig = {
        "audio": audio_path.name,
        "size": st.st_size,
        "mtime": st.st_mtime_ns,
        "n_sents": len(sentences),
        "timing_digest": digest([[s["id"], s["start"], s["end"]] for s in sentences]),
        "sent_digest": sent_digest,
        "contextual": contextual,
        "cfg": {k: c.get(k) for k in (
            "energy_strength", "max_energy_db", "pitch_strength", "max_pitch_semitones",
            "min_pitch_semitones", "adaptive_temperature", "temp_delta_excited", "temp_delta_calm",
        )},
        "base_temp": round(float(base_temperature), 3),
    }
    if natural_reading:
        sig["natural_reading"] = rhythm.VERSION
    if contextual:
        sig["contour"] = CONTOUR_VERSION
        sig["emphasis"] = [s["id"] for s in sentences if s.get("emphasis")]
    sig["voice_edges"] = digest([(s.get("source_head_ms", 0), s.get("voice_tail_ms", s.get("source_tail_ms", 0)))
                                  for s in sentences])
    features = {}
    if cache_path.exists():
        try:
            old = read_json(cache_path)
            if old.get("sig") == sig:
                return old
            # Đổi lời, ngữ điệu hay mốc chuyển cảnh không đổi số đo âm thanh.
            # Chỉ lấy đặc trưng gốc, luôn tính lại nhãn và mức đã làm mượt.
            if all(old["sig"].get(k) == sig[k] for k in ("audio", "size", "mtime", "timing_digest")):
                keys = ("energy_db", "energy_arc", "f0_hz", "f0_std_st", "end_slope_st")
                features = {s["id"]: {k: old["segments"][str(s["id"])][k] for k in keys} for s in sentences}
        except Exception:  # noqa: BLE001
            features = {}

    if not features and cached_only:
        return {}  # Khi mở Studio không quét lại WAV dài để dự báo câu cần đọc.
    if not features:
        wav, sr = read_wav(audio_path)
        for s in sentences:
            a = max(0, round(float(s["start"]) * sr))
            b = min(wav.size, round(float(s["end"]) * sr))
            features[s["id"]] = extract_utterance_prosody(wav[a:b], sr) if b > a + 32 else {
                "energy_db": -60.0, "energy_arc": [0.0, 0.0, 0.0],
                "f0_hz": 0.0, "f0_std_st": 0.0, "end_slope_st": 0.0,
            }

    raw_items: list[tuple[dict, dict, float]] = []
    for s in sentences:
        slot = max(0.1, float(s["end"]) - float(s["start"]))
        en_text = str(s.get("en") or s.get("text") or "")
        wps = len(re.findall(r"[A-Za-z0-9']+", en_text)) / slot
        raw_items.append((s, features[s["id"]], wps))

    valid_e = [f["energy_db"] for _, f, _ in raw_items if f["energy_db"] > -55.0]
    valid_f0 = [f["f0_hz"] for _, f, _ in raw_items if f["f0_hz"] > 0]
    valid_wps = [w for _, _, w in raw_items if w > 0.2]
    med_e = float(np.median(valid_e)) if valid_e else -24.0
    med_f0 = float(np.median(valid_f0)) if valid_f0 else 160.0
    med_wps = float(np.median(valid_wps)) if valid_wps else 2.8

    e_str = float(c.get("energy_strength", 0.60))
    max_e = float(c.get("max_energy_db", 3.5))
    p_str = float(c.get("pitch_strength", 0.35))
    max_p = float(c.get("max_pitch_semitones", 1.5))
    min_p = float(c.get("min_pitch_semitones", 0.25))
    adapt_temp = bool(c.get("adaptive_temperature", True))
    dt_exc = float(c.get("temp_delta_excited", 0.10))
    dt_calm = float(c.get("temp_delta_calm", -0.06))

    segments: dict[str, dict] = {}
    style_counts = {"excited": 0, "question": 0, "calm": 0, "neutral": 0}
    for s, feat, wps in raw_items:
        rel_e = round(feat["energy_db"] - med_e, 2) if feat["energy_db"] > -55.0 else 0.0
        rel_p = round(12.0 * math.log2(feat["f0_hz"] / med_f0), 2) if feat["f0_hz"] > 0 else 0.0
        tempo_ratio = round(wps / med_wps, 3) if med_wps > 0 else 1.0
        txt = str(s.get("vi") or s.get("en") or s.get("text") or "")
        style = classify_style(rel_e, rel_p, feat["f0_std_st"], feat["end_slope_st"], txt)
        style_counts[style] += 1
        delivery = delivery_for(s) if contextual else "neutral"
        temp_bias, pitch_bias, energy_bias = DELIVERY_BIAS[delivery]
        target_e = round(float(np.clip(e_str * rel_e + energy_bias, -max_e, max_e)), 2)
        raw_tp = float(np.clip(p_str * rel_p + pitch_bias, -max_p, max_p))
        target_p = round(raw_tp, 2) if abs(raw_tp) >= min_p else 0.0

        if adapt_temp:
            delta = dt_exc if style == "excited" else (dt_exc * 0.7 if style == "question" else (dt_calm if style == "calm" else 0.0))
            if temp_bias:
                delta = .55 * delta + temp_bias
            tts_temp = round(float(np.clip(base_temperature + delta, 0.55, 0.88)), 2)
        else:
            tts_temp = round(float(base_temperature), 2)

        segments[str(s["id"])] = {
            **feat,
            "rel_energy_db": rel_e,
            "rel_pitch_st": rel_p,
            "tempo_ratio": tempo_ratio,
            "style": style,
            "delivery": delivery,
            "target_energy_db": target_e,
            "target_pitch_st": target_p,
            "tts_temperature": tts_temp,
        }

    if contextual:
        _smooth_continuations(sentences, segments, min_p)
        if natural_reading and adapt_temp:
            rhythm.connect(sentences, segments)
    data = {
        "enabled": True,
        "sig": sig,
        "source": audio_path.name,
        "baseline": {
            "median_energy_db": round(med_e, 2),
            "median_f0_hz": round(med_f0, 2),
            "median_wps": round(med_wps, 2),
        },
        "style_counts": style_counts,
        "segments": segments,
    }
    if save:
        write_json(cache_path, data)
    log.info("Ngữ điệu gốc (GĐ 7): F0 chuẩn %.1f Hz, năng lượng %.1f dBFS (%s) | nhấn mạnh: %d, hỏi: %d, trầm: %d, thường: %d.",
             med_f0, med_e, audio_path.name,
             style_counts["excited"], style_counts["question"], style_counts["calm"], style_counts["neutral"])
    return data


# ---------------------------------------------------------------- chuyển giao DSP (Rubberband + đường bao năng lượng)

@lru_cache(maxsize=1)
def has_rubberband() -> bool:
    """Kiểm tra bản FFmpeg hiện tại có hỗ trợ bộ lọc rubberband (bảo toàn formant) hay không."""
    try:
        res = subprocess.run([ffmpeg_exe(), "-hide_banner", "-filters"],
                             check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return res.returncode == 0 and "rubberband" in res.stdout
    except Exception:  # noqa: BLE001
        return False


def time_pitch_stretch(src: Path, dst: Path, tempo: float = 1.0, pitch_semitones: float = 0.0) -> None:
    """Đổi tốc độ và/hoặc dịch thanh ghi cao độ (bảo toàn formant) trong 1 lượt duy nhất bằng FFmpeg rubberband."""
    need_tempo = abs(tempo - 1.0) > 0.005
    need_pitch = abs(pitch_semitones) >= 0.15
    if not need_tempo and not need_pitch:
        if src.resolve() != dst.resolve():
            wav, sr = read_wav(src)
            write_wav(dst, wav, sr)
        return
    if has_rubberband():
        pitch_scale = 2.0 ** (pitch_semitones / 12.0)
        flt = f"rubberband=tempo={tempo:.5f}:pitch={pitch_scale:.5f}:formant=preserved:pitchq=quality"
        run_ffmpeg(["-i", src, "-filter:a", flt, dst], "đổi tốc độ/cao độ (rubberband)")
        return
    # Fallback an toàn nếu bản FFmpeg không có rubberband: chỉ đổi tempo bằng atempo
    if need_tempo:
        time_stretch(src, dst, tempo)
    elif src.resolve() != dst.resolve():
        wav, sr = read_wav(src)
        write_wav(dst, wav, sr)


def apply_energy_envelope(wav: np.ndarray, sr: int, energy_arc: list[float] | None = None,
                          strength: float = 0.35, max_db: float = 1.5, fade_ms: float = 8.0) -> np.ndarray:
    """Áp đường bao năng lượng mượt 3 vùng (đầu/giữa/cuối câu, giới hạn ±max_db) và fade đầu/cuối 8ms."""
    out = np.asarray(wav, dtype=np.float32).copy()
    n = out.size
    if n < 16:
        return out
    if energy_arc and len(energy_arc) == 3 and strength > 0 and max_db > 0:
        pts_db = [float(np.clip(v * strength, -max_db, max_db)) for v in energy_arc]
        # Nội suy cosine mượt qua 3 tâm vùng (0.15, 0.50, 0.85) để không bị gãy biên độ
        if max(abs(d) for d in pts_db) >= 0.15:
            # Dùng smoothstep nội suy giữa 3 điểm neo [0.0->p0, 0.5->p1, 1.0->p2]
            db_curve = np.empty(n, dtype=np.float32)
            mid = n // 2
            u1 = 0.5 - 0.5 * np.cos(np.pi * np.linspace(0.0, 1.0, max(1, mid), dtype=np.float32))
            u2 = 0.5 - 0.5 * np.cos(np.pi * np.linspace(0.0, 1.0, max(1, n - mid), dtype=np.float32))
            db_curve[:mid] = pts_db[0] + (pts_db[1] - pts_db[0]) * u1
            db_curve[mid:] = pts_db[1] + (pts_db[2] - pts_db[1]) * u2
            gains = np.power(10.0, db_curve / 20.0).astype(np.float32)
            out *= gains
    # Micro fade-in / fade-out 8ms khử tiếng tách (click) ở mép cắt wav
    if fade_ms > 0:
        nf = min(n // 4, int(sr * fade_ms / 1000.0))
        if nf > 1:
            ramp = np.linspace(0.0, 1.0, nf, dtype=np.float32)
            out[:nf] *= ramp
            out[-nf:] *= ramp[::-1]
    return soft_limit(out, ceiling=0.95, knee=0.85)


def apply_prosody_dsp(src: Path, dst: Path, speed: float = 1.0, pitch_st: float = 0.0,
                      energy_arc: list[float] | None = None, cfg_prosody: dict | None = None) -> Path:
    """Chạy hậu xử lý tốc độ + dịch cao độ formant-preserved + đường bao năng lượng trên 1 câu TTS."""
    c = cfg_prosody or {}
    enabled = bool(c.get("enabled", True))
    use_pitch = enabled and bool(c.get("transfer_pitch", True))
    eff_pitch = float(pitch_st) if use_pitch else 0.0
    use_arc = enabled and bool(c.get("transfer_energy_arc", True))
    arc_strength = float(c.get("arc_strength", 0.35))
    arc_max_db = float(c.get("arc_max_db", 1.5))

    need_dsp = abs(speed - 1.0) > 0.01 or abs(eff_pitch) >= 0.25
    work_src = src
    if need_dsp:
        time_pitch_stretch(src, dst, tempo=speed, pitch_semitones=eff_pitch)
        work_src = dst
    if use_arc and energy_arc and max(abs(x) for x in energy_arc) * arc_strength >= 0.15:
        wav, sr = read_wav(work_src)
        shaped = apply_energy_envelope(wav, sr, energy_arc, strength=arc_strength, max_db=arc_max_db)
        write_wav(dst, shaped, sr)
        return dst
    return work_src


def transfer_energy_db(base_clip_db: float, prosody_entry: dict | None,
                       cfg_prosody: dict | None = None) -> float:
    """Tính mức RMS mục tiêu (dBFS) cho từng câu khi ghép track giọng Việt ở khâu mix."""
    c = cfg_prosody or {}
    if not prosody_entry or not c.get("enabled", True) or not c.get("transfer_energy", True):
        return base_clip_db
    delta = float(prosody_entry.get("target_energy_db", 0.0))
    max_e = float(c.get("max_energy_db", 3.5))
    return base_clip_db + float(np.clip(delta, -max_e, max_e))
