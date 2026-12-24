"""Liên kết câu gốc, bản dịch, WAV và video. Không suy đoán lời dịch theo số thứ tự."""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from dub import exports
from dub.utils import read_json, read_optional_json, valid_wav, write_json


def recover_project(work: Path) -> None:
    """Phục hồi các lần ghi gián đoạn theo thứ tự chung khi đã giữ work_lock."""
    from dub import download, translation_transaction

    download.recover_import(work)
    exports.recover(work)
    translation_transaction.recover(work)


def digest(data) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def validate_rows(rows: list[dict], source=False) -> None:
    ids = set()
    for row in rows:
        sid = row["id"]
        if type(sid) is not int or sid in ids:
            raise ValueError(f"ID câu bị trùng hoặc không hợp lệ: {sid}")
        ids.add(sid)
        if not (type(row["start"]) in (int, float) and type(row["end"]) in (int, float)
                and 0 <= row["start"] < row["end"] and math.isfinite(row["end"])):
            raise ValueError(f"Mốc thời gian không hợp lệ ở câu {sid}.")
        for key in (("text",) if source else ("en", "vi")):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError(f"Câu {sid} cần văn bản không trống ở trường {key}.")
    if not rows:
        raise ValueError("Không có câu thoại để xử lý.")


def matches_source(sentences: list[dict], rows: list[dict]) -> bool:
    return len(sentences) == len(rows) and all(
        type(s["id"]) is int and type(r["id"]) is int and s["id"] == r["id"] and s["text"] == r.get("en") and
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


def export_problem(timeline: list[dict], total: float) -> str:
    for t in timeline:
        if t["start"] >= total or t["start"] + t["duration"] > total + 0.01:
            return f"Câu {t['id']} trong timeline vượt thời lượng video. Hãy sửa lời trước khi xuất."
    return ""


def validate_timeline(work: Path, rows: list[dict], timeline: list[dict], total: float,
                      for_review: bool = False) -> None:
    from dub.textnorm import normalize_bilingual
    from dub.tts import effective_text, speech_input

    validate_translation(work, rows)
    by_id = {t["id"]: t for t in timeline}
    if (any(type(t["id"]) is not int for t in timeline)
            or len(by_id) != len(timeline) or set(by_id) != {r["id"] for r in rows}):
        raise ValueError("Thiếu hoặc trùng câu trong timeline. Chạy lại từ bước align.")
    idx_path = work / "tts" / "index.json"
    idx = read_optional_json(idx_path, {})
    short_path = work / "shortened.json"
    shortened = read_optional_json(short_path, {})
    for r in rows:
        sid = r["id"]
        t = by_id[sid]
        spoken = effective_text(r, shortened)
        if ((t.get("orig_start"), t.get("orig_end")) != (r["start"], r["end"]) or
                (t.get("row_digest") and t["row_digest"] != digest(r)) or
                (t.get("spoken_digest") and t["spoken_digest"] != digest(spoken))):
            raise ValueError(f"Câu {sid} trong timeline không còn khớp bản dịch. Chạy lại từ bước TTS.")
        if not t.get("file") or not valid_wav(work / t["file"], t.get("duration", 0), t.get("wav_stamp")):
            raise ValueError(f"Thiếu âm thanh hợp lệ trong timeline ở câu {sid}. Chạy lại từ bước TTS.")
        if not (math.isfinite(total) and total > 0 and math.isfinite(t["start"]) and t["start"] >= 0
                and math.isfinite(t["duration"]) and t["duration"] > 0):
            raise ValueError(f"Mốc thời gian không hợp lệ ở câu {sid} trong timeline.")
        entry = idx.get(str(sid), {})
        if not t.get("spoken_digest"):
            spoken = speech_input(r, shortened)
            # Chỉ mục trước quy tắc hạ chữ HOA phải khớp chính xác cách chuẩn hóa cũ.
            # Không bỏ qua khác biệt hoa/thường tùy ý của tên riêng và từ viết tắt.
            if (entry.get("text") != normalize_bilingual(spoken)
                    and ("qc_key" in entry or entry.get("text") != normalize_bilingual(spoken, legacy_allcaps=True))):
                raise ValueError(f"Lời đọc TTS cũ của câu {sid} không khớp bản dịch.")
        if (t.get("tts_key") and t["tts_key"] != entry.get("key")) or entry.get("qc_key", True) is None:
            raise ValueError(f"Câu {sid} chưa hoàn thành TTS hoặc QC. Chạy lại từ bước TTS.")
    if edit_state(work, False)["stale"]:
        raise ValueError("Lời đọc đã thay đổi sau khi căn thời gian. Chạy lại từ bước TTS.")
    if not for_review and (reason := export_problem(timeline, total)):
        raise ValueError(reason)


def mark_edited(work: Path, ids: list[int], *, checked_ipa: bool = False) -> None:
    if not any((work / p).exists() for p in ("timeline.json", "tts/index.json", "out/dubbed.mp4", exports.MANIFEST)):
        return
    path = work / "pending_render.json"
    pending = read_json(path) if path.is_file() else {}
    pending["ids"] = sorted(set(pending.get("ids", [])) | set(ids))
    if checked_ipa:
        # Đã xét từng câu, kể cả khi không có câu nào dùng từ vừa sửa.
        pending["ipa_stamp"] = (work / "phonemes.json").stat().st_mtime_ns
    write_json(path, pending)


def remember_legacy_config(work: Path, cfg: dict) -> None:
    """Khi lưu lần đầu ở Studio cũ, giữ mốc đối chiếu cho khâu chưa có dấu vân tay."""
    from dub import cli

    stamps = read_optional_json(work / "stages.json", {})
    if stamps.get("mix") or stamps.get("align") or not (
            exports.video_path(work).is_file() or (work / "qc_report.json").is_file()):
        return
    path = work / "pending_render.json"
    pending = read_optional_json(path, {})
    if "legacy_config" not in pending:
        pending["legacy_config"] = {s.name: cli._stamp(s, work.parent)["config"]
                                    for s in cli.build_stages(work.name, work, cfg)
                                    if s.name in ("tts", "align", "mix")}
        write_json(path, pending)


def edit_state(work: Path, mismatch: bool | None) -> dict:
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
    inputs = max(stamp(p) for p in ("translated.json", "shortened.json"))
    ipa = stamp("phonemes.json")
    if ipa != edits.get("ipa_stamp"):
        inputs = max(inputs, ipa)
    timeline = stamp("timeline.json")
    stale = mismatch or bool(dirty) or (bool(timeline) and max(inputs, stamp("tts/index.json")) > timeline)
    video = exports.video_path(work)
    dubbed = stamp(video.relative_to(work)) if video.is_file() else 0
    has_dubbed = bool(dubbed) and not stale and dubbed >= max(timeline, inputs)
    return {"dirty_ids": dirty, "stale": stale, "has_dubbed": has_dubbed,
            "needs_export": bool(dubbed) and not has_dubbed, "video_file": video.name if dubbed else None,
            "video_version": str(dubbed), "mismatch": mismatch}


def render_state(work: Path, *, mismatch: bool | None = None, cfg: dict | None = None,
                 recompute_qc: bool = False) -> dict:
    """Trạng thái chỉ đọc. Có thể mở bản cũ ngay cả khi cần dựng lại."""
    from dub import cli, source_review

    state = edit_state(work, mismatch)
    stamps = read_optional_json(work / "stages.json", {})
    video = state["video_file"]
    state.update(next_stage=None, reason="", export_blocked=False, unverified=bool(video and not stamps.get("mix")))
    if (work / exports.JOURNAL).exists():
        state.update(video_file=None, has_dubbed=False, needs_export=True, next_stage="mix",
                     reason="Bản xuất chưa hoàn tất. Chạy lại để phục hồi.")
        return state
    if state["mismatch"]:
        state.update(next_stage="translate", reason="Cần đồng bộ bản dịch với lời gốc.")
        return state
    legacy = read_optional_json(work / "pending_render.json", {}).get("legacy_config", {})
    if stamps or legacy:
        if cfg is None:
            cfg = cli.apply_project_config(cli.load_config(cli.ROOT / "config.yaml", None), work, persist=False)
        for stage in cli.build_stages(work.name, work, cfg):
            if not stage.enabled:
                continue
            if stage.name == "translate":
                if not (work / "translated.json").is_file() and (not video or stamps.get("tts")):
                    state.update(next_stage="translate", reason="Chưa nhập bản dịch.")
                    if video:
                        state.update(has_dubbed=False, needs_export=True, stale=True)
                    break
                continue
            stamp = cli._stamp(stage, work.parent)
            stored = stamps.get(stage.name)
            if stage.name == "align" and recompute_qc:
                stage.outputs = [p for p in stage.outputs if p.name != "qc_report.json"]
            if stage.name == "download":
                from dub import download
                meta = read_optional_json(work / "meta.json", {})
                if not stored or download.local_origin(meta) or not meta.get("url"):
                    continue
                if stamp != stored and cli._legacy_download_ok(stored, stage, work.parent, work.name, work):
                    continue
            if not stored and stage.name in legacy:
                if legacy[stage.name] == stamp["config"]:
                    continue
                reason, affected = "Thiết lập đã thay đổi", set()
            elif not stored and stage.name not in ("tts", "align", "mix") and not (
                    stage.name == "separate" and stamps.get("asr")):
                continue
            elif not stored and video:
                if stage.name != "separate":
                    continue
                reason, affected = "Cần tách nhạc nền cho chế độ lồng tiếng", set()
            else:
                reason, affected = cli.stage_problem(stage, work, cfg, stored, stamp)
            if not reason:
                continue
            if stage.name == "segment" and (work / "sentences.json").exists() and source_review.protected_source(
                    work, read_json(work / "sentences.json")):
                continue
            if not video and not stored and stage.name not in legacy and stage.name in ("tts", "align", "mix"):
                state["next_stage"] = stage.name
                break
            state.update(next_stage=stage.name, reason=reason, has_dubbed=False, needs_export=bool(video))
            if stage.name != "mix":
                state["stale"] = True
                state["dirty_ids"] = sorted(set(state["dirty_ids"]) | affected)
            break
    if not state["stale"] and (work / "timeline.json").is_file():
        total = read_optional_json(work / "meta.json", {}).get("duration")
        if total and (reason := export_problem(read_json(work / "timeline.json"), float(total))):
            state.update(export_blocked=True, reason=reason, has_dubbed=False, needs_export=bool(video),
                         next_stage=None)
    if state["stale"] and not state["reason"]:
        state.update(next_stage="tts", reason="Lời đọc đã thay đổi.")
    elif state["needs_export"] and not state["reason"]:
        state.update(next_stage="mix", reason="Bản xuất chưa khớp với lần căn giờ cuối.")
    elif state["unverified"] and not state["reason"]:
        state["reason"] = "Bản xuất cũ thiếu thông tin đối chiếu. Cần kiểm tra trước khi dùng lại."
    return state


def require_current_qc(work: Path, cfg: dict, *, recompute: bool = False) -> None:
    """Các lệnh đọc hoặc sửa QC dùng cùng điều kiện với Studio, kể cả khi chưa thể trộn."""
    if (not any((work / name).exists() for name in ("timeline.json", "sentences.json", "stages.json"))
            and not read_optional_json(work / "pending_render.json", {}).get("legacy_config")):
        return  # Báo cáo đời đầu chỉ cho sửa các ID chưa xử lý, không có timeline để đo lại.
    state = render_state(work, cfg=cfg, recompute_qc=recompute)
    if state["stale"] or state["next_stage"] in ("tts", "align"):
        raise ValueError(f"QC đã cũ. {state['reason']} Hãy tạo giọng và căn giờ lại.")
