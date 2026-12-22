"""Các phiên bản lời Việt, ngữ điệu, lời đọc riêng và IPA của từng video."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

from dub import sync
from dub.utils import atomic_output, read_json, read_optional_json, write_json


def _folder(work: Path) -> Path:
    folder = work / "backups/edits"
    if folder.resolve() != work.resolve() / "backups/edits":
        raise ValueError("Thư mục lịch sử biên tập không hợp lệ.")
    return folder


def current(work: Path) -> dict:
    return {"rows": read_json(work / "translated.json"),
            "ipa": read_optional_json(work / "phonemes.json", {}),
            "short": read_optional_json(work / "shortened.json", {})}


def checkpoint(work: Path, label: str, *, key: int | None = None) -> None:
    if (work / "translated.json").is_file():
        write_json(_folder(work) / f"{key or time.time_ns()}.json", {"label": label, **current(work)})


def versions(work: Path) -> list[str]:
    keys = sorted((p.stem for p in _folder(work).glob("*.json")
                   if p.stem.isdecimal() and p.is_file() and not p.is_symlink()), reverse=True)
    prev = work / "translated.prev.json"
    if not keys and prev.is_file() and not prev.is_symlink():
        keys.append("previous")
    return keys


def compare(work: Path, key: str = "") -> tuple[dict, dict]:
    from dub.tts import effective_text

    keys = versions(work)
    now = current(work)
    sync.validate_translation(work, now["rows"])
    if not key and not keys:
        return {"keys": []}, {}
    key = key or keys[0]
    if key not in keys:
        raise ValueError("Phiên bản không còn trong lịch sử của video.")
    if key == "previous":
        target = {**now, "rows": read_json(work / "translated.prev.json"), "label": "Bản dịch cũ"}
        # Dự án cũ chỉ lưu lời Việt. Không suy đoán IPA và biến thể đọc của phiên trước.
        old = {str(r["id"]): r for r in target["rows"]}
        target["short"] = {str(r["id"]): now["short"][str(r["id"])] for r in now["rows"]
                           if str(r["id"]) in now["short"] and old.get(str(r["id"])) == r}
    else:
        target = read_json(_folder(work) / f"{key}.json")
    sync.validate_rows(target["rows"])
    if not isinstance(target["ipa"], dict) or not isinstance(target["short"], dict):
        raise ValueError("Bản sao IPA hoặc lời đọc không hợp lệ.")
    source = [dict(id=r["id"], text=r["en"], start=r["start"], end=r["end"]) for r in now["rows"]]
    compatible = sync.matches_source(source, target["rows"])
    changes = []
    if compatible:
        for row, prior in zip(now["rows"], target["rows"]):
            sid = row["id"]
            before = effective_text(row, now["short"])
            after = effective_text(prior, target["short"])
            if row != prior or before != after:
                changes.append(dict(id=sid, current=row["vi"], previous=prior["vi"],
                                    tone=row.get("delivery", ""), old_tone=prior.get("delivery", ""),
                                    focus=row.get("emphasis", ""), old_focus=prior.get("emphasis", ""),
                                    spoken=before, old_spoken=after))
    ipa = [dict(term=k, current=now["ipa"].get(k), previous=target["ipa"].get(k))
           for k in sorted(now["ipa"].keys() | target["ipa"].keys())
           if now["ipa"].get(k) != target["ipa"].get(k)]
    return dict(keys=keys, key=key, label=target["label"], compatible=compatible, changes=changes,
                ipa=ipa, revision=sync.digest([now, target])), target


@contextmanager
def _restore_files(work: Path):
    """Hoàn lại cả bộ nếu một thao tác ghi lỗi, kể cả SRT nháp hoặc dấu chờ dựng."""
    names = ("translated.json", "translated.prev.json", "shortened.json", "phonemes.json",
             "pending_render.json", "tts/legacy_ipa.json", "out/vi_nhap.srt", "terms_audit.json")
    originals = {}
    for name in names:
        path = work / name
        if path.resolve() != work.resolve() / name:
            raise ValueError(f"Đường dẫn khôi phục không hợp lệ cho {name}.")
        originals[path] = (path.read_bytes(), path.stat().st_mtime_ns) if path.exists() else None
    try:
        yield
    except Exception:
        for path, original in originals.items():
            if original is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.stat().st_mtime_ns != original[1] or path.read_bytes() != original[0]:
                with atomic_output(path) as tmp:
                    tmp.write_bytes(original[0])
                    os.utime(tmp, ns=(original[1], original[1]))
        raise


def restore(work: Path, root: Path, cfg: dict, key: str, revision: str) -> dict:
    """Gọi dưới work_lock. Chỉ khôi phục dữ liệu biên tập, không thay WAV, QC hoặc MP4."""
    from dub.translate import save_phonemes, save_rows
    from dub.tts import audit_terms

    diff, target = compare(work, key)
    if not key or diff.get("revision") != revision:
        raise ValueError("Phiên bản đã thay đổi. Hãy mở lại lịch sử để đối chiếu.")
    if not diff["compatible"]:
        raise ValueError("Lời gốc hoặc mốc giờ đã thay đổi. Không thể khôi phục phiên bản này.")
    if not diff["changes"] and not diff["ipa"]:
        raise ValueError("Phiên bản này đã trùng với bản hiện tại.")
    checkpoint(work, "Trước khi khôi phục")
    with _restore_files(work):
        save_rows(work, target["rows"], history=False)
        if target["short"] != read_optional_json(work / "shortened.json", {}):
            sync.mark_edited(work, [c["id"] for c in diff["changes"]])
            write_json(work / "shortened.json", target["short"])
        if diff["ipa"]:
            save_phonemes(work, root, target["ipa"], cfg["tts"], history=False)
        if (work / "terms_audit.json").is_file():
            audit_terms(work, root, cfg["tts"])
    return {"ok": True, "lines": len(diff["changes"]), "terms": len(diff["ipa"])}
