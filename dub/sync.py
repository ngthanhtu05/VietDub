"""Liên kết câu gốc, bản dịch, WAV và video. Không suy đoán lời dịch theo số thứ tự."""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from dub.utils import read_json, write_json


def digest(data) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def validate_rows(rows: list[dict], source=False) -> None:
    ids = set()
    for row in rows:
        sid = row["id"]
        if not isinstance(sid, int) or sid in ids:
            raise ValueError(f"ID câu bị trùng hoặc không hợp lệ: {sid}")
        ids.add(sid)
        if not (0 <= row["start"] < row["end"] and math.isfinite(row["end"])):
            raise ValueError(f"Mốc thời gian không hợp lệ ở câu {sid}.")
        for key in (("text",) if source else ("en", "vi")):
            if not str(row.get(key) or "").strip():
                raise ValueError(f"Câu {sid} trống trường {key}.")
    if not rows:
        raise ValueError("Không có câu thoại để xử lý.")


def matches_source(sentences: list[dict], rows: list[dict]) -> bool:
    return len(sentences) == len(rows) and all(
        s["id"] == r["id"] and s["text"] == r.get("en") and
        s["start"] == r["start"] and s["end"] == r["end"]
        for s, r in zip(sentences, rows)
    )


def match_translations(sentences: list[dict], rows: list[dict]) -> tuple[dict, list[int]]:
    """Ghép theo nguyên văn. Câu lặp chỉ tự ghép khi trùng cả mốc thời gian."""
    validate_rows(sentences, source=True)
    validate_rows(rows)
    old, new = defaultdict(list), defaultdict(list)
    for r in rows:
        old[r["en"]].append(r)
    for s in sentences:
        new[s["text"]].append(s)
    kept, missing = {}, []
    for s in sentences:
        text = s["text"]
        choices = old[text]
        if len(choices) != 1 or len(new[text]) != 1:
            choices = [r for r in choices if (r["start"], r["end"]) == (s["start"], s["end"])]
        if len(choices) == 1:
            kept[s["id"]] = choices[0]
        else:
            missing.append(s["id"])
    return kept, missing


def validate_translation(work: Path, rows: list[dict]) -> None:
    validate_rows(rows)
    src = work / "sentences.json"
    if src.exists() and not matches_source(read_json(src), rows):
        raise ValueError("Bản dịch đã lệch câu gốc. Hãy tạo lại prompt và nhập các câu thay đổi.")


def validate_timeline(work: Path, rows: list[dict], timeline: list[dict], total: float) -> None:
    from dub.textnorm import normalize_bilingual
    from dub.tts import effective_text

    validate_translation(work, rows)
    by_id = {t["id"]: t for t in timeline}
    if len(by_id) != len(timeline) or set(by_id) != {r["id"] for r in rows}:
        raise ValueError("Thiếu hoặc trùng câu trong timeline. Chạy lại từ bước align.")
    idx_path = work / "tts" / "index.json"
    idx = read_json(idx_path) if idx_path.exists() else {}
    short_path = work / "shortened.json"
    shortened = read_json(short_path) if short_path.exists() else {}
    for r in rows:
        sid = r["id"]
        t = by_id[sid]
        spoken = effective_text(r, shortened)
        if ((t.get("orig_start"), t.get("orig_end")) != (r["start"], r["end"]) or
                (t.get("row_digest") and t["row_digest"] != digest(r)) or
                (t.get("spoken_digest") and t["spoken_digest"] != digest(spoken))):
            raise ValueError(f"Câu {sid} trong timeline không còn khớp bản dịch. Chạy lại từ bước TTS.")
        if not t.get("file") or not (work / t["file"]).is_file() or not t.get("duration", 0) > 0:
            raise ValueError(f"Thiếu âm thanh hợp lệ trong timeline ở câu {sid}. Chạy lại từ bước TTS.")
        if not (0 <= t["start"] < total and t["start"] + t["duration"] <= total + 0.01):
            raise ValueError(f"Câu {sid} trong timeline vượt thời lượng video. Kiểm tra trước khi xuất.")
        entry = idx.get(str(sid), {})
        if not t.get("spoken_digest") and entry.get("text") != normalize_bilingual(spoken):
            raise ValueError(f"Lời đọc TTS cũ của câu {sid} không khớp bản dịch.")
        if (t.get("tts_key") and t["tts_key"] != entry.get("key")) or entry.get("qc_key", True) is None:
            raise ValueError(f"Câu {sid} chưa hoàn thành TTS hoặc QC. Chạy lại từ bước TTS.")
    if render_state(work, mismatch=False)["stale"]:
        raise ValueError("Lời đọc đã thay đổi sau khi căn thời gian. Chạy lại từ bước TTS.")


def mark_edited(work: Path, ids: list[int], *, checked_ipa: bool = False) -> None:
    if not any((work / p).exists() for p in ("timeline.json", "tts/index.json", "out/dubbed.mp4")):
        return
    path = work / "pending_render.json"
    pending = read_json(path) if path.is_file() else {}
    pending["ids"] = sorted(set(pending.get("ids", [])) | set(ids))
    if checked_ipa:
        # Đã xét từng câu, kể cả khi không có câu nào dùng từ vừa sửa.
        pending["ipa_stamp"] = (work / "phonemes.json").stat().st_mtime_ns
    write_json(path, pending)


def render_state(work: Path, *, mismatch: bool | None = None) -> dict:
    """Áp dụng cả với dự án cũ và bản dịch được sửa trực tiếp ngoài Web UI."""
    def stamp(rel):
        try:
            return (work / rel).stat().st_mtime_ns
        except FileNotFoundError:
            return 0

    if mismatch is None:
        mismatch = bool(stamp("sentences.json") and stamp("translated.json") and
                        not matches_source(read_json(work / "sentences.json"), read_json(work / "translated.json")))
    pending = work / "pending_render.json"
    edits = read_json(pending) if pending.is_file() else {}
    dirty = edits.get("ids", [])
    inputs = max(stamp(p) for p in ("translated.json", "readings.json", "shortened.json"))
    ipa = stamp("phonemes.json")
    if ipa != edits.get("ipa_stamp"):
        inputs = max(inputs, ipa)
    timeline = stamp("timeline.json")
    stale = mismatch or bool(dirty) or (bool(timeline) and max(inputs, stamp("tts/index.json")) > timeline)
    dubbed = stamp("out/dubbed.mp4")
    has_dubbed = bool(dubbed) and not stale and dubbed >= max(timeline, inputs)
    return {"dirty_ids": dirty, "stale": stale, "has_dubbed": has_dubbed,
            "needs_export": bool(dubbed) and not has_dubbed}
