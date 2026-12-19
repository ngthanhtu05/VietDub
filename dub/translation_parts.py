"""Phần dịch lượt ② đang chờ. Không sửa bản dịch hay IPA chính khi còn thiếu câu."""
from __future__ import annotations

from pathlib import Path

from dub.sync import digest
from dub.utils import read_optional_json, write_json

PENDING = "manual/translation_pending.json"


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
                         ". Đã giữ phần cũ. Hãy bỏ mục trùng khỏi JSON mới rồi nhập lại.")
    missing = remaining(data)
    if missing:
        write_json(work / PENDING, data)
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
