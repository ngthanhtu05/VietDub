"""Gợi ý đối chiếu hình với lời đã căn. Không đổi timeline, báo cáo QC hay yêu cầu lượt ③."""
from __future__ import annotations

import math
import re
from bisect import bisect_right
from pathlib import Path

from dub import fidelity, sync, timeline, tts, vad
from dub.utils import file_stamp

# Mốc biên tập theo mili giây. Mốc chuyển cảnh chỉ là dấu hiệu, không phải kết quả OCR.
OFFSET_MS = 400
CROSSING_MS = 150
TREND_MIN_MS = 80
TREND_SPREAD_MS = 250
MAX_CLIP_MS = 30_000
CONTEXT_MS = 8000
PADDING_MS = 250

_DIGITS = re.compile(r"(?<![\w.-])\d+(?:[.,:/]\d+)*(?!\w)")
_NUMBER_WORD = re.compile(r"\b(?:không|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|mươi|trăm|nghìn|triệu)\b", re.IGNORECASE)
_ACTION_VI = re.compile(
    r"\b(?:bấm|nhấp|click|nhấn(?! mạnh)|ấn nút|chạm vào|kéo thả|kéo (?:nút|thanh|chuột)|"
    r"cuộn (?:trang|lên|xuống|chuột)|di chuột|quét mã|sao chép|dán vào|gõ (?:lệnh|vào)|"
    r"(?:chạy|nhập|dán) (?:câu )?lệnh|(?:mở|chọn|đóng|chuyển (?:sang|qua)) "
    r"(?:mục|thẻ|tab|menu|trình đơn|tệp|file|cửa sổ|bảng|trang|nút|ứng dụng|thư mục|ô))\b", re.IGNORECASE)
_ACTION_EN = re.compile(
    r"\b(?:click(?:ing|ed)?|right-click|tap|scroll|drag|paste|hover|press (?:the |a )?(?:key|button|enter|ctrl)|"
    r"(?:open|select|choose|switch to) (?:the |this |a )?(?:menu|tab|file|folder|window|option|button)|"
    r"(?:run|type|enter) (?:this |the |a )?command|scan (?:the |this )?qr)\b", re.IGNORECASE)


def _kind(en: str, spoken: str) -> str | None:
    number = bool(_DIGITS.search(spoken) or fidelity.quantities(spoken, True)
                  or (_DIGITS.search(en) and _NUMBER_WORD.search(spoken)))
    action = bool(_ACTION_VI.search(spoken) or _ACTION_EN.search(en))
    if number and action:
        return "both"
    return "number" if number else "action" if action else None


def analyze(rows: list[dict], aligned: list[dict], scenes: list[float]) -> dict[int, dict]:
    """So đầu WAV với mốc gốc theo ID. Không dùng trị tuyệt đối của độ lệch do QC báo."""
    by_id = {t["id"]: t for t in aligned}
    cuts = sorted(round(s * 1000) for s in scenes)
    result = {}
    run = []
    previous = None

    def finish_run():
        if len(run) < 3:
            return
        first, last = result[run[0]], result[run[-1]]
        if last["drift_ms"] >= OFFSET_MS and last["drift_ms"] - first["drift_ms"] >= TREND_SPREAD_MS:
            sequence = {"first_id": run[0], "last_id": run[-1], "first_ms": first["offset_ms"],
                        "last_ms": last["offset_ms"], "count": len(run)}
            for sid in run:
                result[sid].update(flagged=True, sequence=sequence)

    for row in sorted(rows, key=lambda r: r["start"]):
        sid = row["id"]
        item = by_id[sid]
        source = round(row["start"] * 1000)
        voice = round(item["start"] * 1000)
        offset = voice - source
        head = max(0, int(row.get("source_head_ms", 0)))
        # Phần lặng đầu câu đã có trong nguồn không tự tạo cảnh báo đọc muộn.
        drift = max(0, offset - head) if offset > 0 else -offset
        lo, hi = sorted((source, voice))
        end = round(max(row["end"], item["start"] + item["duration"]) * 1000)
        # Khung đúng lúc cắt đã thuộc cảnh mới. Hai đầu câu khác cảnh khi lo < mốc <= hi.
        index = bisect_right(cuts, lo)
        scene = cuts[index] if index < len(cuts) and cuts[index] < end else None
        crossed = scene is not None and scene <= hi
        if scene is None and index and cuts[index - 1] == lo:
            scene = lo
        kind = _kind(row["en"], row["vi"])
        flagged = bool(kind and drift >= (CROSSING_MS if crossed else OFFSET_MS))
        result[sid] = {"source_ms": source, "voice_ms": voice, "offset_ms": offset, "head_ms": head, "drift_ms": drift,
                       "voice_end_ms": round((item["start"] + item["duration"]) * 1000),
                       "scene_ms": scene, "crossed_scene": crossed, "kind": kind, "flagged": flagged, "sequence": None}
        # Dãy số ngắn tăng độ lệch cùng chiều, không nối qua cảnh, đổi vai hoặc nghỉ chuyển ý.
        eligible = (kind in ("number", "both") and not crossed and drift >= TREND_MIN_MS
                    and round(row["end"] * 1000) - source <= 3000)
        if run:
            prior = result[run[-1]]
            if (not eligible or item.get("is_anchor") or row.get("anchor") or previous.get("pause_type") == "topic_shift"
                    or row.get("speaker") != previous.get("speaker") or source - round(previous["end"] * 1000) > 600
                    or bisect_right(cuts, prior["source_ms"]) != bisect_right(cuts, source)
                    or prior["offset_ms"] * offset <= 0 or abs(offset) <= abs(prior["offset_ms"])
                    or drift <= prior["drift_ms"]):
                finish_run()
                run.clear()
        if eligible:
            run.append(sid)
        previous = row
    finish_run()
    return result


def validate(work: Path, rows: list, aligned: list, total: float, status: dict, cfg: dict) -> str:
    """Chỉ dùng mốc và giọng còn khớp. Có thể xem trước khi trộn."""
    if (not rows or not aligned or status["stale"] or status.get("mismatch") or status.get("dirty_ids")
            or status.get("next_stage") not in (None, "mix")):
        raise ValueError("Cần căn lại giọng trước khi đối chiếu hình.")
    root = work.resolve()
    video = work / "video.mp4"
    if video.resolve() != root / "video.mp4" or not video.is_file() or not video.stat().st_size:
        raise ValueError("Không tìm thấy video gốc trong dự án.")
    legacy_wavs = []
    for t in aligned:
        path = (work / t["file"]).resolve()
        if path.parent not in (root / "tts", root / "tts_fit") or path.suffix != ".wav":
            raise ValueError("Đường dẫn WAV đã căn không hợp lệ.")
        if t.get("wav_stamp") is None:
            legacy_wavs.append(file_stamp(path))
    sync.validate_timeline(work, rows, aligned, total, for_review=True)
    # Các mốc trong hộp xem thuộc cùng phiên với hình, lời đã căn và dấu nghỉ.
    inputs = [work / name for name in ("sentences.json", "shortened.json", "vad.json", "anchors.json")]
    stamps = [file_stamp(p) if p.is_file() else None for p in inputs]
    return sync.digest([str(root), root.stat().st_ino, file_stamp(video), total, rows, aligned,
                        legacy_wavs, stamps, timeline.scene_config(cfg)])


def review(work: Path, rows: list, aligned: list, sentences: list, shortened: dict, anchors: dict,
           cfg: dict, total: float, status: dict) -> tuple[str, dict]:
    revision = validate(work, rows, aligned, total, status, cfg)
    video_sig = file_stamp(work / "video.mp4")
    scenes = []
    if (cfg.get("scene_detect", True) and anchors.get("video_sig") == video_sig
            and anchors.get("scene_cfg") == timeline.scene_config(cfg)):
        scenes = [s for s in (anchors.get("scene_times") or []) if type(s) in (float, int) and math.isfinite(s)
                  and 0 <= s < total]
    source = {r["id"]: r for r in sentences}
    prepared = [{**source.get(r["id"], {}), **r, "vi": tts.effective_text(r, shortened)} for r in rows]
    timing = {t["id"]: t for t in aligned}
    visible = [r for r in prepared if _can_preview(r, timing[r["id"]], total)]
    return revision, analyze(vad.with_pauses(work, visible), aligned, scenes)


def _can_preview(row: dict, item: dict, total: float) -> bool:
    source, voice = round(row["start"] * 1000), round(item["start"] * 1000)
    return max(source, voice) < round(total * 1000) and abs(source - voice) < MAX_CLIP_MS


def window(rows: list, aligned: list, sid: int, total: float) -> tuple[int, int, list]:
    """Đoạn xem quanh câu được chọn gồm cả mốc nguồn và mốc đọc, tối đa 30 giây."""
    ordered = sorted(rows, key=lambda r: r["start"])
    pos = next((i for i, r in enumerate(ordered) if r["id"] == sid), None)
    if type(sid) is not int or pos is None:
        raise ValueError("Không tìm thấy câu cần xem.")
    timing = {t["id"]: t for t in aligned}
    section = ordered[max(0, pos-1):pos+2]

    def begin(r):
        return round(min(r["start"], timing[r["id"]]["start"]) * 1000)

    def finish(r):
        t = timing[r["id"]]
        return round(max(r["end"], t["start"] + t["duration"]) * 1000)

    selected = ordered[pos]
    first, last = begin(selected), finish(selected)
    total_ms = round(total * 1000)
    if not _can_preview(selected, timing[sid], total):
        raise ValueError("Đoạn đối chiếu nằm ngoài video.")
    # Ưu tiên trọn câu đang xem trước phần ngữ cảnh. Không chờ lâu khi câu kề ở xa.
    left = min(begin(r) for r in section if finish(r) >= first - CONTEXT_MS)
    right = max(finish(r) for r in section if begin(r) <= last + CONTEXT_MS)
    earliest = min(last + PADDING_MS, total_ms) - MAX_CLIP_MS
    start = max(0, left - PADDING_MS, first - CONTEXT_MS, min(first, earliest))
    stop = min(total_ms, right + PADDING_MS, start + MAX_CLIP_MS)
    return start, stop, [timing[r["id"]] for r in section]
