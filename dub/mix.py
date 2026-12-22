"""Khâu 7 — ghép giọng Việt theo trục thời gian, trộn với âm thanh gốc và xuất mp4 + phụ đề."""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

from dub.exports import commit_media as _commit_mp4  # giữ tương thích với mã gọi cũ
from dub.subtitles import write_srt
from dub.utils import decode_audio, ffmpeg_exe, log, read_json, read_optional_json, read_wav, rms_db, run_ffmpeg, soft_limit, write_wav

VOICE_SR = 48000
# Mức nền phòng khi video không có nhạc rõ; xuất MP4, nghe thử và thanh trượt Web dùng chung giá trị này
WEAK_BACKGROUND_VOLUME = 0.45
BACKGROUND_VERSION = 2


def build_voice_track(work: Path, timeline: list[dict], total: float, sr: int = VOICE_SR,
                      clip_db: float = -23.0, prosody: dict | None = None,
                      cfg_prosody: dict | None = None) -> np.ndarray:
    """Đặt từng câu vào đúng thời điểm; cân âm lượng theo ngữ điệu gốc (GĐ 7), giới hạn đỉnh mượt và fade 8ms."""
    from dub.prosody import transfer_energy_db

    track = np.zeros(int(total * sr) + 1, dtype=np.float32)
    fade_n = max(1, int(sr * 0.008))
    for t in timeline:
        if not t.get("file"):
            continue
        wav, s = read_wav(work / t["file"])
        if s != sr:
            wav = decode_audio(work / t["file"], sr)
        p_entry = (prosody or {}).get(str(t["id"])) if prosody is not None else (
            {"target_energy_db": t["target_energy_db"]} if t.get("target_energy_db") is not None else None
        )
        target_db = transfer_energy_db(clip_db, p_entry, cfg_prosody)
        gain = 10 ** ((target_db - rms_db(wav)) / 20)
        wav = soft_limit((wav * float(np.clip(gain, 0.20, 4.5))).astype(np.float32), ceiling=0.94, knee=0.84)
        nf = min(fade_n, wav.size // 4)
        if nf > 1:
            ramp = np.linspace(0.0, 1.0, nf, dtype=np.float32)
            wav[:nf] *= ramp
            wav[-nf:] *= ramp[::-1]
        i = int(round(t["start"] * sr))
        if i >= track.size:
            continue
        seg = wav[: track.size - i]
        if seg.size < wav.size and seg.size > 1:
            nf_clip = min(fade_n, seg.size)
            seg = seg.copy()
            seg[-nf_clip:] *= np.linspace(1.0, 0.0, nf_clip, dtype=np.float32)
        track[i: i + seg.size] += seg
    return soft_limit(track, ceiling=0.95, knee=0.86)


def subtitle_entries(timeline: list[dict], rows: dict, spoken: dict) -> list[tuple[float, float, str, str, float]]:
    """(start, end, vi, en, speech_end) theo thời điểm câu tiếng Việt được đọc (speech_end: lúc giọng Việt dứt)."""
    items = [t for t in timeline if t.get("file")]
    out = []
    for k, t in enumerate(items):
        start = t["start"]
        end = max(start + t["duration"], t["orig_end"])
        if k + 1 < len(items):
            end = min(end, items[k + 1]["start"] - 0.05)
        end = max(end, start + t["duration"] * 0.8)
        out.append((start, end, spoken.get(t["id"], rows[t["id"]]["vi"]), rows[t["id"]]["en"],
                    start + t["duration"]))
    return out


def subtitle_parts(subs: list[tuple], rows: dict, cfg: dict, ids=None) -> dict:
    """Giữ từng ngôn ngữ riêng vì mỗi tiếng có thể chiếm nhiều dòng trong khung."""
    from dub.subtitles import split_bilingual_cue, split_cue

    width = int(cfg.get("subtitle_max_chars", 42))
    lines = int(cfg.get("subtitle_max_lines", 2))
    minimum = float(cfg.get("subtitle_min_duration", 1.2))
    wrap = bool(cfg.get("subtitle_wrap_bilingual_overflow", False))
    result = {"vi": [], "song_ngu": [], "en": []}
    if ids is None:
        ids = [None] * len(subs)
    for sid, (start, end, vi, en, speech_end) in zip(ids, subs, strict=True):
        for a, b, text in split_cue(start, end, vi, width, lines, minimum, speech_end=speech_end):
            result["vi"].append((sid, a, b, {"vi": text}))
        for a, b, v, e in split_bilingual_cue(start, end, vi, en, width, 1, minimum,
                                              speech_end=speech_end, wrap_overflow=wrap):
            result["song_ngu"].append((sid, a, b, {"vi": v, "en": e} if e else {"vi": v}))
    for sid, row in sorted(rows.items(), key=lambda pair: pair[1]["start"]):
        for a, b, text in split_cue(row["start"], row["end"], row["en"], width, lines, minimum):
            result["en"].append((sid, a, b, {"en": text}))
    return result


def subtitle_cues(subs: list[tuple], rows: dict, cfg: dict, ids=None) -> dict:
    """Ghép chữ sau khi chia khung để cả ba SRT giữ đúng thứ tự dòng."""
    return {name: [(sid, a, b, "\n".join(parts.values())) for sid, a, b, parts in cues]
            for name, cues in subtitle_parts(subs, rows, cfg, ids).items()}


def write_subtitle_files(out: Path, subs: list[tuple], rows: dict, cfg: dict) -> None:
    """Ghi vi.srt, song_ngu.srt và en.srt; câu dài được tách thành nhiều phụ đề ngắn dễ đọc.

    vi.srt / en.srt: tối đa subtitle_max_lines dòng. Song ngữ dùng một dòng mỗi thứ tiếng.
    Nếu thiếu thời gian hoặc có từ quá dài, giữ nguyên chữ và cho phép dòng dài hơn."""
    for name, cues in subtitle_cues(subs, rows, cfg).items():
        write_srt(out / f"{name}.srt", [(a, b, text) for _, a, b, text in cues])


def auto_bg_gain(bg_rms_db: float, target_db: float = -24.0, min_active_db: float = -34.0) -> float:
    """Hệ số cân bằng nhạc nền tương đối: hạ nhạc quá to, không khuếch đại nhiễu/nền phòng yếu (< -34 dBFS)."""
    if bg_rms_db < min_active_db:
        return 1.0
    gain = 10.0 ** ((target_db - bg_rms_db) / 20.0)
    return float(np.clip(gain, 0.35, 1.5))


_LOUDNORM_FIELDS = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")


def measure_loudnorm(wav_path: Path, target_lufs: float = -16.0, tp: float = -1.5, lra: float = 11.0) -> dict | None:
    """Pass 1 của FFmpeg loudnorm: đo integrated loudness để Pass 2 dùng linear=true (giữ nguyên dải động GĐ 7)."""
    af = f"highpass=f=75,loudnorm=I={target_lufs}:TP={tp}:LRA={lra}:print_format=json"
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(wav_path), "-af", af, "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        return None
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        vals = {k: float(data[k]) for k in _LOUDNORM_FIELDS}
        if not all(math.isfinite(v) for v in vals.values()):
            return None
        return vals
    except (ValueError, KeyError, TypeError):
        return None


def _loudnorm_settings(cfg: dict) -> dict:
    return dict(target_lufs=float(cfg.get("voice_lufs", -16)), tp=-1.5, lra=11.0, highpass=75)


@lru_cache(maxsize=16)
def _measure_preview(path: Path, size: int, modified_ns: int, target: float) -> dict | None:
    return measure_loudnorm(path, target)


def preview_loudnorm(work: Path, cfg: dict) -> dict | None:
    """Ưu tiên số đo đã công bố cùng giọng. Bản cũ chỉ đo lại khi WAV hoặc đích đổi."""
    from dub import exports

    if not cfg.get("loudnorm_two_pass", True):
        return None
    path = work / exports.VOICE
    st = path.stat()
    data = exports.record(work)
    saved = data.get("loudnorm")
    settings = _loudnorm_settings(cfg)
    if (isinstance(saved, dict) and saved.get("settings") == settings
            and data["signatures"].get(exports.VOICE) == [st.st_size, st.st_mtime_ns]):
        values = saved.get("values")
        if isinstance(values, dict) and all(
                type(values.get(k)) in (int, float) and math.isfinite(values[k]) for k in _LOUDNORM_FIELDS):
            return values
    return _measure_preview(path.resolve(), st.st_size, st.st_mtime_ns, settings["target_lufs"])


def build_mix_filter(cfg: dict, mode: str, bg_vol_override: float | None = None,
                     voice_idx: int = 1, bg_idx: int = 2,
                     loudnorm_measured: dict | None = None) -> str:
    """Tạo chuỗi filter_complex trộn giọng Việt (stereo, highpass 75Hz, loudnorm) và nhạc nền (có auto-ducking)."""
    sr = int(cfg.get("sample_rate", 48000))
    lufs = float(cfg.get("voice_lufs", -16))
    if mode == "long_tieng":
        bg_vol = float(bg_vol_override if bg_vol_override is not None else cfg.get("background_volume", 1.0))
        duck = bool(cfg.get("duck_background", True))
    else:
        bg_vol = float(bg_vol_override if bg_vol_override is not None else cfg.get("original_volume", 0.12))
        duck = False

    if loudnorm_measured:
        ln_flt = (
            f"loudnorm=I={lufs}:TP=-1.5:LRA=11:"
            f"measured_I={loudnorm_measured['input_i']:.2f}:"
            f"measured_TP={loudnorm_measured['input_tp']:.2f}:"
            f"measured_LRA={loudnorm_measured['input_lra']:.2f}:"
            f"measured_thresh={loudnorm_measured['input_thresh']:.2f}:"
            f"offset={loudnorm_measured['target_offset']:.2f}:linear=true"
        )
    else:
        ln_flt = f"loudnorm=I={lufs}:TP=-1.5:LRA=11"
    voice_chain = f"[{voice_idx}:a]highpass=f=75,{ln_flt},aresample={sr},aformat=channel_layouts=stereo"
    bg_chain = f"[{bg_idx}:a]aresample={sr},aformat=channel_layouts=stereo"
    if mode == "long_tieng":
        bg_chain += ",highpass=f=20"
    bg_chain += f",volume={bg_vol:.4f}"
    if duck:
        threshold = float(cfg.get("duck_threshold", 0.02))
        ratio = float(cfg.get("duck_ratio", 4.0))
        attack = float(cfg.get("duck_attack", 40))
        release = float(cfg.get("duck_release", 350))
        return (
            f"{voice_chain},asplit=2[vi][vi_sc];"
            f"{bg_chain}[bg_raw];"
            f"[bg_raw][vi_sc]sidechaincompress=threshold={threshold}:ratio={ratio}:attack={attack}:release={release}:makeup=1[bg];"
            f"[vi][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
        )
    return (
        f"{voice_chain}[vi];"
        f"{bg_chain}[bg];"
        f"[vi][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
    )


@lru_cache(maxsize=32)
def _background_stats(bg_path: Path, size_bytes: int, modified_ns: int, min_active: float,
                      duck: bool) -> tuple[float, bool]:
    """Chỉ giữ số đo nhỏ trong RAM khi người dùng thay đổi thanh âm lượng."""
    bg_wav, sr = read_wav(bg_path)
    # Demucs có thể để lại độ lệch DC lớn trên nền. Không tính phần này như tiếng nhạc.
    if bg_wav.size:
        bg_wav -= bg_wav.mean(dtype=np.float64)
    bg_rms = rms_db(bg_wav)
    if bg_rms < min_active and duck:
        # Nền hiện trường có tiếng động rõ từng đợt. Tránh hạ cả đoạn như tiếng phòng
        # đều đều hoặc dìm thêm khi giọng Việt vang lên.
        size = max(1, sr // 4)
        frames = bg_wav.size // size
        if frames >= 8:
            blocks = bg_wav[:frames * size].reshape(frames, size)
            levels = 10 * np.log10(blocks.var(axis=1) + 1e-12)
            quiet, active = np.percentile(levels, [10, 90])
            if active >= min_active and active - quiet >= 3:
                log.debug("Giữ tiếng môi trường (RMS %.1f dBFS, phân vị 90%% %.1f dBFS).", bg_rms, active)
                return bg_rms, True
    return bg_rms, False


def background_level(bg_path: Path, cfg: dict) -> tuple[float | None, dict]:
    """Dùng chung mức nền cho nghe thử và xuất MP4."""
    if not cfg.get("normalize_background", True):
        return None, cfg
    target_db = float(cfg.get("background_target_db", -24.0))
    min_active = float(cfg.get("background_min_active_db", -34.0))
    duck = bool(cfg.get("duck_background", True))
    st = bg_path.stat()
    bg_rms, ambient = _background_stats(bg_path.resolve(), st.st_size, st.st_mtime_ns, min_active, duck)
    gain = auto_bg_gain(bg_rms, target_db=target_db, min_active_db=min_active)
    bg_vol = float(cfg.get("background_volume", 1.0)) * gain
    if ambient:
        return bg_vol, {**cfg, "duck_background": False}
    if bg_rms < min_active and duck:
        # Video chỉ có nền phòng yếu (không có nhạc rõ): giảm nhẹ nền phòng tránh lạo xạo và bỏ ducking phập phồng
        bg_vol *= float(cfg.get("weak_background_volume", WEAK_BACKGROUND_VOLUME))
        log.debug("Nền phòng yếu (RMS=%.1f dBFS < %.1f): đặt âm lượng %.2f, bỏ ducking tránh phập phồng.",
                  bg_rms, min_active, bg_vol)
        return bg_vol, {**cfg, "duck_background": False}
    log.debug("Nhạc nền RMS=%.1f dBFS -> hệ số cân bằng %.2fx (âm lượng %.2f)", bg_rms, gain, bg_vol)
    return bg_vol, cfg


def run(work: Path, cfg: dict, mode: str, cfg_prosody: dict | None = None) -> dict[str, Path]:
    from dub import exports

    exports.recover(work)
    with tempfile.TemporaryDirectory(dir=work, prefix=".mix-") as folder:
        out = Path(folder)
        measured = _render(work, out, cfg, mode, cfg_prosody)
        loudnorm = dict(settings=_loudnorm_settings(cfg), values=measured) if measured else None
        paths = exports.publish(work, out, mode == "long_tieng" and cfg.get("export_background", True),
                                loudnorm=loudnorm)
    log.info("Xong: %s", paths[exports.VIDEO])
    return paths


def _render(work: Path, out: Path, cfg: dict, mode: str, cfg_prosody: dict | None) -> dict | None:
    from dub.tts import effective_text
    from dub.sync import validate_timeline

    meta = read_json(work / "meta.json")
    total = float(meta["duration"])
    timeline = read_json(work / "timeline.json")
    translated = read_json(work / "translated.json")
    validate_timeline(work, translated, timeline, total)
    rows = {r["id"]: r for r in translated}
    shortened = read_optional_json(work / "shortened.json", {})
    spoken = {sid: effective_text(r, shortened) for sid, r in rows.items()}
    prosody_path = work / "prosody.json"
    prosody_segs = read_json(prosody_path).get("segments") if prosody_path.exists() else None

    log.info("Ghép giọng tiếng Việt...")
    voice = build_voice_track(work, timeline, total, prosody=prosody_segs, cfg_prosody=cfg_prosody)
    write_wav(out / "vi_voice.wav", voice, VOICE_SR)

    write_subtitle_files(out, subtitle_entries(timeline, rows, spoken), rows, cfg)

    sr = int(cfg.get("sample_rate", 48000))
    bitrate = str(cfg.get("audio_bitrate", "192k"))
    inputs = ["-i", work / "video.mp4", "-i", out / "vi_voice.wav"]
    bg_vol_override: float | None = None
    eff_cfg = cfg
    if mode == "long_tieng":
        bg_path = work / "stems" / "no_vocals.wav"
        if not bg_path.exists():
            raise FileNotFoundError("Chế độ lồng tiếng cần stems/no_vocals.wav (khâu separate).")
        bg_vol_override, eff_cfg = background_level(bg_path, cfg)
        if cfg.get("export_background", True):
            tmp_bg = out / "nhac_nen.m4a"
            run_ffmpeg(["-i", bg_path, "-af", "highpass=f=20", "-c:a", "aac", "-b:a", bitrate,
                        "-ar", str(sr), tmp_bg], "xuất nhạc nền")
    else:
        bg_path = work / "audio.wav"
    inputs += ["-i", bg_path]
    measured = None
    if cfg.get("loudnorm_two_pass", True):
        measured = measure_loudnorm(out / "vi_voice.wav", target_lufs=float(cfg.get("voice_lufs", -16)))
        if measured:
            log.debug("Loudnorm 2-pass tuyến tính: input_I=%.2f LUFS, LRA=%.2f LU, offset=%.2f dB.",
                      measured["input_i"], measured["input_lra"], measured["target_offset"])
    fc = build_mix_filter(eff_cfg, mode, bg_vol_override=bg_vol_override, loudnorm_measured=measured)
    args = [*inputs]
    sub_maps = []
    if cfg.get("embed_subtitles", True) and (out / "vi.srt").stat().st_size > 0 and (out / "song_ngu.srt").stat().st_size > 0:
        args += ["-i", out / "vi.srt", "-i", out / "song_ngu.srt"]
        sub_maps = ["-map", "3:s", "-map", "4:s", "-c:s", "mov_text",
                    "-metadata:s:s:0", "language=vie", "-metadata:s:s:0", "title=Tiếng Việt",
                    "-metadata:s:s:1", "language=vie", "-metadata:s:s:1", "title=Song ngữ",
                    "-disposition:s:0", "default"]
    tmp_mp4 = out / "dubbed.mp4"
    args += [
        "-filter_complex", fc,
        "-map", "0:v:0", "-map", "[mix]", "-map", "0:a:0", *sub_maps,
        "-c:v", "copy",
        "-c:a:0", "aac", "-b:a:0", bitrate, "-ar:a:0", str(sr),
        "-c:a:1", "copy",
        "-metadata:s:a:0", "language=vie", "-metadata:s:a:0", "title=Tiếng Việt",
        "-metadata:s:a:1", "language=eng", "-metadata:s:a:1", "title=Tiếng gốc",
        "-disposition:a:0", "default", "-disposition:a:1", "0",
        "-movflags", "+faststart",
        tmp_mp4,
    ]
    duck_note = ", tự động hạ nhạc khi nói" if (mode == "long_tieng" and eff_cfg.get("duck_background", True)) else ""
    log.info("Trộn âm thanh và xuất mp4 (%s%s)...",
             "lồng tiếng giữ nhạc nền" if mode == "long_tieng" else "thuyết minh", duck_note)
    run_ffmpeg(args, "xuất mp4")
    return measured
