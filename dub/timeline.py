"""Giai đoạn 6 — Đồng bộ dòng thời gian linh hoạt (Dynamic Timeline Alignment).

Cho phép các câu trong cùng một khối (giữa hai mốc quan trọng) tự mượn thời gian của nhau
(cả mượn xuôi lẫn mượn ngược vào khoảng trống dư) thay vì ép câu dài đọc quá nhanh và câu ngắn
đọc quá chậm, đồng thời GIỮ CỐ ĐỊNH tuyệt đối các mốc quan trọng:
  - Chuyển cảnh / chuyển slide / đổi màn hình code (nhận diện trực tiếp từ video.mp4 bằng FFmpeg)
  - Chuyển ý / khoảng nghỉ dài có chủ đích (topic_shift hoặc khoảng nghỉ gốc >= anchor_pause)
  - Đổi người nói (nếu có trường `speaker`) và mốc đầu/cuối video
"""

from __future__ import annotations

import itertools
import math
import re
import subprocess
from pathlib import Path

from dub.utils import (
    ffmpeg_exe,
    file_stamp,
    log,
    media_duration,
    read_json,
    read_optional_json,
    write_json,
)
from dub.vad import classify_pause, source_gap, speech_slot

PAUSE_VERSION = 1


# ---------------------------------------------------------------- nhận diện mốc quan trọng (anchors)

def _merge_scene_times(times: list[float], min_interval: float) -> list[float]:
    """Gộp các khung chuyển tiếp liên tiếp trong cùng một cú chuyển cảnh (vd 206.5, 207.0 -> 206.5)."""
    merged: list[float] = []
    for t in sorted(times):
        if not merged or t - merged[-1] >= min_interval:
            merged.append(round(t, 3))
    return merged


def _select_adaptive_scenes(scored: list[tuple[float, float]], threshold: float, min_interval: float,
                            duration: float = 0.0, adaptive: bool = True,
                            fallback_floor: float = 0.06) -> tuple[list[float], float]:
    """Chọn các mốc chuyển cảnh từ danh sách (pts_time, scene_score).

    Nếu ngưỡng chính (vd 0.18) bắt quá ít mốc trên video slide nền tối / chia sẻ màn hình,
    tự động hạ dần ngưỡng xuống fallback_floor (vd 0.06) mà vẫn khống chế trần tránh nhiễu.
    """
    primary = _merge_scene_times([t for t, sc in scored if sc >= threshold], min_interval)
    if not adaptive or fallback_floor >= threshold or not scored:
        return primary, threshold

    eff_dur = duration if duration > 0 else max((t for t, _ in scored), default=0.0)
    min_expected = max(3, int(eff_dur / 180.0)) if eff_dur >= 60.0 else 1
    if len(primary) >= min_expected:
        return primary, threshold

    max_allowed = max(45, int(eff_dur / 15.0)) if eff_dur >= 60.0 else 15
    target_n = max(4, int(eff_dur / 90.0)) if eff_dur >= 60.0 else 2
    steps = sorted({round(x, 3) for x in (0.12, 0.09, 0.07, fallback_floor) if fallback_floor <= x < threshold},
                   reverse=True)
    best_events = primary
    best_thr = threshold
    for thr in steps:
        cand = _merge_scene_times([t for t, sc in scored if sc >= thr], min_interval)
        if len(cand) > max_allowed:
            continue
        if len(cand) >= target_n:
            return cand, thr
        if len(cand) > len(best_events):
            best_events, best_thr = cand, thr
    return best_events, best_thr


def detect_scene_changes(video_path: Path, cfg: dict | None = None) -> list[float]:
    """Phát hiện các mốc chuyển cảnh / chuyển slide trong video bằng bộ lọc scene của FFmpeg (1 lượt quét)."""
    c = cfg or {}
    if not c.get("scene_detect", True) or not video_path.exists():
        return []
    threshold = float(c.get("scene_threshold", 0.18))
    adaptive = bool(c.get("scene_adaptive", True))
    fallback_floor = min(threshold, max(0.02, float(c.get("scene_fallback_threshold", 0.06))))
    scan_floor = fallback_floor if adaptive else threshold
    fps = float(c.get("scene_fps", 2.0))
    min_interval = float(c.get("scene_min_interval", 1.5))
    vf = f"fps={fps:g},scale=240:-1,select='gte(scene,{scan_floor:.3f})',metadata=print:file=-"
    try:
        res = subprocess.run(
            [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(video_path), "-vf", vf, "-f", "null", "-"],
            check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("Không phát hiện chuyển cảnh được (%s); dùng mốc khoảng nghỉ.", exc)
        return []
    if res.returncode != 0:
        return []
    scored: list[tuple[float, float]] = []
    cur_t: float | None = None
    for line in res.stdout.splitlines():
        mt = re.search(r"pts_time:([\d.]+)", line)
        if mt:
            cur_t = float(mt.group(1))
        ms = re.search(r"lavfi\.scene_score=([\d.]+)", line)
        if ms and cur_t is not None:
            scored.append((cur_t, float(ms.group(1))))
            cur_t = None
    if not scored and res.stderr:
        # Fallback nếu định dạng log chỉ in pts_time (tương thích showinfo)
        scored = [(float(x), threshold) for x in re.findall(r"pts_time:([\d.]+)", res.stderr)]
    try:
        vid_dur = media_duration(video_path)
    except Exception:  # noqa: BLE001
        vid_dur = 0.0
    merged, used_thr = _select_adaptive_scenes(
        scored, threshold=threshold, min_interval=min_interval,
        duration=vid_dur, adaptive=adaptive, fallback_floor=fallback_floor,
    )
    if used_thr < threshold and merged:
        log.info("Video ít biến thiên điểm ảnh (slide nền tối): tự hạ ngưỡng chuyển cảnh %.2f -> %.2f (%d mốc).",
                 threshold, used_thr, len(merged))
    return merged


def find_anchors(sentences: list[dict], scene_times: list[float] | None = None,
                 cfg: dict | None = None) -> set[int]:
    """Trả về tập `id` của các câu là mốc cố định (anchor) không được dịch chuyển tự do."""
    if not sentences:
        return set()
    c = cfg or {}
    anchor_pause = float(c.get("anchor_pause", 1.2))
    scene_pre = float(c.get("scene_pre_window", 0.35))
    scene_post = float(c.get("scene_post_window", 0.65))
    scenes = sorted(scene_times or [])

    anchors: set[int] = {sentences[0]["id"]}
    for i in range(1, len(sentences)):
        prev, cur = sentences[i - 1], sentences[i]
        if cur.get("anchor"):
            anchors.add(cur["id"])
            continue
        if cur.get("speaker") is not None and prev.get("speaker") is not None and cur["speaker"] != prev["speaker"]:
            anchors.add(cur["id"])
            continue
        orig_gap = max(0.0, float(cur["start"]) - float(prev["end"]))
        if orig_gap >= anchor_pause or prev.get("pause_type") == "topic_shift":
            anchors.add(cur["id"])
            continue
        # Chuyển cảnh / slide rơi sát giữa câu trước và đầu câu hiện tại -> ghim mốc câu hiện tại
        lo = float(prev["end"]) - scene_pre
        hi = float(cur["start"]) + scene_post
        if any(lo <= st <= hi for st in scenes):
            anchors.add(cur["id"])
    return anchors


def scene_config(c: dict) -> dict:
    """Chữ ký dùng chung khi tạo và khi đối chiếu mốc chuyển cảnh đã lưu."""
    return {
        "scene_detect": bool(c.get("scene_detect", True)),
        "scene_threshold": float(c.get("scene_threshold", 0.18)),
        "scene_adaptive": bool(c.get("scene_adaptive", True)),
        "scene_fallback_threshold": float(c.get("scene_fallback_threshold", 0.06)),
        "scene_fps": float(c.get("scene_fps", 2.0)),
        "scene_min_interval": float(c.get("scene_min_interval", 1.5)),
    }


def run_anchors(work: Path, sentences: list[dict], cfg: dict | None = None, *, save: bool = True) -> dict:
    """Phát hiện và lưu bộ nhớ đệm các mốc chuyển cảnh + câu anchor vào work/anchors.json."""
    c = cfg or {}
    video_path = work / "video.mp4"
    cache_path = work / "anchors.json"
    vid_sig = file_stamp(video_path) if video_path.exists() else None
    scene_cfg_sig = scene_config(c)
    scene_times: list[float] | None = None
    old = None
    if cache_path.exists():
        try:
            old = read_json(cache_path)
            if old.get("video_sig") == vid_sig and old.get("scene_cfg") == scene_cfg_sig:
                scene_times = list(old.get("scene_times") or [])
        except Exception:  # noqa: BLE001
            scene_times = None
    if scene_times is None:
        scene_times = detect_scene_changes(video_path, c)
    anchors = sorted(find_anchors(sentences, scene_times, c))
    data = {
        "video_sig": vid_sig,
        "scene_cfg": scene_cfg_sig,
        "scene_times": scene_times,
        "anchor_ids": anchors,
    }
    if save and old != data:
        write_json(cache_path, data)
    log.info("Mốc cố định (GĐ 6): %d chuyển cảnh từ video -> ghim %d/%d mốc anchor.",
             len(scene_times), len(anchors), len(sentences))
    return data


def prepare_timing_rows(work: Path, rows: list[dict], cfg: dict, *, save: bool = True,
                        cached_only: bool = False) -> list[dict]:
    """Dùng chung mốc cho ngữ điệu và căn giờ, không ghi mốc tự động vào bản dịch."""
    source = {s["id"]: s for s in read_optional_json(work / "sentences.json", [])}
    prepared = []
    for row in sorted(rows, key=lambda r: r["start"]):
        # Bản dịch cũ có thể thiếu thông tin nhịp nghỉ và người nói.
        orig = source.get(row["id"], {})
        meta = {k: orig[k] for k in ("pause_after", "pause_type", "speaker", "anchor") if k in orig}
        prepared.append({**meta, **row})
    if cfg.get("dynamic_timeline"):
        if cached_only:
            scenes = read_optional_json(work / "anchors.json", {}).get("scene_times", [])
            fixed = find_anchors(prepared, scenes if cfg.get("scene_detect", True) else [], cfg)
        else:
            fixed = set(run_anchors(work, prepared, cfg, save=save)["anchor_ids"])
        for row in prepared:
            if row["id"] in fixed:
                row["anchor"] = True
    return prepared


# ---------------------------------------------------------------- giải tối ưu phân bổ trong từng khối (PAVA)

def _pava_isotonic(targets: list[float], lo: list[float], hi: list[float]) -> list[float]:
    """Giải bài toán hồi quy đơn điệu có cận (Bounded Pool Adjacent Violators):
    tìm x[0] <= x[1] <= ... <= x[n-1] với lo[k] <= x[k] <= hi[k] tối thiểu hóa sum((x[k] - targets[k])^2).
    """
    n = len(targets)
    if n == 0:
        return []
    # Bước 1: làm chặt cận để đảm bảo tập khả thi đơn điệu (lo tăng dần, hi giảm ngược)
    eff_lo = list(lo)
    eff_hi = list(hi)
    for k in range(1, n):
        eff_lo[k] = max(eff_lo[k], eff_lo[k - 1])
    for k in range(n - 2, -1, -1):
        eff_hi[k] = min(eff_hi[k], eff_hi[k + 1])
    for k in range(n):
        eff_lo[k] = min(eff_lo[k], eff_hi[k])

    # Bước 2: PAVA cổ điển trên các khối [l..r] với giá trị bị kẹp vào [max(eff_lo[l..r]), min(eff_hi[l..r])]
    blocks: list[list[float | int]] = []  # [start_idx, end_idx, sum_y, count, block_lo, block_hi, val]
    for k in range(n):
        blo, bhi = eff_lo[k], eff_hi[k]
        val = min(bhi, max(blo, targets[k]))
        blocks.append([k, k, targets[k], 1, blo, bhi, val])
        while len(blocks) >= 2 and float(blocks[-2][6]) > float(blocks[-1][6]) + 1e-9:
            b2 = blocks.pop()
            b1 = blocks[-1]
            b1[1] = b2[1]
            b1[2] = float(b1[2]) + float(b2[2])
            b1[3] = int(b1[3]) + int(b2[3])
            b1[4] = max(float(b1[4]), float(b2[4]))
            b1[5] = min(float(b1[5]), float(b2[5]))
            mean_v = float(b1[2]) / int(b1[3])
            blo_m, bhi_m = float(b1[4]), float(b1[5])
            b1[6] = min(bhi_m, max(blo_m, mean_v)) if blo_m <= bhi_m else bhi_m

    out = [0.0] * n
    for b in blocks:
        s_i, e_i, val = int(b[0]), int(b[1]), float(b[6])
        for k in range(s_i, e_i + 1):
            out[k] = val
    return out


def _solve_block_speeds(durs: list[float], slots: list[float], avail_speech: float,
                        max_speed: float, hard_max: float) -> list[float]:
    """Phân bổ tốc độ tăng nhẹ đồng đều khi tổng thời lượng khối vượt khung khối.

    Ưu tiên tăng tốc các câu tự thân đã vượt khung (d_k > slot_k) trước để tránh tua nhanh oan
    câu ngắn; nếu vẫn chưa đủ mới chia đều phần tốc độ nhỏ cho cả khối.
    """
    n = len(durs)
    speeds = [1.0] * n
    total_d = sum(durs)
    if total_d <= avail_speech + 1e-6 or total_d <= 1e-6:
        return speeds

    # Pha 1: chỉ tăng tốc các câu dài hơn khung gốc của chính nó (tối đa max_speed)
    over_idx = [k for k in range(n) if durs[k] > slots[k] + 0.02 and durs[k] > 0]
    if over_idx:
        fixed_d = sum(durs[k] for k in range(n) if k not in over_idx)
        over_d = sum(durs[k] for k in over_idx)
        budget_over = avail_speech - fixed_d
        if budget_over > 0.05:
            need_v = over_d / budget_over
            if need_v <= max_speed:
                for k in over_idx:
                    speeds[k] = max(1.0, need_v)
                return speeds
            for k in over_idx:
                speeds[k] = max_speed

    # Pha 2: vẫn dư thời lượng -> phân bổ đều phần tăng tốc còn thiếu trên cả khối trong [1.0, max_speed]
    cur_dur = sum(durs[k] / speeds[k] for k in range(n))
    if cur_dur <= avail_speech + 1e-6:
        return speeds
    need_all = total_d / max(avail_speech, 1e-3)
    if need_all <= max_speed:
        return [max(1.0, need_all) if d > 0 else 1.0 for d in durs]

    # Pha 3: vượt cả max_speed -> nâng dần tối đa tới hard_max
    cap = min(hard_max, need_all)
    return [max(1.0, cap) if d > 0 else 1.0 for d in durs]


def borrow_limit(cfg: dict) -> float:
    qc = cfg.get("qc") or {}
    return min(float(cfg.get("max_borrow_sec", 1.2)), float(qc.get("max_borrow_offset_ms", 1200)) / 1000)


def _limit_borrow(starts, durations, speeds, gaps, block_start, block_end, borrow, limit):
    """Tìm đoạn không thể xếp đúng biên mượn giờ. Tăng nhẹ tốc độ câu gây dồn rồi giải PAVA."""
    if len(starts) < 2 or max(speeds) > limit:
        return
    earliest = block_start
    first = 0
    for i in range(len(starts)):
        if i and earliest <= starts[i] - borrow:
            first = i
            earliest = starts[i] - borrow
        earliest += durations[i] / speeds[i]
        last = i + 1 == len(starts)
        deadline = block_end if last else starts[i+1] + borrow - gaps[i]
        if earliest > deadline + .0005:
            # Xử lý câu dài vượt khung nhiều nhất trước. Giữ nguyên trần tốc độ QC.
            def excess(k):
                end = block_end if k+1 == len(starts) else starts[k+1] - gaps[k]
                return durations[k] / speeds[k] - (end - starts[k])

            for k in sorted(range(first, i+1), key=excess, reverse=True):
                if durations[k] <= 0 or speeds[k] >= limit or excess(k) <= 0:
                    continue
                old = durations[k] / speeds[k]
                target = max(.001, old - (earliest - deadline) - .002)
                speeds[k] = min(limit, max(1.02, durations[k] / target))
                earliest -= old - durations[k] / speeds[k]
                if earliest <= deadline:
                    break
        if not last:
            earliest += gaps[i]

    # Khi tăng tốc câu phía trước, phần thời gian tiết kiệm có thể bị
    # chặn bởi biên mượn sớm của câu ở giữa. Kiểm tra lại từ đầu khối.
    def earliest_schedule(rates):
        times = [block_start]
        for j, gap in enumerate(gaps):
            ready = times[j] + durations[j] / rates[j] + gap
            if ready > starts[j + 1] + borrow + 1e-9:
                return None
            times.append(max(ready, starts[j + 1] - borrow))
        if times[-1] + durations[-1] / rates[-1] > block_end + 1e-9:
            return None
        return times

    if limit <= 1.0 or earliest_schedule(speeds) is not None:
        return
    # Câu dài đã chạm trần. Kiểm tra xem các câu kề có thể hỗ trợ trong
    # giới hạn QC không. Nếu vô nghiệm, giữ cách xếp cũ để QC báo lỗi.
    earliest_starts = earliest_schedule([limit] * len(starts))
    if earliest_starts is None:
        return

    # Đi ngược từ cuối khối, chỉ tăng tốc phần còn thiếu trước mỗi hạn.
    deadline = block_end
    for i in reversed(range(len(starts))):
        room = deadline - earliest_starts[i]
        if durations[i] / speeds[i] > room + 1e-9:
            speeds[i] = min(limit, max(1.02, durations[i] / room))
        if i:
            latest = min(starts[i] + borrow, deadline - durations[i] / speeds[i])
            deadline = latest - gaps[i - 1]


def dynamic_place(sentences: list[dict], durations: dict[int, float], total: float, cfg: dict,
                  anchors: set[int] | None = None, *, initial_cursor: float = 0.0) -> list[dict]:
    """Đặt các câu theo Giai đoạn 6 (Dynamic Timeline Alignment):
      - Giữ cố định mốc anchor (chuyển slide/cảnh, chuyển ý, đầu/cuối video).
      - Trong mỗi khối giữa hai anchor, phân bổ linh hoạt thời gian (mượn xuôi & mượn ngược)
        bằng hồi quy đơn điệu PAVA để giữ tối đa số câu ở tốc độ tự nhiên 1.00x, 0 chồng lấn.
    """
    if not sentences:
        return []
    max_speed = float(cfg.get("max_speed", 1.15))
    hard_max = float(cfg.get("hard_max_speed", 1.45))
    min_atempo = float(cfg.get("min_atempo", 0.90))
    slow_ratio = float(cfg.get("slow_ratio", 0.90))
    max_drift = float(cfg.get("max_drift", 1.0))
    qc = cfg.get("qc") or {}
    max_borrow = borrow_limit(cfg)
    max_spill = cfg.get("max_spill")
    anchor_set = set(anchors) if anchors is not None else find_anchors(sentences, [], cfg)
    anchor_set.add(sentences[0]["id"])

    # Chia thành các khối liên tiếp bắt đầu tại mỗi anchor
    blocks: list[list[int]] = []
    for idx, s in enumerate(sentences):
        if idx == 0 or s["id"] in anchor_set:
            blocks.append([idx])
        else:
            blocks[-1].append(idx)

    # Tính trước khoảng nghỉ thông minh sau từng câu
    n_all = len(sentences)
    gaps_after: list[float] = []
    for i, s in enumerate(sentences):
        nxt = total if i + 1 >= n_all else float(sentences[i + 1]["start"])
        orig_gap = max(0.0, nxt - float(s["end"]))
        gaps_after.append(source_gap(s, orig_gap, cfg))

    cursor = initial_cursor
    out: list[dict] = []

    for b_idx, idxs in enumerate(blocks):
        m = len(idxs)
        is_last_block = (b_idx + 1 >= len(blocks))
        first_s = sentences[idxs[0]]
        last_s = sentences[idxs[-1]]
        block_start = max(float(first_s["start"]), cursor)
        next_anchor_start = total if is_last_block else float(sentences[blocks[b_idx + 1][0]]["start"])
        end_gap = 0.0 if is_last_block else gaps_after[idxs[-1]]
        block_end = max(block_start + 0.05, next_anchor_start - end_gap)
        if max_spill is not None:
            # Câu cuối khối không lấn quá xa sau mốc kết thúc gốc trước chuyển cảnh/slide kế tiếp
            spill_ceil = float(last_s["end"]) + float(max_spill)
            if spill_ceil > block_start + 0.05:
                block_end = min(block_end, spill_ceil)

        durs = [float(durations.get(sentences[i]["id"], 0.0)) for i in idxs]
        slots = [max(0.0, float(sentences[i]["end"]) - float(sentences[i]["start"])) for i in idxs]
        orig_starts = [float(sentences[i]["start"]) for i in idxs]
        inner_gaps = [gaps_after[idxs[k]] for k in range(m - 1)]
        gaps_sum = sum(inner_gaps)
        avail_speech = max(0.05, (block_end - block_start) - gaps_sum)

        # Bước 1: tính tốc độ khối (1.0x nếu tổng thời lượng khối vừa vặn)
        speeds = _solve_block_speeds(durs, slots, avail_speech, max_speed, hard_max)
        _limit_borrow(orig_starts, durs, speeds, inner_gaps, block_start, block_end,
                      max_borrow, min(max_speed, float(qc.get("max_speed", 1.15))))
        eff_durs = [durs[k] / speeds[k] if durs[k] > 0 else 0.0 for k in range(m)]

        # Kiểm tra trần khối nếu vẫn vượt block_end: cho phép trượt tối đa max_drift (nếu không phải khối cuối)
        total_eff = sum(eff_durs) + gaps_sum
        hard_block_end = total if is_last_block else (next_anchor_start + max_drift - end_gap)
        if block_start + total_eff > block_end + 1e-4:
            if block_start + total_eff <= hard_block_end + 1e-4:
                block_end = block_start + total_eff
            else:
                avail_hard = max(0.05, (hard_block_end - block_start) - gaps_sum)
                need_hard = sum(durs) / avail_hard
                cap = min(hard_max, max(1.0, need_hard))
                speeds = [max(speeds[k], cap) if durs[k] > 0 else 1.0 for k in range(m)]
                eff_durs = [durs[k] / speeds[k] if durs[k] > 0 else 0.0 for k in range(m)]
                block_end = max(hard_block_end, block_start + sum(eff_durs) + gaps_sum)

        # Bước 2: giải PAVA để tối ưu mốc bắt đầu từng câu trong khối (mượn xuôi & mượn ngược)
        cum = [0.0] * m
        for k in range(1, m):
            cum[k] = cum[k - 1] + eff_durs[k - 1] + inner_gaps[k - 1]
        targets = [orig_starts[k] - cum[k] for k in range(m)]
        lo = [0.0] * m
        hi = [0.0] * m
        max_x_end = block_end - eff_durs[-1] - cum[-1]
        for k in range(m):
            if k == 0:
                # Câu đầu khối (anchor) ghim sát block_start
                lo[k] = block_start
                hi[k] = block_start
            else:
                lo[k] = max(block_start, orig_starts[k] - max_borrow - cum[k])
                hi[k] = min(max_x_end, orig_starts[k] + max_borrow - cum[k])
                if lo[k] > hi[k] + 1e-9:
                    # Nếu cận mượn quá hẹp so với ràng buộc không chồng lấn/cuối khối, mở về khoảng khả thi
                    lo[k] = block_start
                    hi[k] = max(block_start, max_x_end)

        xs = _pava_isotonic(targets, lo, hi)
        starts = [xs[k] + cum[k] for k in range(m)]

        # Bước 3: giãn chậm nhẹ (0.90x) CHỈ khi sau khi mượn thời gian vẫn còn khoảng trống lớn trước câu kế
        if 0.5 < min_atempo < 0.99:
            for k in range(m):
                d = durs[k]
                if d <= 0 or speeds[k] > 1.001 or slots[k] < 2.0:
                    continue
                nxt_bound = (starts[k + 1] - inner_gaps[k]) if k + 1 < m else block_end
                avail_k = nxt_bound - starts[k]
                spoken = speech_slot(sentences[idxs[k]])
                if d < spoken * slow_ratio:
                    # Khi nguồn đã có nghỉ giữa câu, phần thời gian có tiếng
                    # đã trừ nhịp đó. Không trừ thêm 8% lần nữa ở cuối câu.
                    reserve_break = cfg.get("smart_pause") and sentences[idxs[k]].get("source_break_ms")
                    target_dur = min(avail_k, spoken if reserve_break else spoken * 0.92)
                    if target_dur > d * 1.03:
                        speeds[k] = max(min_atempo, d / target_dur)
                        eff_durs[k] = d / speeds[k]

        # Bước 4: xuất timeline entries bảo đảm đơn điệu tuyệt đối (0 chồng lấn)
        for k in range(m):
            s = sentences[idxs[k]]
            d = durs[k]
            st = max(starts[k], cursor)
            spd = speeds[k]
            notes: list[str] = []
            if d <= 0:
                out.append({
                    "id": s["id"], "start": round(st, 3), "end": round(st, 3), "speed": 1.0,
                    "drift": round(st - float(s["start"]), 3), "notes": ["trống"],
                    "is_anchor": k == 0, "block_end_anchor": k == m - 1, "borrowed_sec": 0.0,
                })
                continue
            en = st + d / spd
            borrowed = st - float(s["start"])
            if k > 0 and abs(borrowed) >= 0.08:
                notes.append(f"mượn {'trễ +' if borrowed > 0 else 'sớm '}{borrowed:.2f}s")
            elif k == 0 and borrowed > 0.05:
                notes.append(f"trễ {borrowed:.2f}s")
            if spd > max_speed + 1e-4:
                notes.append(f"phải đọc nhanh x{spd:.2f} (quá trần)")
            if k == m - 1 and en > hard_block_end + 1e-3:
                notes.append(f"vượt {en - hard_block_end:.2f}s dù đã đọc nhanh x{spd:.2f}")
            out.append({
                "id": s["id"],
                "start": round(st, 3),
                "end": round(en, 3),
                "speed": round(spd, 4),
                "drift": round(max(0.0, borrowed), 3),
                "borrowed_sec": round(borrowed, 3),
                "is_anchor": k == 0,
                "block_end_anchor": k == m - 1,
                "notes": notes,
            })
            gap_k = inner_gaps[k] if k + 1 < m else end_gap
            cursor = en + gap_k

    return out


def balance_pauses(timeline: list[dict], rows: list[dict], cfg: dict, scenes: list[float]) -> None:
    """Chia bớt khoảng trống lớn sang nhịp nghỉ kề sau khi biết độ dài WAV thật."""
    if not cfg.get("dynamic_timeline") or not cfg.get("smart_pause"):
        return
    pause = cfg.get("pause") or {}
    limit = min(.24, borrow_limit(cfg))

    def gap(i):
        return timeline[i+1]["start"] - timeline[i]["start"] - timeline[i]["duration"]

    def move(i, shift, neighbor):
        entry = timeline[i]
        if entry["is_anchor"] or abs(entry["borrowed_sec"]) >= .08 or entry.get("inserted_ms"):
            return
        # Không kéo giãn giữa hai vế đang nối hoặc đẩy khoảng lặng sang một chỗ đã dài.
        kind, _ = classify_pause(0, rows[neighbor]["vi"], pause)
        if kind != "sentence" or rows[neighbor].get("delivery") == "continuation" or gap(neighbor) < 0:
            return
        room = float(pause.get("sentence_max", .60)) - gap(neighbor)
        delta = min(abs(shift), room, limit - abs(entry["borrowed_sec"]))
        if delta < .08 or (shift < 0 and entry["start"] < delta):
            return
        start = entry["start"]
        end = start + entry["duration"]
        offset = math.copysign(delta, shift)
        if any(min(start, start+offset) <= cut <= max(end, end+offset) for cut in scenes):
            return
        if offset > 0 and end + offset > entry["orig_end"]:
            return
        entry["start"] = round(start + offset, 3)
        borrowed = round(entry["start"] - entry["orig_start"], 3)
        entry.update(borrowed_sec=borrowed, drift=max(0., borrowed))
        entry["notes"].append(f"Cân khoảng nghỉ {offset:+.2f}s")

    for i, (left, right) in enumerate(itertools.pairwise(rows)):
        if gap(i) < .75 or not timeline[i]["file"] or not timeline[i+1]["file"]:
            continue
        if left.get("speaker") != right.get("speaker"):
            continue
        original = max(0., right["start"] - left["end"])
        _, target = classify_pause(original, left["vi"], pause)
        edges = (left.get("voice_tail_ms", 0) + right.get("source_head_ms", 0)) / 1000
        keep = max(original + edges, target, left.get("pause_after") or 0., source_gap(left, original, cfg))
        spare = gap(i) - keep
        if spare < .30:
            continue
        # Mỗi phía nhận tối đa nửa phần dư, không di chuyển mốc đầu khối.
        if i and timeline[i-1]["file"]:
            move(i, spare / 2, i-1)
        if i+2 < len(rows) and timeline[i+2]["file"] and left.get("pause_type") != "topic_shift":
            move(i+1, -spare / 2, i+1)


def plan_speed_fixes(rows: list[dict], placed: list[dict], index: dict,
                     total: float, cfg: dict, rate: float) -> dict[int, float | None]:
    """Trả về mục tiêu giây cho câu cần sửa, None cho câu được giải phóng trong cùng khối.

    Chỉ thay gợi ý cũ khi đã mô phỏng thành công trên đúng mốc và khoảng nghỉ.
    """
    if (not cfg.get("dynamic_timeline") or len(rows) != len(placed)
            or any(s["id"] != t["id"] or "is_anchor" not in t for s, t in zip(rows, placed))):
        return {}
    limit = min(float(cfg.get("max_speed", 1.15)), float((cfg.get("qc") or {}).get("max_speed", 1.15)))

    def fits(a: int, b: int, durs: dict[int, float]) -> bool:
        # Kèm mốc kế tiếp để bộ căn giữ đúng giới hạn cuối khối và khoảng nghỉ.
        anchors = {rows[b]["id"]} if b < len(rows) else set()
        start = float(placed[a].get("start", rows[a]["start"]))
        trial = dynamic_place(rows[a:b+1], durs, total, cfg, anchors, initial_cursor=start)
        return all(t["speed"] <= limit for t in trial[:b-a])

    starts = [i for i, t in enumerate(placed) if i == 0 or t["is_anchor"]] + [len(rows)]
    plan = {}
    for a, b in itertools.pairwise(starts):
        block = rows[a:b]
        if len(block) < 2 or not all(t.get("speed", 1) > limit + .0005 for t in placed[a:b]):
            continue
        entries = {s["id"]: index.get(str(s["id"])) or {} for s in block}
        durs = {sid: e.get("duration", 0) for sid, e in entries.items()}
        if not all(durs.values()):
            continue
        if fits(a, b, durs):
            continue  # Báo cáo cũ không tái hiện được với thiết lập hiện tại.

        # Thử giảm theo từng âm tiết, ưu tiên câu vượt khung nhiều nhất.
        excess = {s["id"]: durs[s["id"]] - (s["end"] - s["start"]) for s in block}
        edits = {}
        for sid in sorted(excess, key=excess.get, reverse=True):
            original = durs[sid]
            n = entries[sid].get("syllables") or round(original * rate)
            if excess[sid] <= 0 or n <= 2:
                continue
            # Không xén quá phần vượt khung (làm tròn lên một âm tiết).
            hi = min(n - 2, math.ceil(excess[sid] * rate), math.floor(original * rate - 1))
            if hi < 1:
                continue
            durs[sid] = original - hi / rate
            if not fits(a, b, durs):
                edits[sid] = durs[sid]
                continue
            lo = 1
            while lo < hi:
                mid = (lo + hi) // 2
                durs[sid] = original - mid / rate
                if fits(a, b, durs):
                    hi = mid
                else:
                    lo = mid + 1
            edits[sid] = original - lo / rate
            plan.update({i: edits.get(i) for i in entries})
            break
    return plan
