"""Phần dịch lượt ② đang chờ. Không sửa bản dịch hay IPA chính khi còn thiếu câu."""
from __future__ import annotations

import time
from pathlib import Path

from dub.sync import digest
from dub.utils import read_json, read_optional_json, write_json

PENDING = "manual/translation_pending.json"
HISTORY = "backups/translations"


def _folder(work: Path) -> Path:
    folder = work / HISTORY
    if folder.resolve() != work.resolve() / HISTORY:
        raise ValueError("Thư mục sao lưu phần dịch không hợp lệ.")
    return folder


def archive(work: Path) -> None:
    """Sao lưu trước khi thay phiên. Tệp riêng để việc hủy có thể hoàn tác."""
    saved = read_optional_json(work / PENDING, {})
    if not saved:
        return
    versions = history(work)
    if versions and snapshot(work, versions[0]).get("pending") == saved:
        return
    rows = read_optional_json(work / "sentences.json", [])
    if digest(rows) != saved["source_id"]:
        rows = []
    write_json(_folder(work) / f"{time.time_ns()}.json", {"pending": saved, "source_rows": rows})


def before_source_change(work: Path, rows: list[dict]) -> None:
    saved = read_optional_json(work / PENDING, {})
    if saved and saved["source_id"] != digest(rows):
        archive(work)


def history(work: Path) -> list[str]:
    return sorted((p.stem for p in _folder(work).glob("*.json")
                   if p.stem.isdecimal() and p.is_file() and not p.is_symlink()), reverse=True)


def snapshot(work: Path, key: str) -> dict:
    if key not in history(work):
        raise ValueError("Không tìm thấy bản sao phần dịch đã chọn.")
    return read_json(_folder(work) / f"{key}.json")


def as_reply(saved: dict) -> dict:
    rows = []
    for sid in saved["ids"]:
        key = str(sid)
        if key in saved["vi"]:
            row = {"id": sid, "vi": saved["vi"][key]}
            if key in saved.get("delivery", {}):
                row["delivery"] = saved["delivery"][key]
            rows.append(row)
    return {"source_id": saved["source_id"], "phonemes": saved.get("phonemes", {}), "sentences": rows}


def recoverable(data: dict, rows: list[dict], ids: list[int]) -> dict:
    """Chỉ phục hồi khi người dùng chọn. Khác nguồn cần khớp cả ID, chữ và mốc."""
    saved = data["pending"]
    reply = as_reply(saved)
    same = saved["source_id"] == digest(rows)
    old = {r["id"]: (r["text"], r["start"], r["end"]) for r in data["source_rows"]}
    allowed = set(ids)
    if not same:
        allowed &= {r["id"] for r in rows if old.get(r["id"]) == (r["text"], r["start"], r["end"])}
    reply["sentences"] = [r for r in reply["sentences"] if r["id"] in allowed]
    if not same or len(reply["sentences"]) != len(saved["vi"]):
        reply["phonemes"] = {}
    reply["source_id"] = digest(rows)
    return reply


def replace(work: Path, source_id: str, ids: list[int], reply=None) -> None:
    """Chỉ ghi dữ liệu chờ. Không công bố bản dịch hoặc IPA từ thao tác phục hồi."""
    if reply is None:
        archive(work)
        (work / PENDING).unlink(missing_ok=True)
        return
    if not reply.sentences or not set(reply.sentences) < set(ids):
        raise ValueError("Chỉ lưu các ID đang cần dịch và để lại ít nhất một câu cho lần nhập cuối.")
    part = digest([reply.sentences, reply.delivery, reply.phonemes])
    data = {"source_id": source_id, "ids": ids, "versioned": True, "parts": [part],
            "vi": {str(i): text for i, text in reply.sentences.items()},
            "delivery": reply.delivery, "phonemes": reply.phonemes}
    archive(work)
    write_json(work / PENDING, data)


def pending(work: Path, source_id: str, ids: list[int]) -> dict:
    saved = read_optional_json(work / PENDING, {})
    if saved.get("source_id") != source_id or saved.get("ids") != ids:
        return {}
    if not isinstance(saved.get("vi"), dict) or set(saved["vi"]) - set(map(str, ids)):
        raise ValueError("ID trong translation_pending.json không thuộc phiên bản hiện tại.")
    return saved


def remaining(saved: dict) -> list[int]:
    return [i for i in saved["ids"] if str(i) not in saved["vi"]]


def collect(work: Path, source_id: str, ids: list[int], reply, *, current: bool) -> tuple[dict, list[int]]:
    """Ghép theo ID, cho phép gửi lại phần giống hệt. Cả khối bị từ chối nếu có xung đột."""
    saved = pending(work, source_id, ids)
    if not saved and (work / PENDING).exists():
        # Kể cả nguồn sửa bên ngoài Studio, không ghi đè phần cũ khi chưa sao lưu.
        archive(work)
    versioned = any(isinstance(b, dict) and "source_id" in b for b in reply.blocks)
    if saved.get("versioned") and not versioned:
        raise ValueError("Phần tiếp theo cần source_id của lượt ② đang chờ.")
    if versioned and reply.conflicts:
        raise ValueError("Xung đột giữa các khối JSON ở " + ", ".join(sorted(reply.conflicts)) + ".")
    # Dự án cũ cho phép thay toàn bộ phản hồi không có mã bằng bản đầy đủ.
    if (saved and set(reply.sentences) == set(ids) and not saved.get("versioned")
            and not versioned):
        return {}, []
    if not saved and set(reply.sentences) == set(ids):
        return {}, []

    part = digest([reply.sentences, reply.delivery, reply.phonemes])
    if current and not saved:
        last = read_optional_json(work / "manual/imported.json", {})
        if last.get("source") == source_id and part in last.get("parts", []):
            return {"duplicate": True}, []
    data = {"source_id": source_id, "ids": ids, "versioned": versioned,
            "parts": sorted(set(saved.get("parts", [])) | {part})}
    conflicts = []
    for field, incoming in (("vi", reply.sentences), ("delivery", reply.delivery), ("phonemes", reply.phonemes)):
        values = dict(saved.get(field, {}))
        keys = {k.casefold(): k for k in values}
        for key, value in incoming.items():
            name = keys.setdefault(str(key).casefold(), str(key))
            if name in values and values[name] != value:
                conflicts.append(f"{field} {name}")
            values[name] = value
        data[field] = values
    if conflicts:
        if saved:
            write_json(work / PENDING, {**saved, "conflicts": conflicts})
        raise ValueError("Xung đột với phần đã nhận ở " + ", ".join(conflicts) +
                         ". Đã giữ phần cũ. Bỏ mục trùng trong JSON mới hoặc sửa phần đã nhận.")
    missing = remaining(data)
    # Bên gọi lưu phần đang chờ cùng prompt bổ sung trong một lần ghi.
    reply.sentences.update({int(k): v for k, v in data["vi"].items()})
    reply.ids.update(reply.sentences)
    reply.delivery.update(data["delivery"])
    reply.phonemes.clear()
    reply.phonemes.update(data["phonemes"])
    return data, missing


def split_ids(items: list[dict], limit: int) -> list[list[int]]:
    """Ưu tiên mốc đầu cụm, sau đó là cuối câu. Giữ thứ tự và giới hạn cứng."""
    if not 1 <= limit <= 500:
        raise ValueError("Số câu mỗi phần phải từ 1 đến 500.")
    parts = []
    start = 0
    while start < len(items):
        end = min(start + limit, len(items))
        if end < len(items):
            possible = range(end, start + limit // 2, -1)
            end = next((i for i in possible if items[i]["anchor"]),
                       next((i for i in possible if items[i-1]["en"].rstrip().endswith((".", "!", "?"))), end))
        parts.append([row["id"] for row in items[start:end]])
        start = end
    return parts
