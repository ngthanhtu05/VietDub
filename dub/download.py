"""Khâu 1 — tải video, audio và phụ đề tiếng Anh do người làm (nếu có)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from dub.utils import atomic_output, ffmpeg_exe, log, media_duration, run_ffmpeg, write_json

YT_ID = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})")


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    return s[:60] or "video"


def is_local(source: str) -> bool:
    return Path(source).expanduser().is_file()


def video_id(source: str) -> str:
    """Tên thư mục làm việc cho một nguồn (link YouTube hoặc file trên máy)."""
    if is_local(source):
        return slug(Path(source).stem)
    m = YT_ID.search(source)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", source):
        return source
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(source, download=False)
    return slug(info["id"])


def _download_youtube(source: str, work: Path, cfg: dict) -> dict:
    import yt_dlp

    opts = {
        "format": cfg.get("format") or "bv*+ba/b",
        "outtmpl": {"default": str(work / "video.%(ext)s")},
        "merge_output_format": "mp4",
        "writesubtitles": bool(cfg.get("subtitles", True)),
        "writeautomaticsub": False,
        "subtitleslangs": ["en", "en-US", "en-GB", "en-CA", "en-AU"],
        "subtitlesformat": "vtt",
        "ffmpeg_location": ffmpeg_exe(),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": False,
        "retries": 5,
    }
    if cfg.get("cookies_from_browser"):
        opts["cookiesfrombrowser"] = (cfg["cookies_from_browser"],)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(source, download=True)
    video = next((p for p in work.glob("video.*") if p.suffix.lower() in (".mp4", ".mkv", ".webm")), None)
    if video is None:
        raise RuntimeError("yt-dlp không tạo ra file video")
    if video.suffix.lower() != ".mp4":  # hiếm: không có định dạng mp4
        try:
            run_ffmpeg(["-i", video, "-c", "copy", work / "video.mp4"], "đổi sang mp4")
        except RuntimeError:
            log.info("Không chép thẳng %s sang mp4, mã hóa lại...", video.name)
            run_ffmpeg(["-i", video, "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
                        "-c:a", "aac", "-b:a", "192k", work / "video.mp4"], "mã hóa lại sang mp4")
        video.unlink()
    subs = sorted(work.glob("video.*.vtt"))
    subs_file = None
    if subs:
        subs_file = "subs_en.vtt"
        shutil.move(str(subs[0]), work / subs_file)
        for extra in subs[1:]:
            extra.unlink()
    return {
        "id": info.get("id"),
        "title": info.get("title") or "",
        "channel": info.get("channel") or info.get("uploader") or "",
        "url": info.get("webpage_url") or source,
        "description": (info.get("description") or "")[:2000],
        "human_subtitles": subs_file,
    }


def _import_local(source: str, work: Path) -> dict:
    src = Path(source).expanduser().resolve()
    dst = work / "video.mp4"
    try:
        run_ffmpeg(["-i", src, "-map", "0:v:0?", "-map", "0:a:0", "-c", "copy", "-movflags", "+faststart", dst],
                   "chép video")
    except RuntimeError:
        log.info("Không chép thẳng được sang mp4, mã hóa lại video (chậm hơn)...")
        run_ffmpeg(["-i", src, "-map", "0:v:0?", "-map", "0:a:0", "-c:v", "libx264", "-crf", "20",
                    "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", dst], "mã hóa lại video")
    return {"id": src.stem, "title": src.stem, "channel": "", "url": str(src), "description": "",
            "human_subtitles": None}


def run(source: str, work: Path, cfg: dict) -> None:
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("video.*"):
        old.unlink()
    (work / "subs_en.vtt").unlink(missing_ok=True)
    if is_local(source):
        log.info("Dùng file trên máy: %s", source)
        meta = _import_local(source, work)
    else:
        log.info("Tải từ YouTube: %s", source)
        meta = _download_youtube(source, work, cfg)
    log.info("Tách audio...")
    with atomic_output(work / "audio.wav") as audio:
        run_ffmpeg(["-i", work / "video.mp4", "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le",
                    audio], "tách audio")
    meta["duration"] = media_duration(work / "audio.wav")
    write_json(work / "meta.json", meta)
    log.info("Đã tải: %s (%.0f giây)%s", meta["title"], meta["duration"],
             ", có phụ đề tiếng Anh do người làm" if meta.get("human_subtitles") else "")
