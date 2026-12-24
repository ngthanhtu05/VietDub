"""Khâu 1 — tải video, audio và phụ đề tiếng Anh do người làm (nếu có)."""

from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from dub.utils import (
    ffmpeg_exe,
    file_stamp,
    log,
    media_duration,
    read_json,
    read_optional_json,
    require_json_type,
    run_ffmpeg,
    write_json,
)

YT_ID = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})")
YT_CODE = re.compile(r"[A-Za-z0-9_-]{11}")
_YT_ALIAS = re.compile(r"yt_([-_][A-Za-z0-9_-]{10})")


def _youtube_project_id(vid: str) -> str:
    """Giữ nguyên ID trên YouTube, tránh tiền tố thư mục nội bộ và cờ CLI."""
    if not YT_CODE.fullmatch(vid):
        return slug(vid)
    return "yt_" + vid if vid.startswith(("_", "-")) else vid


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_-")[:60]
    if not s:
        return "video"
    return f"v_{s}" if len(s) < 2 else s


def is_local(source: str) -> bool:
    return Path(source).expanduser().is_file()


def local_signature(source: str) -> list[int]:
    return file_stamp(Path(source).expanduser())


def local_origin(meta: dict) -> Path | None:
    # meta cũ lưu đường dẫn tuyệt đối ngay cả khi tệp bên ngoài không còn.
    require_json_type(meta, dict, "meta.json không hợp lệ.")
    url = str(meta.get("url") or "")
    return Path(url) if Path(url).is_absolute() else None


def check_source(source: str, work: Path) -> None:
    """Tên thư mục chỉ để tra cứu. Chỉ mã dự án được phép mở bản sao đã tách khỏi nguồn."""
    meta = read_optional_json(work / "meta.json", {})
    origin = local_origin(meta)
    if source == work.name and not is_local(source):
        return
    has_data = any((work / p).exists() for p in
                   ("video.mp4", "audio.wav", "meta.json", "sentences.json", "translated.json", "stages.json"))
    if is_local(source):
        if origin is not None and origin.resolve() == Path(source).expanduser().resolve():
            if meta.get("local_signature") == local_signature(source):
                return
            reason = ("Tệp đã thay đổi" if "local_signature" in meta
                      else "Dự án cũ chưa có thông tin để xác minh tệp")
        elif has_data:
            reason = "Tệp trùng mã với một dự án khác"
        else:
            return
    elif origin:
        reason = "Liên kết trùng mã với một dự án từ tệp trên máy"
    elif has_data and not meta.get("url") and meta.get("id") != work.name:
        reason = "Dự án cũ chưa có thông tin để xác minh liên kết"
    elif (match := YT_ID.search(source)) and meta.get("id") and meta["id"] != match[1]:
        reason = "Liên kết khác với video đã nhập"
    else:
        return
    raise ValueError(f"{reason}. Dùng mã {work.name} để mở bản đã nhập hoặc đổi tên tệp "
                     "để tạo dự án riêng. Chưa thay dữ liệu dự án.")


def video_id(source: str) -> str:
    """Tên thư mục làm việc cho một nguồn (link YouTube hoặc file trên máy)."""
    if is_local(source):
        return slug(Path(source).stem)
    m = YT_ID.search(source)
    if m:
        return _youtube_project_id(m[1])
    if YT_CODE.fullmatch(source):
        return _youtube_project_id(source)
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(source, download=False)
    return _youtube_project_id(str(info["id"]))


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
        run_ffmpeg(["-i", src, "-map", "0:V:0", "-map", "0:a:0", "-c", "copy", "-movflags", "+faststart", dst],
                   "chép video")
    except RuntimeError:
        log.info("Không chép thẳng được sang mp4, mã hóa lại video (chậm hơn)...")
        run_ffmpeg(["-i", src, "-map", "0:V:0", "-map", "0:a:0", "-c:v", "libx264", "-crf", "20",
                    "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", dst], "mã hóa lại video")
    return {"id": src.stem, "title": src.stem, "channel": "", "url": str(src), "description": "",
            "human_subtitles": None}


MEDIA_FILES = ("video.mp4", "audio.wav", "subs_en.vtt", "meta.json")
PENDING_IMPORT = ".import-backup/pending.json"


def recover_import(work: Path) -> None:
    """Chạy dưới khóa ghi. Có thể tiếp tục phục hồi sau khi tiến trình bị dừng cưỡng bức."""
    journal = work / PENDING_IMPORT
    if not journal.is_file():
        return
    existing = read_json(journal)
    if not isinstance(existing, list) or any(name not in MEDIA_FILES for name in existing):
        raise ValueError(f"Không thể phục hồi bản nhập, cần kiểm tra {journal}.")
    for name in MEDIA_FILES:
        old = journal.parent / name
        if old.exists():
            old.replace(work / name)
        elif name not in existing:
            (work / name).unlink(missing_ok=True)
    journal.unlink()
    journal.parent.rmdir()
    log.warning("Đã phục hồi dữ liệu trước lần nhập bị gián đoạn.")


def _publish(work: Path, incoming: Path) -> None:
    journal = work / PENDING_IMPORT
    journal.parent.mkdir(exist_ok=True)
    if any(journal.parent.iterdir()):
        raise ValueError(f"Cần kiểm tra bản nhập dang dở tại {journal.parent}.")
    existing = [name for name in MEDIA_FILES if (work / name).exists()]
    write_json(journal, existing)
    try:
        for name in MEDIA_FILES:
            if name in existing:
                (work / name).replace(journal.parent / name)
            if (incoming / name).exists():
                (incoming / name).replace(work / name)
        # Chuyển cả bản cũ và nhật ký sang vùng tạm trong một lần đổi tên.
        journal.parent.rename(incoming / "previous")
    except BaseException:
        recover_import(work)
        raise


def run(source: str, work: Path, cfg: dict) -> None:
    """Nhập nguồn dưới khóa dự án. Kiểm tra lại ngay trước khi đọc tệp cục bộ."""
    work.mkdir(parents=True, exist_ok=True)
    check_source(source, work)
    with tempfile.TemporaryDirectory(dir=work, prefix=".import-", ignore_cleanup_errors=True) as folder:
        incoming = Path(folder)
        local = is_local(source)
        if local:
            log.info("Dùng tệp trên máy: %s", source)
            signature = local_signature(source)
            meta = _import_local(source, incoming)
            meta["local_signature"] = signature
        else:
            # Khi tải lại bằng mã Studio, yt-dlp cần ID gốc, kể cả dấu đầu tiên.
            alias = _YT_ALIAS.fullmatch(work.name)
            if alias and source in (work.name, alias[1]):
                source = f"https://youtu.be/{alias[1]}"
            log.info("Tải từ YouTube: %s", source)
            meta = _download_youtube(source, incoming, cfg)
            vid = str(meta.get("id") or "")
            if (alias and vid != alias[1]) or (vid and _youtube_project_id(vid) != work.name):
                raise ValueError("Mã video tải về không trùng dự án. Đã giữ nguyên bản trước.")
        video = incoming / "video.mp4"
        audio = incoming / "audio.wav"
        run_ffmpeg(["-abort_on", "empty_output", "-i", video, "-map", "0:V:0",
                    "-frames:v", "1", "-f", "null", "-"], "kiểm tra hình ảnh")
        run_ffmpeg(["-i", video, "-map", "0:a:0", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le",
                    audio], "tách âm thanh")
        meta["duration"] = media_duration(audio)
        if not math.isfinite(meta["duration"]) or meta["duration"] <= 0:
            raise ValueError("Thời lượng âm thanh không hợp lệ.")
        if local and local_signature(source) != signature:
            raise ValueError("Tệp nguồn đã thay đổi khi đang nhập. Hãy thử lại.")
        write_json(incoming / "meta.json", meta)
        _publish(work, incoming)
    log.info("Đã tải: %s (%.0f giây)%s", meta["title"], meta["duration"],
             ", có phụ đề tiếng Anh do người làm" if meta.get("human_subtitles") else "")
