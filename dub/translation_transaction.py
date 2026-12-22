"""Ghi đồng bộ bản dịch và dữ liệu biên tập dưới khóa dự án, kể cả khi bị ngắt."""
from __future__ import annotations

import shutil
import time
from contextlib import contextmanager
from pathlib import Path

from dub.utils import read_json, write_json

JOURNAL = "pending_translation_import.json"
_EDIT_FILES = (
    "translated.json", "translated.prev.json", "shortened.json", "phonemes.json",
    "pending_render.json", "tts/legacy_ipa.json", "out/vi_nhap.srt", "terms_audit.json",
)
_FILES = _EDIT_FILES + (
    "manual/translation_pending.json", "manual/source.json", "manual/imported.json",
    "manual/prompt.txt", "manual/reply.txt", "manual/partial_reply.txt", "manual/missing.txt",
    "manual/qc_fix_reply.txt", "anchors.json", "timing_plan.json",
)


def _path(work: Path, name: str) -> Path:
    path = work / name
    if path.resolve() != work.resolve() / name:
        raise ValueError(f"Đường dẫn nhập dịch không hợp lệ cho {name}.")
    return path


def recover(work: Path) -> None:
    """Hoàn lại bản cũ trước lần ghi tiếp theo. Có thể chạy lại nếu phục hồi bị ngắt."""
    journal = _path(work, JOURNAL)
    if not journal.is_file():
        return
    state = read_json(journal)
    key, previous = state["key"], state["previous"]
    # Nhật ký trước khi có chế độ biên tập luôn sao lưu đủ bộ tệp nhập dịch.
    files = _EDIT_FILES if state.get("edit_only") is True else _FILES
    if type(key) is not int or not isinstance(previous, dict) or set(previous) != set(files):
        raise ValueError("Thông tin phục hồi phiên nhập dịch không hợp lệ.")
    backup = _path(work, f".translation-{key}")
    if not backup.is_dir():
        raise ValueError("Không tìm thấy bản sao để phục hồi phiên nhập dịch.")
    for name, stamp in previous.items():
        target = _path(work, name)
        saved = _path(backup, name)
        if stamp is None:
            target.unlink(missing_ok=True)
        elif saved.is_file():
            # Thay trực tiếp để vẫn phục hồi được khi ổ đĩa đầy.
            if (target.is_file() and target.stat().st_mtime_ns == stamp
                    and target.read_bytes() == saved.read_bytes()):
                continue
            saved.replace(target)
        elif not target.is_file() or target.stat().st_mtime_ns != stamp:
            raise ValueError(f"Thiếu tệp phục hồi nhập dịch {name}.")
    _path(work, f"backups/edits/{key}.json").unlink(missing_ok=True)
    journal.unlink()
    shutil.rmtree(backup, ignore_errors=True)


@contextmanager
def writing(work: Path, *, edit_only: bool = False):
    """Lưu bản cũ trước lần ghi đầu tiên. Xóa nhật ký là bước xác nhận cuối cùng."""
    journal = _path(work, JOURNAL)
    if journal.exists():
        raise ValueError("Cần phục hồi lần nhập dịch trước khi ghi.")
    key = time.time_ns()
    if _path(work, f"backups/edits/{key}.json").exists():
        raise ValueError("Trùng mã lịch sử biên tập. Hãy nhập lại.")
    backup = _path(work, f".translation-{key}")
    backup.mkdir()
    try:
        previous = {}
        # Lưu lời hoặc IPA không được hoàn tác phần người dùng tự dán vào manual/.
        for name in (_EDIT_FILES if edit_only else _FILES):
            path = _path(work, name)
            previous[name] = path.stat().st_mtime_ns if path.exists() else None
            if path.exists():
                saved = backup / name
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, saved)
        write_json(journal, {"key": key, "previous": previous, "edit_only": edit_only})
        yield key
        journal.unlink()
    except BaseException:
        recover(work)
        raise
    finally:
        if not journal.exists():
            shutil.rmtree(backup, ignore_errors=True)
