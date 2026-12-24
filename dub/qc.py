"""Kiểm soát chất lượng tự động (Automatic Quality Control) cho toàn bộ timeline sau TTS và căn thời gian.

Đánh giá từng phân đoạn theo 5 chỉ số mục tiêu:
  - Sai lệch thời điểm bắt đầu  < 200 ms
  - Sai lệch thời điểm kết thúc < 300 ms
  - Khoảng im lặng dư thừa      < 500 ms so với khoảng nghỉ mục tiêu
  - Chồng lấn lời thoại         = 0 ms
  - Tốc độ hậu xử lý (atempo)   trong [0.90x, 1.15x]
Cùng chất lượng phát âm TTS (CER và khoảng lặng ngập ngừng giữa câu). Phân đoạn chưa đạt được
gắn cờ `manual_review: true` và tổng hợp vào `work/<id>/qc_report.json`.
"""

from __future__ import annotations

from pathlib import Path

from dub import fidelity
from dub.vad import classify_pause


def silence_limit_ms(slot: float, qc: dict) -> float:
    """Cùng ngưỡng cho dự báo trước khi đọc và kiểm tra trên WAV."""
    base = float(qc.get("max_excess_silence_ms", 500))
    ratio = float(qc.get("excess_silence_slot_ratio", 0.08))
    cap = float(qc.get("max_excess_silence_cap_ms", 900))
    return max(base, min(cap, round(slot * ratio * 1000))) if ratio > 0 else base


def build_report(work: Path, timeline: list[dict], spoken: list[dict], index: dict, total: float,
                 cfg_align: dict, cfg_tts: dict, cfg_prosody: dict | None) -> dict:
    """Lập cùng báo cáo khi vừa căn xong và khi tính lại từ WAV đã lưu."""
    from dub.voice_review import review

    qc, pause = cfg_align.get("qc"), cfg_align.get("pause")
    report = evaluate_timeline(timeline, spoken, tts_index=index, video_duration=total,
                               cfg_qc=qc if isinstance(qc, dict) else {}, cfg_tts_qc=cfg_tts.get("qc"),
                               cfg_pause=pause if isinstance(pause, dict) else None)
    report["voice_review"] = review(work, timeline, spoken, index, cfg_prosody)
    return report


def evaluate_timeline(timeline: list[dict], sentences: list[dict], tts_index: dict | None = None,
                      cfg_qc: dict | None = None, cfg_tts_qc: dict | None = None,
                      cfg_pause: dict | None = None, video_duration: float | None = None) -> dict:
    """Đánh giá chất lượng toàn bộ timeline và trả về báo cáo chi tiết từng phân đoạn."""
    qc = cfg_qc or {}
    tqc = cfg_tts_qc or {}
    max_start_ms = float(qc.get("max_start_offset_ms", 200))
    max_end_ms = float(qc.get("max_end_offset_ms", 300))
    max_borrow_ms = float(qc.get("max_borrow_offset_ms", 1200))
    max_excess_sil_ms = float(qc.get("max_excess_silence_ms", 500))
    excess_slot_ratio = float(qc.get("excess_silence_slot_ratio", 0.08))
    excess_cap_ms = float(qc.get("max_excess_silence_cap_ms", 900))
    min_spd = float(qc.get("min_speed", 0.90))
    max_spd = float(qc.get("max_speed", 1.15))
    max_cer = float(tqc.get("max_cer", 0.35))
    max_internal_sil = float(tqc.get("max_internal_silence", 1.2))

    by_id = {s["id"]: s for s in sentences}
    idx = tts_index or {}
    ordered = sorted(timeline, key=lambda t: t["start"])
    has_dynamic = any("is_anchor" in t for t in ordered)
    segments = []
    overlap_count = 0
    speed_oob_count = 0
    anchor_count = 0
    borrowed_count = 0
    worst_start_ms = 0
    worst_anchor_start_ms = 0
    worst_end_ms = 0
    worst_excess_ms = 0

    for i, t in enumerate(ordered):
        sid = t["id"]
        s = by_id.get(sid, {})
        orig_start = float(t.get("orig_start", s.get("start", t["start"])))
        orig_end = float(t.get("orig_end", s.get("end", orig_start)))
        orig_slot = max(0.0, orig_end - orig_start)
        dur = float(t.get("duration", 0.0))
        start = float(t.get("start", orig_start))
        end = start + dur
        speed = float(t.get("speed", 1.0))

        start_offset_ms = round(abs(start - orig_start) * 1000)
        end_offset_ms = round(abs(end - orig_end) * 1000)
        tts_entry = idx.get(str(sid)) or {}
        raw_tts_dur = float(tts_entry.get("duration", dur * speed))
        ratio = round(raw_tts_dur / orig_slot, 3) if orig_slot > 0 else 1.0

        overlap_ms = 0
        excess_silence_ms = 0
        raw_excess_ms = 0
        tail_ms = int(s.get("source_tail_ms", 0))
        actual_gap = None
        if i + 1 < len(ordered):
            nxt = ordered[i + 1]
            nxt_orig = by_id.get(nxt["id"], {})
            nxt_orig_start = float(nxt.get("orig_start", nxt_orig.get("start", nxt["start"])))
            orig_gap = max(0.0, nxt_orig_start - orig_end)
            actual_gap = float(nxt["start"]) - end
            if actual_gap < -0.001:
                overlap_ms = round(-actual_gap * 1000)
                overlap_count += 1
            else:
                text_for_pause = str(s.get("vi") or s.get("text") or "")
                _, target_pause = classify_pause(orig_gap, text_for_pause, cfg_pause)
                # Chỉ tính phần im lặng DƯ THỪA phát sinh do TTS đọc xong sớm hơn câu gốc
                allowed_gap = max(orig_gap, target_pause)
                if orig_slot >= 1.5 and actual_gap > allowed_gap:
                    raw_excess_ms = round((actual_gap - allowed_gap) * 1000)
                    # Chỉ trừ phần im lặng có thật TRÙNG với đuôi câu. Nhịp giữa câu
                    # và độ trễ do câu sau bị dời không được miễn kiểm tra.
                    tail_start = max(end, orig_end - tail_ms / 1000)
                    tail_end = min(orig_end, float(nxt["start"]))
                    overlap_tail = max(0.0, tail_end - tail_start)
                    adjusted_gap = max(target_pause, orig_gap + overlap_tail)
                    excess_silence_ms = max(0, round((actual_gap - adjusted_gap) * 1000))
        elif video_duration and orig_slot >= 1.5:
            # Chỉ tính đến hết lời gốc. Không tính nhạc kết hay đuôi im lặng đo bằng VAD.
            raw_excess_ms = max(0, round((min(orig_end, video_duration) - end) * 1000))
            excess_silence_ms = max(0, raw_excess_ms - tail_ms)

        is_anchor = bool(t.get("is_anchor", True)) if has_dynamic else True
        is_end_anchor = bool(t.get("block_end_anchor", True)) if has_dynamic else True
        borrowed_sec = float(t.get("borrowed_sec", 0.0))
        if is_anchor:
            anchor_count += 1
        if has_dynamic and not is_anchor and abs(borrowed_sec) >= 0.08:
            borrowed_count += 1

        flags: list[tuple[str, str]] = []
        if overlap_ms > 0:
            flags.append(("overlap", f"chồng lấn {overlap_ms}ms"))
        if speed < min_spd - 5e-4 or speed > max_spd + 5e-4:
            speed_oob_count += 1
            flags.append(("speed", f"tốc độ x{speed:.2f} ngoài [{min_spd:.2f}, {max_spd:.2f}]"))
        # Tại mốc quan trọng (anchor) siết < 200ms; câu nội khối mượn thời gian kiểm theo max_borrow_ms
        if is_anchor:
            worst_anchor_start_ms = max(worst_anchor_start_ms, start_offset_ms)
            if start_offset_ms > max_start_ms:
                flags.append(("start", f"lệch bắt đầu {start_offset_ms}ms > {int(max_start_ms)}ms"))
        elif start_offset_ms > max_borrow_ms:
            flags.append(("borrow", f"mượn quá giới hạn {start_offset_ms}ms > {int(max_borrow_ms)}ms"))
        # Chỉ đánh lỗi lệch kết thúc tại mốc kết thúc khối/anchor (hoặc mọi câu khi tắt GĐ 6)
        if video_duration and end > video_duration + 0.01:
            flags.append(("end", f"vượt cuối video {round((end - video_duration) * 1000)}ms"))
        elif is_end_anchor and end > orig_end + max_end_ms / 1000.0:
            over_ms = round((end - orig_end) * 1000)
            flags.append(("end", f"lệch kết thúc +{over_ms}ms > {int(max_end_ms)}ms"))
        seg_max_excess_ms = silence_limit_ms(orig_slot, qc)
        if excess_silence_ms > seg_max_excess_ms:
            flags.append(("silence", f"im lặng dư thừa {excess_silence_ms}ms > {int(seg_max_excess_ms)}ms"))

        seg_cer = tts_entry.get("cer")
        seg_gap = tts_entry.get("max_gap", 0.0)
        if seg_cer is not None and float(seg_cer) > max_cer:
            flags.append(("cer", f"CER {float(seg_cer):.2f} > {max_cer:.2f}"))
        if max_internal_sil > 0 and float(seg_gap) > max_internal_sil:
            flags.append(("hesitation", f"ngập ngừng giữa câu {float(seg_gap):.2f}s > {max_internal_sil:.2f}s"))

        worst_start_ms = max(worst_start_ms, start_offset_ms)
        worst_end_ms = max(worst_end_ms, end_offset_ms)
        worst_excess_ms = max(worst_excess_ms, excess_silence_ms)
        passed = not flags
        segments.append({
            "id": sid,
            "ratio": ratio,
            "speed": round(speed, 3),
            "start_offset_ms": start_offset_ms,
            "end_offset_ms": end_offset_ms,
            "overlap_ms": overlap_ms,
            "excess_silence_ms": excess_silence_ms,
            "raw_excess_silence_ms": raw_excess_ms,
            "credited_silence_ms": max(0, raw_excess_ms - excess_silence_ms),
            "silence_limit_ms": seg_max_excess_ms,
            "source_tail_ms": tail_ms,
            "source_break_ms": s.get("source_break_ms", 0),
            "is_anchor": is_anchor,
            "borrowed_sec": round(borrowed_sec, 3),
            "cer": seg_cer,
            "passed": passed,
            "manual_review": not passed,
            "issues": [message for _, message in flags],
            "issue_codes": [code for code, _ in flags],
            "actual_sec": round(raw_tts_dur, 4),
            "aligned_sec": round(dur, 4),
        })

    total = len(segments)
    flagged_ids = [seg["id"] for seg in segments if seg["manual_review"]]
    passed_n = total - len(flagged_ids)
    return {
        "total": total,
        "passed": passed_n,
        "failed": len(flagged_ids),
        "pass_rate": round(passed_n / total * 100, 1) if total else 100.0,
        "overlap_count": overlap_count,
        "speed_out_of_range": speed_oob_count,
        "dynamic_timeline": has_dynamic,
        "anchor_count": anchor_count,
        "borrowed_count": borrowed_count,
        "max_start_offset_ms": worst_start_ms,
        "max_anchor_start_offset_ms": worst_anchor_start_ms,
        "max_end_offset_ms": worst_end_ms,
        "max_excess_silence_ms": worst_excess_ms,
        "flagged_ids": flagged_ids,
        "thresholds": {
            "max_start_offset_ms": max_start_ms,
            "max_end_offset_ms": max_end_ms,
            "max_borrow_offset_ms": max_borrow_ms,
            "max_excess_silence_ms": max_excess_sil_ms,
            "excess_silence_slot_ratio": excess_slot_ratio,
            "max_excess_silence_cap_ms": excess_cap_ms,
            "min_speed": min_spd,
            "max_speed": max_spd,
        },
        "segments": segments,
        "fidelity_issues": fidelity.review(sentences),
    }


def format_qc_summary(report: dict, by_id: dict | None = None, limit: int = 12) -> str:
    """Định dạng tóm tắt dễ đọc cho báo cáo QC tự động."""
    start_lbl = (f"lệch mốc anchor max: {report.get('max_anchor_start_offset_ms', report['max_start_offset_ms'])}ms | "
                 f"mượn thời gian: {report.get('borrowed_count', 0)} câu"
                 if report.get("dynamic_timeline")
                 else f"lệch đầu max: {report['max_start_offset_ms']}ms")
    lines = [
        (
            f"QC tự động: đạt {report['passed']}/{report['total']} câu ({report['pass_rate']:.1f}%) | "
            f"chồng lấn: {report['overlap_count']} | ngoài tốc độ chuẩn: {report['speed_out_of_range']} | "
            f"{start_lbl} | im lặng dư max: {report['max_excess_silence_ms']}ms."
        )
    ]
    checks = report.get("fidelity_issues") or []
    from dub.voice_review import VERSION
    review = report.get("voice_review")
    if review and review.get("version") != VERSION:
        lines.append("Số đo nhịp đọc thuộc phiên bản cũ. Dùng qc-report --recompute để đo lại.")
        review = None
    if review:
        ids = review["ids"]
        lines.append(f"Nhịp và ngữ điệu · {len(ids)} câu nên nghe, {len(review['skipped'])} câu chưa đo. "
                     "Gợi ý riêng, không tính vào tỷ lệ QC.")
        for sid in ids[:limit]:
            lines.append(f"  - câu {sid} · {' '.join(review['by_id'][str(sid)]['issues'])}")
    if checks:
        lines.append(f"Đối chiếu nội dung · {len(checks)} cảnh báo, tính riêng với QC âm thanh")
        lines.extend(f"  - câu {i['id']} · {i['reason']}" for i in checks[:limit])
    failed = [s for s in report.get("segments", []) if s.get("manual_review")]
    if failed:
        lines.append(f"Các câu gắn cờ kiểm tra thủ công ({len(failed)} câu):")
        for seg in failed[:limit]:
            vi = ((by_id or {}).get(seg["id"]) or {}).get("vi", "")
            tail = f" | {vi[:70]}" if vi else ""
            lines.append(f"  - câu {seg['id']} (R={seg['ratio']:.2f}, x{seg['speed']:.2f}): {'; '.join(seg['issues'])}{tail}")
        if len(failed) > limit:
            lines.append(f"  ... còn {len(failed) - limit} câu nữa trong qc_report.json")
    return "\n".join(lines)
