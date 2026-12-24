"""Gợi ý nghe lại WAV đã căn. Không sửa âm thanh hay quyết định dừng QC."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from dub import prosody, rhythm
from dub.utils import log, read_wav, rms_db

VERSION = 2


def _runs(mask):
    edges = np.diff(np.r_[False, mask, False].astype(np.int8))
    return [(int(i), int(j)) for i, j in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))]


def _possible_breath(db, airy, quiet, crossings):
    """Tiếng gió kéo dài tối thiểu 80 ms và nổi lên giữa hai vùng yên tĩnh."""
    if len(db) < 36:
        return False
    for i, j in _runs(airy):
        if j - i < 8:
            continue
        # Một hơi thở có thể liền với đuôi âm xát. Kiểm tra cả phần giữa
        # thay vì gộp toàn bộ đuôi chữ vào tiếng lấy hơi.
        for left in range(max(i, 6), min(j - 7, len(db) - 10)):
            right = left + 8
            noise = float(np.median(db[left:right]))
            rise, fall = noise - np.min(db[:left]), noise - np.min(db[right:])
            # Tiếng gió nối ngay sau chữ có thể lên nhẹ rồi tắt rõ. Đòi hỏi
            # nhiễu kéo dài hơn, nhiều lần đổi dấu và mép sau giảm ít nhất 9 dB.
            soft = j - i >= 10 and rise >= 4 and fall >= 9 and np.median(crossings[left:right]) > 3500
            if ((rise >= 9 and fall >= 5 or soft)
                    and np.mean(quiet[:left]) >= .7 and np.mean(quiet[right:]) >= .7):
                return True
    return False


def _pauses(wav, sr):
    """Đo theo khung 10 ms. Lấy hơi là phỏng đoán từ nhiễu nhẹ kẹp giữa hai vùng yên."""
    size = max(1, round(.01 * sr))
    frames = wav[:len(wav) // size * size].reshape(-1, size)
    if len(frames) < 3:
        return []
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    peak = float(rms.max())
    if peak <= 1e-6:
        return []
    db = 20 * np.log10(rms / peak + 1e-10)
    quiet = db <= -32
    crossings = np.count_nonzero(np.diff(np.signbit(frames), axis=1), axis=1) * sr / size
    # Loại âm hữu thanh nhỏ, âm xát sát chữ và nền nhiễu đều. Chỉ nối hai
    # khoảng lặng qua tiếng gió, không nối qua âm tiết hay phụ âm ngắn.
    airy = (crossings > 1600) & (db > -59) & (db < -19)
    gaps = []
    for a, b in _runs(quiet | airy):
        if a == 0 or b == len(frames) or b - a < 10:
            continue
        breath = _possible_breath(db[a:b], airy[a:b], quiet[a:b], crossings[a:b])
        intervals = [(a, b)] if breath else [(a + i, a + j) for i, j in _runs(quiet[a:b]) if j - i >= 10]
        for i, j in intervals:
            gaps.append({"start_ms": round(i * size * 1000 / sr), "end_ms": round(j * size * 1000 / sr), "breath": breath})
    return gaps


def _review_pauses(m: dict, item: dict, row: dict) -> None:
    """Mốc VAD là thời gian video. Khoảng chèn và khoảng đo đều theo WAV đã căn."""
    start = round(item["start"] * 1000)
    allowed = [(round(a * 1000) - start, round(b * 1000) - start) for a, b in row.get("source_breaks", [])]
    allowed.extend((a, b) for a, b in item.get("inserted_ms", []))
    allowed.sort()
    previous = None
    for pause in m["pauses"]:
        a, b = pause["start_ms"], pause["end_ms"]
        # Đo phần giao với hợp các khoảng, không trừ hai lần phần VAD đã dàn.
        covered, cursor = 0, a
        for left, right in allowed:
            if left >= b:
                break
            covered += max(0, min(b, right) - max(cursor, left))
            cursor = max(cursor, right)
        extra = b - a - covered
        pause.update(covered_ms=covered, excess_ms=extra, video_ms=start + a)
        minutes, remainder = divmod(start + a, 60000)
        at = f"{minutes:02d}:{remainder / 1000:06.3f}"
        if pause["breath"] and extra >= 450:
            m["issues"].append(f"Có thể có tiếng lấy hơi lúc {at} trong khoảng nghỉ {b-a} ms.")
        elif extra > 650:
            m["issues"].append(f"Nghỉ giữa câu {b-a} ms lúc {at}, dư {extra} ms. Kiểm tra vị trí ngắt.")
        elif (previous and 350 <= extra <= 650 and 350 <= previous["excess_ms"] <= 650
              and 80 <= a - previous["end_ms"] <= 450 and not previous["breath"] and not pause["breath"]):
            m["issues"].append(f"Hai nhịp nghỉ sát nhau lúc {at}. Nghe xem có ngập ngừng.")
        previous = pause


def measure(wav, sr: int, item: dict, entry: dict, cfg: dict) -> dict:
    duration = len(wav) / sr
    if not duration or not np.isfinite(wav).all():
        raise ValueError("WAV trống hoặc có mẫu không hợp lệ.")
    # Đo riêng WAV giọng, không bị tiếng nhạc làm sai cao độ và khoảng lặng.
    pauses = _pauses(wav, sr)
    gap_ms = max((p["end_ms"] - p["start_ms"] for p in pauses), default=0)
    level = rms_db(wav)
    f0, spread, _ = prosody.fast_yin_stats(wav, sr) if 1.5 <= duration <= 30 else (0., 0., 0.)
    target = prosody.transfer_energy_db(-23., item, cfg)
    gain = max(.20, min(4.5, 10 ** ((target - level) / 20)))
    tail = rms_db(wav[-max(1, int(sr * .025)):]) - level
    syllables = entry.get("syllables") or 0
    secs = max(.1, duration - item.get("internal_pause_ms", 0) / 1000)
    return {"duration": round(duration, 3), "pause_ms": gap_ms, "pauses": pauses, "pitch_hz": f0, "pitch_spread": spread,
            "tail_db": round(tail, 1), "level_db": round(level + 20 * math.log10(gain), 1),
            "rate": round(syllables / secs, 2) if syllables >= 6 else None, "issues": []}


def review(work: Path, timeline: list, rows: list, index: dict, cfg: dict | None = None) -> dict:
    """Đánh dấu bằng số đo cụ thể. Một tín hiệu khác thường chưa chứng minh giọng đọc sai."""
    by_id = {r["id"]: r for r in rows}
    measured, skipped = {}, []
    prev = None
    for item in sorted(timeline, key=lambda t: t["start"]):
        sid = item["id"]
        row = by_id.get(sid)
        if not item.get("file") or not row:
            skipped.append(sid)
            prev = None
            continue
        try:
            path = (work / item["file"]).resolve()
            if path.parent not in (work.resolve() / "tts", work.resolve() / "tts_fit") or path.suffix != ".wav":
                raise ValueError("WAV nằm ngoài thư mục giọng đọc.")
            samples, sr = read_wav(path)
            m = measure(samples, sr, item, index.get(str(sid), {}), cfg or {})
        except (OSError, ValueError, RuntimeError, ArithmeticError) as exc:
            log.warning("Không đo được nhịp đọc câu %s. %s", sid, exc)
            skipped.append(sid)
            prev = None
            continue
        measured[str(sid)] = m
        issues = m["issues"]
        if m["level_db"] < -52:
            issues.append("Giọng rất nhỏ hoặc gần như im lặng.")
            prev = None
            continue
        if m["duration"] >= 3.5 and m["pitch_hz"] and m["pitch_spread"] < 1.05:
            issues.append(f"Cao độ ít thay đổi trong {m['duration']:g} giây. Nghe lại điểm nhấn.")
        _review_pauses(m, item, row)
        if m["duration"] >= .65 and m["tail_db"] > -5:
            issues.append("Âm cuối còn lớn sát mép WAV. Nghe xem có bị cụt tiếng.")
        if m["rate"] and not 2.25 <= m["rate"] <= 7.25:
            issues.append(f"Nhịp đọc khoảng {m['rate']:g} âm tiết/giây. Kiểm tra tốc độ.")
        if prev and not item.get("is_anchor") and rhythm.same_passage(prev, row):
            old = measured[str(prev["id"])]
            left = prev["id"]
            if old["rate"] and m["rate"] and max(old["rate"], m["rate"]) > min(old["rate"], m["rate"]) * 1.5:
                issues.append(f"Nhịp đổi từ {old['rate']:g} sang {m['rate']:g} âm tiết/giây sau câu #{left}.")
            if old["pitch_hz"] and m["pitch_hz"]:
                shift = 12 * math.log2(m["pitch_hz"] / old["pitch_hz"])
                if 4.5 < abs(shift) < 11:
                    issues.append(f"Cao độ đổi {shift:+.1f} bán cung sau câu #{left}.")
            level_jump = m["level_db"] - old["level_db"]
            if abs(level_jump) > 4:
                issues.append(f"Mức giọng ước tính đổi {level_jump:+.1f} dB sau câu #{left}.")
        prev = row
    ids = [int(k) for k, v in measured.items() if v["issues"]]
    return {"version": VERSION, "by_id": measured, "ids": ids, "skipped": skipped}
