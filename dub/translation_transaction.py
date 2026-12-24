"""Ghi đồng bộ bản dịch và dữ liệu biên tập dưới khóa dự án, kể cả khi bị ngắt."""
from __future__ import annotations

import shutil
import time
from contextlib import contextmanager
from contextvars import ContextVar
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
_PROMPT_FILES = tuple(name for name in _FILES if name not in ("manual/partial_reply.txt", "manual/qc_fix_reply.txt"))
_SOURCE_FILES = _PROMPT_FILES + (
    "sentences.json", "sentences.prev.json", "manual/source_edit.json",
    "manual/source_review.json",
)
_GROUPS = {"import": _FILES, "edit": _EDIT_FILES, "prompt": _PROMPT_FILES, "source": _SOURCE_FILES,
           "source_web": _SOURCE_FILES + ("manual/source_reply.txt",)}
_active = ContextVar("vietdub_translation_transaction", default=None)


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
    group = state.get("group", "edit" if state.get("edit_only") is True else "import")
    if (type(key) is not int or not isinstance(previous, dict) or not isinstance(group, str)
            or group not in _GROUPS or set(previous) != set(_GROUPS[group])):
        raise ValueError("Thông tin phục hồi phiên nhập dịch không hợp lệ.")
    backup = _path(work, f".translation-{key}")
    if not backup.is_dir():
        raise ValueError("Không tìm thấy bản sao để phục hồi phiên nhập dịch.")
    for name, stamp in previous.items():
        target = _path(work, name)
        saved = _path(backup, name)
        # Tạo prompt chỉ có thể tạo reply.txt trống. Người dùng có thể đã tự dán
        # câu trả lời sau khi ứng dụng bị ngắt, trước lần mở lại dưới khóa.
        if name == "manual/reply.txt" and group != "import" and (
                stamp is not None or (target.is_file() and target.stat().st_size)):
            continue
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
def writing(work: Path, *, edit_only: bool = False, group: str = "import"):
    """Lưu bản cũ trước lần ghi đầu tiên. Xóa nhật ký là bước xác nhận cuối cùng."""
    journal = _path(work, JOURNAL)
    if edit_only:
        group = "edit"
    files = _GROUPS[group]
    outer = _active.get()
    if outer and outer[0] == journal.resolve():
        # Khi tính lại prompt, sync_manual có thể cần đồng bộ cả bản dịch.
        # Dùng cùng bản sao và mã lịch sử, chỉ lượt ngoài được xác nhận ghi.
        if not set(files).issubset(outer[1]):
            raise ValueError("Lần lưu đang mở không bao gồm các tệp cần sửa.")
        yield outer[2]
        return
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
        for name in files:
            path = _path(work, name)
            previous[name] = path.stat().st_mtime_ns if path.exists() else None
            if path.exists():
                saved = backup / name
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, saved)
        write_json(journal, {"key": key, "previous": previous, "edit_only": edit_only, "group": group})
        token = _active.set((journal.resolve(), files, key))
        try:
            yield key
        finally:
            _active.reset(token)
        journal.unlink()
    except BaseException:
        recover(work)
        raise
    finally:
        if not journal.exists():
            shutil.rmtree(backup, ignore_errors=True)
