"""Khâu 7 — ghép giọng Việt theo trục thời gian, trộn với âm thanh gốc và xuất mp4 + phụ đề."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from dub.subtitles import write_srt
from dub.utils import decode_audio, log, read_json, read_wav, rms_db, run_ffmpeg, write_wav

VOICE_SR = 24000


def build_voice_track(work: Path, timeline: list[dict], total: float, sr: int = VOICE_SR,
                      clip_db: float = -20.0, prosody: dict | None = None,
                      cfg_prosody: dict | None = None) -> np.ndarray:
    """Đặt từng câu vào đúng thời điểm; cân âm lượng theo ngữ điệu gốc (GĐ 7) và fade mượt 8ms ở hai mép."""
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
        wav = (wav * float(np.clip(gain, 0.20, 4.5))).astype(np.float32)
        nf = min(fade_n, wav.size // 4)
        if nf > 1:
            ramp = np.linspace(0.0, 1.0, nf, dtype=np.float32)
            wav[:nf] *= ramp
            wav[-nf:] *= ramp[::-1]
        i = int(round(t["start"] * sr))
        if i >= track.size:
            continue
        seg = wav[: track.size - i]
        track[i: i + seg.size] += seg
    return np.clip(track, -1.0, 1.0)


def subtitle_entries(timeline: list[dict], rows: dict, spoken: dict) -> list[tuple[float, float, str, str]]:
    """(start, end, vi, en) theo thời điểm câu tiếng Việt được đọc."""
    items = [t for t in timeline if t.get("file")]
    out = []
    for k, t in enumerate(items):
        start = t["start"]
        end = max(start + t["duration"], t["orig_end"])
        if k + 1 < len(items):
            end = min(end, items[k + 1]["start"] - 0.05)
        end = max(end, start + t["duration"] * 0.8)
        out.append((start, end, spoken.get(t["id"], rows[t["id"]]["vi"]), rows[t["id"]]["en"]))
    return out


def auto_bg_gain(bg_rms_db: float, target_db: float = -24.0, min_active_db: float = -34.0) -> float:
    """Hệ số cân bằng nhạc nền tương đối: hạ nhạc quá to, không khuếch đại nhiễu/nền phòng yếu (< -34 dBFS)."""
    if bg_rms_db < min_active_db:
        return 1.0
    gain = 10.0 ** ((target_db - bg_rms_db) / 20.0)
    return float(np.clip(gain, 0.35, 1.5))


def build_mix_filter(cfg: dict, mode: str, bg_vol_override: float | None = None) -> str:
    """Tạo chuỗi filter_complex trộn giọng Việt (stereo, highpass 75Hz, loudnorm) và nhạc nền (có auto-ducking)."""
    sr = int(cfg.get("sample_rate", 48000))
    lufs = float(cfg.get("voice_lufs", -16))
    if mode == "long_tieng":
        bg_vol = float(bg_vol_override if bg_vol_override is not None else cfg.get("background_volume", 1.0))
        duck = bool(cfg.get("duck_background", True))
    else:
        bg_vol = float(bg_vol_override if bg_vol_override is not None else cfg.get("original_volume", 0.12))
        duck = False

    voice_chain = f"[1:a]highpass=f=75,loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample={sr},aformat=channel_layouts=stereo"
    if duck:
        threshold = float(cfg.get("duck_threshold", 0.02))
        ratio = float(cfg.get("duck_ratio", 4.0))
        attack = float(cfg.get("duck_attack", 40))
        release = float(cfg.get("duck_release", 350))
        return (
            f"{voice_chain},asplit=2[vi][vi_sc];"
            f"[2:a]aresample={sr},aformat=channel_layouts=stereo,volume={bg_vol:.4f}[bg_raw];"
            f"[bg_raw][vi_sc]sidechaincompress=threshold={threshold}:ratio={ratio}:attack={attack}:release={release}:makeup=1[bg];"
            f"[vi][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
        )
    return (
        f"{voice_chain}[vi];"
        f"[2:a]aresample={sr},aformat=channel_layouts=stereo,volume={bg_vol:.4f}[bg];"
        f"[vi][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
    )


def _commit_mp4(tmp_path: Path, final_path: Path) -> Path:
    """Đổi tên file tạm sang dubbed.mp4; nếu file đích đang mở ở trình phát video thì lưu sang dubbed_new.mp4."""
    try:
        os.replace(tmp_path, final_path)
        return final_path
    except PermissionError:
        alt = final_path.with_name(final_path.stem + "_new" + final_path.suffix)
        os.replace(tmp_path, alt)
        log.warning(
            "File %s đang được mở ở trình phát video nên không ghi đè được; đã lưu bản mới tại %s. "
            "Hãy đóng trình phát rồi đổi tên hoặc chạy lại.",
            final_path.name, alt,
        )
        return alt


def run(work: Path, cfg: dict, mode: str, cfg_prosody: dict | None = None) -> None:
    from dub.tts import effective_text

    meta = read_json(work / "meta.json")
    total = float(meta["duration"])
    timeline = read_json(work / "timeline.json")
    rows = {r["id"]: r for r in read_json(work / "translated.json")}
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    spoken = {sid: effective_text(r, shortened) for sid, r in rows.items()}
    prosody_path = work / "prosody.json"
    prosody_segs = read_json(prosody_path).get("segments") if prosody_path.exists() else None
    out = work / "out"
    out.mkdir(exist_ok=True)

    log.info("Ghép giọng tiếng Việt...")
    voice = build_voice_track(work, timeline, total, prosody=prosody_segs, cfg_prosody=cfg_prosody)
    write_wav(work / "vi_voice.wav", voice, VOICE_SR)

    subs = subtitle_entries(timeline, rows, spoken)
    write_srt(out / "vi.srt", [(s, e, vi) for s, e, vi, _ in subs])
    write_srt(out / "song_ngu.srt", [(s, e, f"{vi}\n{en}") for s, e, vi, en in subs])
    write_srt(out / "en.srt", [(r["start"], r["end"], r["en"]) for r in sorted(rows.values(), key=lambda r: r["start"])])

    sr = int(cfg.get("sample_rate", 48000))
    bitrate = str(cfg.get("audio_bitrate", "192k"))
    inputs = ["-i", work / "video.mp4", "-i", work / "vi_voice.wav"]
    bg_vol_override: float | None = None
    eff_cfg = cfg
    if mode == "long_tieng":
        bg_path = work / "stems" / "no_vocals.wav"
        if not bg_path.exists():
            raise FileNotFoundError("Chế độ lồng tiếng cần stems/no_vocals.wav (khâu separate).")
        if cfg.get("normalize_background", True):
            bg_wav, _ = read_wav(bg_path)
            bg_rms = rms_db(bg_wav)
            target_db = float(cfg.get("background_target_db", -24.0))
            min_active = float(cfg.get("background_min_active_db", -34.0))
            gain = auto_bg_gain(bg_rms, target_db=target_db, min_active_db=min_active)
            bg_vol_override = float(cfg.get("background_volume", 1.0)) * gain
            if bg_rms < min_active and cfg.get("duck_background", True):
                # Video chỉ có nền phòng yếu (không có nhạc rõ): giảm nhẹ nền phòng tránh lạo xạo và bỏ ducking phập phồng
                weak_vol = float(cfg.get("weak_background_volume", 1.0))
                bg_vol_override = bg_vol_override * weak_vol
                eff_cfg = {**cfg, "duck_background": False}
                log.debug("Nền phòng yếu (RMS=%.1f dBFS < %.1f): đặt âm lượng %.2f, bỏ ducking tránh phập phồng.",
                          bg_rms, min_active, bg_vol_override)
            else:
                log.debug("Nhạc nền RMS=%.1f dBFS -> hệ số cân bằng %.2fx (âm lượng %.2f)", bg_rms, gain, bg_vol_override)
        if cfg.get("export_background", True):
            tmp_bg = out / "nhac_nen.tmp.m4a"
            run_ffmpeg(["-i", bg_path, "-c:a", "aac", "-b:a", bitrate, "-ar", str(sr), tmp_bg], "xuất nhạc nền")
            _commit_mp4(tmp_bg, out / "nhac_nen.m4a")
    else:
        bg_path = work / "audio.wav"
    inputs += ["-i", bg_path]
    fc = build_mix_filter(eff_cfg, mode, bg_vol_override=bg_vol_override)
    args = [*inputs]
    sub_maps = []
    if cfg.get("embed_subtitles", True):
        args += ["-i", out / "vi.srt", "-i", out / "song_ngu.srt"]
        sub_maps = ["-map", "3:s", "-map", "4:s", "-c:s", "mov_text",
                    "-metadata:s:s:0", "language=vie", "-metadata:s:s:0", "title=Tiếng Việt",
                    "-metadata:s:s:1", "language=vie", "-metadata:s:s:1", "title=Song ngữ",
                    "-disposition:s:0", "default"]
    tmp_mp4 = out / "dubbed.tmp.mp4"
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
    final_mp4 = _commit_mp4(tmp_mp4, out / "dubbed.mp4")
    log.info("Xong: %s", final_mp4)
