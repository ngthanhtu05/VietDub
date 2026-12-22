"""Công bố một bộ tệp xuất theo phiên bản. Chỉ ghi trong lúc giữ khóa dự án."""
from __future__ import annotations

import hashlib
import os
import shutil
import time
from pathlib import Path

from dub.utils import log, read_optional_json, write_json

SRT = ("vi.srt", "song_ngu.srt", "en.srt")
VIDEO = "dubbed.mp4"
MUSIC = "nhac_nen.m4a"
ALTERNATES = {VIDEO: "dubbed_new.mp4", MUSIC: "nhac_nen_new.m4a"}
VOICE = "vi_voice.wav"
MANIFEST = "export.json"
JOURNAL = "pending_export.json"


def _target(work: Path, name: str) -> Path:
    if name not in (VIDEO, MUSIC, *SRT, *ALTERNATES.values(), VOICE):
        raise ValueError("Tên tệp xuất không hợp lệ.")
    folder = work if name == VOICE else work / "out"
    path = folder / name
    if folder != work and folder.resolve() != work.resolve() / "out":
        raise ValueError("Thư mục xuất nằm ngoài dự án.")
    if folder.is_symlink() or path.is_symlink() or path.resolve().parent != folder.resolve():
        raise ValueError(f"Đường dẫn xuất không hợp lệ cho {name}.")
    return path


def record(work: Path) -> dict:
    data = read_optional_json(work / MANIFEST, {})
    if not data:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("signatures"), dict) or not isinstance(data.get("srt"), dict):
        raise ValueError("Thông tin trong export.json không hợp lệ.")
    files = data.get("files")
    if not isinstance(files, dict) or any(key not in files for key in (VIDEO, *SRT)):
        raise ValueError("Danh sách tệp trong export.json không hợp lệ.")
    for key, name in files.items():
        if key not in (VIDEO, MUSIC, *SRT) or name not in (key, ALTERNATES.get(key, key)):
            raise ValueError("Đường dẫn trong export.json không hợp lệ.")
    return data


def outputs(work: Path, background: bool) -> list[Path]:
    files = record(work).get("files", {})
    keys = [VIDEO, *SRT] + ([MUSIC] if background else [])
    return [_target(work, files.get(key, key)) for key in keys]


def video_path(work: Path) -> Path:
    return _target(work, record(work).get("files", {}).get(VIDEO, VIDEO))


def commit_media(tmp_path: Path, final_path: Path, replace=None) -> Path:
    """Nếu trình phát khóa đích, chỉ dùng đúng tên dự phòng đã quy định."""
    move = replace or os.replace
    try:
        move(tmp_path, final_path)
        return final_path
    except PermissionError:
        alt = final_path.with_name(ALTERNATES[final_path.name])
        move(tmp_path, alt)
        log.warning("Không thể thay %s. Đã lưu bản mới tại %s.", final_path.name, alt)
        return alt


def _signature(path: Path) -> list[int]:
    st = path.stat()
    return [st.st_size, st.st_mtime_ns]


def _srt_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current(work: Path, paths: list[Path]) -> bool:
    data = record(work)
    if not data:
        return True  # Các bản cũ vẫn phải qua đối chiếu stages.json và timeline.
    if (work / JOURNAL).exists() or {p.name for p in paths} != set(data["files"].values()):
        return False
    return all(p.is_file() and _signature(p) == data["signatures"].get(p.name) and
               (p.name not in SRT or _srt_hash(p) == data["srt"].get(p.name)) for p in paths)


def voice_current(work: Path) -> bool:
    voice = work / VOICE
    if not voice.is_file() or (work / JOURNAL).exists():
        return False
    data = record(work)
    return (not data or _signature(voice) == data["signatures"].get(VOICE)) and (
        not (work / "timeline.json").is_file() or voice.stat().st_mtime_ns >= (work / "timeline.json").stat().st_mtime_ns)


def recover(work: Path) -> None:
    """Khôi phục khi lỗi hoặc dừng cưỡng bức giữa các lần thay tệp."""
    journal = work / JOURNAL
    pending = read_optional_json(journal, None)
    if pending is None:
        return
    generation = pending["generation"]
    if type(generation) is not int:
        raise ValueError("Mã phiên bản xuất không hợp lệ.")
    backup = work / f".export-{generation}"
    if backup.is_symlink() or backup.resolve().parent != work.resolve():
        raise ValueError("Đường dẫn phục hồi bản xuất không hợp lệ.")
    committed = record(work).get("generation") == generation
    for name, old in pending["previous"].items():
        target = _target(work, name)
        saved = backup / name
        if not committed:
            if old and saved.is_file():
                if not target.exists() or not target.samefile(saved):
                    saved.replace(target)
            elif not old:
                target.unlink(missing_ok=True)
        saved.unlink(missing_ok=True)
    journal.unlink()
    if backup.is_dir():
        backup.rmdir()
    if not committed:
        log.warning("Đã phục hồi bản xuất trước lần trộn bị gián đoạn.")


def publish(work: Path, incoming: Path, background: bool, *, loudnorm: dict | None = None) -> dict:
    """Thay tệp nguyên tử, giữ bản trước tới khi đã ghi xong export.json."""
    recover(work)
    keys = [*SRT, VOICE] + ([MUSIC] if background else []) + [VIDEO]
    for key in keys:
        _target(work, key)
        if not (incoming / key).is_file() or ((incoming / key).stat().st_size == 0 and key not in SRT):
            raise ValueError(f"Chưa xuất được {key}.")
    (work / "out").mkdir(exist_ok=True)
    generation = time.time_ns()
    previous = record(work)
    hashes = {key: _srt_hash(incoming / key) for key in SRT}
    for key in SRT:
        path = work / "out" / key
        if path.is_file() and _srt_hash(path) not in (previous.get("srt", {}).get(key), hashes[key]):
            folder = work / "backups" / f"subtitles-{generation}"
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, folder / key)
            log.warning("Đã sao lưu phụ đề đã sửa hoặc chưa rõ phiên bản tại %s.", folder / key)

    backup = work / f".export-{generation}"
    backup.mkdir()
    journal = work / JOURNAL
    saved = {}
    files = {}

    def install(src: Path, dst: Path) -> None:
        name = dst.name
        target = _target(work, name)
        if target.exists():
            try:
                os.link(target, backup / name)
            except OSError:
                shutil.copy2(target, backup / name)
        saved[name] = target.exists()
        write_json(journal, {"generation": generation, "previous": saved})
        os.replace(src, target)

    try:
        for key in keys:
            dst = _target(work, key)
            if key in ALTERNATES:
                dst = commit_media(incoming / key, dst, install)
            else:
                install(incoming / key, dst)
            if key != VOICE:
                files[key] = dst.name
        data = {"generation": generation, "files": files, "srt": hashes,
                "signatures": {n: _signature(_target(work, n)) for n in (*files.values(), VOICE)}}
        if loudnorm is not None:
            data["loudnorm"] = loudnorm
        write_json(work / MANIFEST, data)
    finally:
        recover(work)
    return {key: _target(work, name) for key, name in files.items()}
