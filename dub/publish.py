"""Gói xuất bản YouTube tự động (`publish-pack`):
  1. Tạo metadata sẵn sàng copy-paste (`out/youtube_meta.txt` & `out/youtube_meta.json`):
     tiêu đề gợi ý, mô tả ghi nguồn chuẩn, Chapters tự động từ anchors/timeline, bộ Tags (<500 ký tự)
     và mẫu bình luận ghim.
  2. Tự chọn các đoạn cao trào (dựa trên GĐ 7 prosody + từ khóa/con số đắt) và xuất 1–3 video
     YouTube Shorts dọc 9:16 (1080x1920, 35–58 giây) có nền mờ sang trọng + phụ đề tiếng Việt burn-in.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from dub.utils import ffmpeg_exe, log, read_json, write_json


def _fmt_chap(sec: float) -> str:
    s = max(0, int(round(sec)))
    h, rem = divmod(s, 3600)
    m, sec_i = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec_i:02d}" if h else f"{m:02d}:{sec_i:02d}"


def _fmt_ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _clean_short_title(text: str, max_len: int = 58) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip()).strip(".,;:—–- ")
    if len(t) <= max_len:
        return t
    cut = t[:max_len]
    for sep in (". ", "? ", "! ", ", ", " "):
        idx = cut.rfind(sep)
        if idx >= int(max_len * 0.45):
            return cut[:idx].strip(".,;: ") + "..."
    return cut.rstrip() + "..."


def _parse_orig_chapters(description: str) -> list[tuple[float, str]]:
    """Trích mốc Chapters có sẵn trong mô tả gốc của YouTube (nếu video gốc có ghi)."""
    out: list[tuple[float, str]] = []
    for line in (description or "").splitlines():
        m = re.match(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\s+(.+?)\s*$", line)
        if not m:
            continue
        h = int(m.group(1) or 0)
        sec = h * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        label = m.group(4).strip(" -–—:")
        if label:
            out.append((float(sec), label))
    return out if len(out) >= 3 else []


def extract_chapters(timeline: list[dict], rows: list[dict], anchors: dict | None = None,
                     meta: dict | None = None, max_chapters: int = 6) -> list[dict]:
    """Tạo danh sách Chapters hợp chuẩn YouTube (bắt đầu từ 00:00, >= 3 mốc, cách nhau >= 10s)."""
    by_id = {r["id"]: r for r in rows}
    items = sorted([t for t in timeline if t.get("id") in by_id], key=lambda x: float(x.get("start", 0.0)))
    if not items:
        return [{"time": 0.0, "timestamp": "00:00", "title": "Giới thiệu"}]

    total = float((meta or {}).get("duration") or 0.0)
    if total <= 0:
        last = items[-1]
        total = float(last.get("start", 0.0)) + float(last.get("duration", 0.0))

    # Nếu video gốc có sẵn Chapters trong mô tả, ưu tiên bám đúng mốc đó và lấy tựa Việt tương ứng
    orig_chaps = _parse_orig_chapters(str((meta or {}).get("description") or ""))
    if orig_chaps:
        selected: list[dict] = []
        for idx_c, (sec, orig_lbl) in enumerate(orig_chaps[: max(3, max_chapters + 2)]):
            t_sec = 0.0 if idx_c == 0 else sec
            if selected and t_sec - selected[-1]["time"] < 10.0:
                continue
            # Tìm câu Việt gần mốc thời gian nhất làm gợi ý phụ nếu mô tả gốc quá ngắn
            title = orig_lbl
            selected.append({"time": round(t_sec, 1), "timestamp": _fmt_chap(t_sec), "title": _clean_short_title(title, 68)})
        if len(selected) >= 3:
            return selected

    anchor_ids = set((anchors or {}).get("anchor_ids") or [])
    min_gap = max(25.0, min(150.0, total / max(3, max_chapters)))
    # Luôn mở đầu tại 00:00
    first_vi = _clean_short_title(str(by_id[items[0]["id"]].get("vi") or "Giới thiệu"), 56)
    chapters: list[dict] = [{"time": 0.0, "timestamp": "00:00", "title": f"Giới thiệu — {first_vi}"}]

    # Ưu tiên các câu là mốc anchor (chuyển cảnh/slide hoặc nghỉ dài), sau đó lấp đều nếu ít anchor
    cands = [it for it in items[1:] if it["id"] in anchor_ids]
    if len(cands) < 2:
        cands = items[1:]

    for it in cands:
        if len(chapters) >= max_chapters:
            break
        st = float(it.get("start", 0.0))
        if st < max(15.0, min_gap * 0.6) or total - st < 15.0:
            continue
        if st - chapters[-1]["time"] < min_gap * 0.72:
            continue
        vi = _clean_short_title(str(by_id[it["id"]].get("vi") or ""), 64)
        if vi:
            chapters.append({"time": round(st, 1), "timestamp": _fmt_chap(st), "title": vi})

    # Đảm bảo tối thiểu 3 mốc nếu video đủ dài (>= 45s)
    if len(chapters) < 3 and total >= 45.0:
        for frac in (0.35, 0.70):
            target_t = total * frac
            if any(abs(c["time"] - target_t) < 12.0 for c in chapters):
                continue
            near = min(items, key=lambda it: abs(float(it.get("start", 0.0)) - target_t))
            st = float(near.get("start", 0.0))
            if st >= 12.0 and all(abs(c["time"] - st) >= 10.0 for c in chapters):
                chapters.append({
                    "time": round(st, 1), "timestamp": _fmt_chap(st),
                    "title": _clean_short_title(str(by_id[near["id"]].get("vi") or ""), 64),
                })
        chapters.sort(key=lambda c: c["time"])
    return chapters


def extract_tags(meta: dict, rows: list[dict], phonemes: dict | None = None,
                 terms_audit: dict | None = None, max_chars: int = 460) -> list[str]:
    """Tổng hợp bộ thẻ Tags YouTube (< 500 ký tự) từ tiêu đề, kênh và thuật ngữ chuyên môn nổi bật."""
    raw: list[str] = ["việt hóa", "lồng tiếng tiếng việt", "công nghệ", "lập trình"]
    channel = str(meta.get("channel") or "").strip()
    if channel:
        raw.append(channel)
    if terms_audit and terms_audit.get("items"):
        for it in terms_audit["items"][:16]:
            term = str(it.get("term") or "").strip()
            if len(term) >= 2:
                raw.append(term)
    if phonemes:
        for k in list(phonemes.keys())[:15]:
            if len(str(k).strip()) >= 2:
                raw.append(str(k).strip())
    # Trích thêm từ khóa viết hoa / công nghệ từ tiêu đề
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9.+#-]{1,}", str(meta.get("title") or "")):
        if len(tok) >= 2 and tok.lower() not in {"the", "and", "for", "with", "how", "why", "all", "your", "from", "into"}:
            raw.append(tok)

    seen: set[str] = set()
    tags: list[str] = []
    used = 0
    for tag in raw:
        clean = " ".join(tag.split()).strip(",")
        low = clean.lower()
        if not clean or low in seen or len(clean) > 40:
            continue
        add_len = len(clean) + (2 if tags else 0)
        if used + add_len > max_chars:
            break
        seen.add(low)
        tags.append(clean)
        used += add_len
    return tags


def generate_youtube_meta(work: Path, max_chapters: int = 6) -> dict:
    """Sinh file youtube_meta.txt và youtube_meta.json sẵn sàng đăng YouTube Studio."""
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rows = read_json(work / "translated.json")
    timeline = read_json(work / "timeline.json") if (work / "timeline.json").exists() else [
        {"id": r["id"], "start": r["start"], "duration": max(0.0, r["end"] - r["start"])} for r in rows
    ]
    anchors = read_json(work / "anchors.json") if (work / "anchors.json").exists() else None
    phonemes = read_json(work / "phonemes.json") if (work / "phonemes.json").exists() else None
    terms_audit = read_json(work / "terms_audit.json") if (work / "terms_audit.json").exists() else None

    orig_title = str(meta.get("title") or work.name).strip()
    channel = str(meta.get("channel") or "").strip()
    url = str(meta.get("url") or f"https://www.youtube.com/watch?v={work.name}").strip()

    chapters = extract_chapters(timeline, rows, anchors=anchors, meta=meta, max_chapters=max_chapters)
    tags = extract_tags(meta, rows, phonemes=phonemes, terms_audit=terms_audit)

    # Tóm tắt ngắn 2–3 câu đầu tiên của bản dịch làm mô tả nội dung
    opening = " ".join(str(r.get("vi") or "").strip() for r in rows[:3] if r.get("vi")).strip()
    if len(opening) > 260:
        opening = _clean_short_title(opening, 260)

    title_options = [
        _clean_short_title(f"[Việt Hóa] {orig_title}", 72),
        _clean_short_title(f"{orig_title} (Lồng Tiếng Việt)", 72),
    ]
    if channel:
        title_options.append(_clean_short_title(f"[Việt Hóa] {orig_title} — {channel}", 75))

    chap_text = "\n".join(f"{c['timestamp']} {c['title']}" for c in chapters)
    chan_line = f"Kênh gốc: @{channel}\n" if channel else ""
    description = (
        f"Bản dịch & lồng tiếng tiếng Việt (phi thương mại, phục vụ học tập và chia sẻ kiến thức).\n\n"
        f"Video gốc: {url}\n"
        f"{chan_line}"
        f"\nTóm tắt:\n{opening}\n\n"
        f"Mốc thời gian (Chapters):\n{chap_text}\n\n"
        f"Lưu ý bản quyền: Mọi bản quyền nội dung gốc thuộc về tác giả và kênh gốc. "
        f"Nếu chủ sở hữu có yêu cầu gỡ bỏ, vui lòng liên hệ qua email trong phần Giới thiệu kênh.\n"
    )
    pinned_comment = (
        "Bản Việt hóa đã có đầy đủ phụ đề Việt–Anh. Bạn thấy nội dung trong video này có điểm nào "
        "áp dụng ngay được vào công việc không, và giọng đọc/bản dịch có chỗ nào cần chỉnh cứ góp ý bên dưới nhé!"
    )

    out_dir = work / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    txt_content = (
        "=== GỢI Ý TIÊU ĐỀ ===\n"
        + "\n".join(f"{i + 1}. {t}" for i, t in enumerate(title_options))
        + "\n\n=== MÔ TẢ (COPY DÁN VÀO YOUTUBE STUDIO) ===\n"
        + description
        + "\n=== TAGS (< 500 KÝ TỰ) ===\n"
        + ", ".join(tags)
        + "\n\n=== GỢI Ý BÌNH LUẬN GHIM ===\n"
        + pinned_comment
        + "\n"
    )
    txt_path = out_dir / "youtube_meta.txt"
    txt_path.write_text(txt_content, encoding="utf-8")

    data = {
        "video_id": work.name,
        "original_title": orig_title,
        "channel": channel,
        "url": url,
        "titles": title_options,
        "description": description,
        "chapters": chapters,
        "tags": tags,
        "pinned_comment": pinned_comment,
        "txt_path": str(txt_path),
    }
    write_json(out_dir / "youtube_meta.json", data)
    return data


# ---------------------------------------------------------------- tự chọn & cắt YouTube Shorts 9:16

_HOOK_RE = re.compile(
    r"(?:\d[\d.,]*\s*(?:%|phần trăm|nghìn|triệu|tỷ|PR|lỗi|cách|bước)|"
    r"vì sao|tại sao|bí quyết|cấm|điên rồ|khủng khiếp|quan trọng|sai lầm|sự thật|nhưng thực tế)",
    re.IGNORECASE,
)


def pick_short_highlights(timeline: list[dict], rows: list[dict], prosody: dict | None = None,
                          anchors: dict | None = None, count: int = 2,
                          min_dur: float = 35.0, max_dur: float = 58.0) -> list[dict]:
    """Chọn ra 1–3 đoạn cao trào (35–58 giây, không chồng lấn) giàu cảm xúc/thông tin để làm YouTube Shorts."""
    by_id = {r["id"]: r for r in rows}
    items = sorted([t for t in timeline if t.get("id") in by_id and t.get("duration", 0) > 0],
                   key=lambda x: float(x["start"]))
    if not items or count <= 0:
        return []
    p_segs = (prosody or {}).get("segments") or {}
    anchor_ids = set((anchors or {}).get("anchor_ids") or [])
    n = len(items)

    candidates: list[dict] = []
    for i in range(n):
        start_t = float(items[i]["start"])
        # Gom cửa sổ liên tiếp sao cho thời lượng nằm trong [min_dur, max_dur]
        j = i
        while j < n:
            end_t = float(items[j]["start"]) + float(items[j]["duration"])
            dur = end_t - start_t
            if dur > max_dur:
                break
            if dur >= min_dur:
                window = items[i : j + 1]
                # Chấm điểm độ cuốn: năng lượng/cảm xúc GĐ 7 + hook câu hỏi/con số + mốc anchor + mật độ lời
                score = 0.0
                if items[i]["id"] in anchor_ids:
                    score += 2.0
                if i == 0:
                    score += 0.8
                speech_sum = 0.0
                max_gap = 0.0
                for k_idx, it in enumerate(window):
                    sid = it["id"]
                    vi = str(by_id[sid].get("vi") or "")
                    speech_sum += float(it.get("duration", 0.0))
                    if k_idx + 1 < len(window):
                        g = float(window[k_idx + 1]["start"]) - (float(it["start"]) + float(it["duration"]))
                        max_gap = max(max_gap, g)
                    ps = p_segs.get(str(sid)) or {}
                    style = ps.get("style", "neutral")
                    if style == "excited":
                        score += 1.6
                    elif style == "question":
                        score += 1.1
                    score += max(0.0, float(ps.get("rel_energy_db", 0.0))) * 0.25
                    score += min(1.5, float(ps.get("f0_std_st", 0.0)) * 0.12)
                    if _HOOK_RE.search(vi):
                        score += 1.2
                    if vi.endswith(("?", "!")):
                        score += 0.4
                    if it.get("manual_review"):
                        score -= 1.0
                # Ưu tiên đoạn gọn mạch, ít khoảng chết > 2.5s và sát thời lượng đẹp 45–52s
                density = speech_sum / max(dur, 1.0)
                score += density * 3.0
                if max_gap > 2.5:
                    score -= (max_gap - 2.5) * 1.5
                score -= abs(dur - 48.0) * 0.05
                # Chọn câu tiêu đề cuốn nhất trong đoạn (>= 5 từ, ưu tiên câu có con số/hook/?/!)
                texts = [str(by_id[it["id"]].get("vi") or "").strip() for it in window]
                subst = [tx for tx in texts if len(tx.split()) >= 5]
                hook_pick = next((tx for tx in subst if _HOOK_RE.search(tx)), None) or next(
                    (tx for tx in subst if tx.endswith(("?", "!"))), None
                ) or (subst[0] if subst else (texts[0] if texts else ""))
                candidates.append({
                    "start": round(max(0.0, start_t - 0.15), 2),
                    "end": round(end_t + 0.25, 2),
                    "duration": round(dur + 0.4, 2),
                    "score": round(score, 2),
                    "sentence_ids": [it["id"] for it in window],
                    "hook": _clean_short_title(hook_pick, 54),
                })
            j += 1

    # Fallback cho video ngắn < min_dur: lấy toàn bộ video nếu >= 15s
    if not candidates:
        st0 = max(0.0, float(items[0]["start"]) - 0.15)
        en0 = float(items[-1]["start"]) + float(items[-1]["duration"]) + 0.25
        if en0 - st0 >= 12.0:
            en0 = min(en0, st0 + max_dur)
            return [{
                "index": 1, "start": round(st0, 2), "end": round(en0, 2), "duration": round(en0 - st0, 2),
                "score": 1.0, "sentence_ids": [it["id"] for it in items if float(it["start"]) < en0],
                "hook": _clean_short_title(str(by_id[items[0]["id"]].get("vi") or ""), 54),
            }]
        return []

    # Chọn top `count` đoạn không chồng lấn (cách nhau ít nhất 10s)
    candidates.sort(key=lambda c: c["score"], reverse=True)
    picked: list[dict] = []
    for cand in candidates:
        if any(not (cand["end"] + 10.0 <= p["start"] or cand["start"] >= p["end"] + 10.0) for p in picked):
            continue
        picked.append(cand)
        if len(picked) >= count:
            break
    picked.sort(key=lambda c: c["start"])
    for idx_p, p in enumerate(picked, 1):
        p["index"] = idx_p
    return picked


def _wrap_vi_lines(text: str, max_chars: int = 34) -> str:
    """Ngắt dòng phụ đề Shorts gọn đẹp (tối đa ~2 dòng) bằng ký hiệu \\N của ASS."""
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        trial = " ".join([*cur, w])
        if cur and len(trial) > max_chars:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return r"\N".join(lines[:3])


def _esc_ass(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def write_short_ass(clip: dict, rows: dict[int, dict], timeline: list[dict], ass_path: Path,
                    header_title: str = "") -> None:
    """Tạo file phụ đề ASS chuẩn 1080x1920 cho YouTube Shorts (tiêu đề trên + phụ đề chữ to rõ bên dưới)."""
    clip_start = float(clip["start"])
    clip_end = float(clip["end"])
    clip_dur = max(0.5, clip_end - clip_start)
    sid_set = set(clip.get("sentence_ids") or [])
    items = [t for t in timeline if t["id"] in sid_set and t.get("duration", 0) > 0]

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Sub,Arial,54,&H00FFFFFF,&H0000FFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4.5,2,2,64,64,340,1\n"
        "Style: Title,Arial,50,&H003BD4FF,&H00FFFFFF,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,1,4.0,2,8,70,70,220,1\n"
        "Style: Badge,Arial,36,&H00FFFFFF,&H00FFFFFF,&H00381DE1,&H00381DE1,-1,0,0,0,100,100,1,0,3,12,0,8,70,70,145,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = [
        f"Dialogue: 1,0:00:00.00,{_fmt_ass_time(clip_dur)},Badge,,0,0,0,,VIỆT HÓA"
    ]
    if header_title:
        t_wrapped = _wrap_vi_lines(_esc_ass(header_title), max_chars=28)
        events.append(f"Dialogue: 1,0:00:00.00,{_fmt_ass_time(clip_dur)},Title,,0,0,0,,{t_wrapped}")

    for k, it in enumerate(items):
        st = max(0.0, float(it["start"]) - clip_start)
        en = min(clip_dur, float(it["start"]) + float(it["duration"]) - clip_start)
        if k + 1 < len(items):
            nxt_st = max(0.0, float(items[k + 1]["start"]) - clip_start)
            en = min(en, max(st + 0.25, nxt_st - 0.04))
        if en <= st + 0.05:
            continue
        vi = str((rows.get(it["id"]) or {}).get("vi") or "").strip()
        if not vi:
            continue
        # Với câu dài > 16 từ, tách thành 2 nhịp hiển thị phụ đề cho thoáng mắt trên điện thoại
        words = vi.split()
        if len(words) > 16 and (en - st) >= 3.2:
            mid_w = len(words) // 2
            # Ưu tiên tách tại dấu phẩy gần giữa
            comma_pos = [idx_w for idx_w, w in enumerate(words) if w.endswith((",", ";", ".", "?", "!")) and 4 <= idx_w <= len(words) - 4]
            if comma_pos:
                mid_w = min(comma_pos, key=lambda idx_w: abs(idx_w - mid_w)) + 1
            part1, part2 = " ".join(words[:mid_w]), " ".join(words[mid_w:])
            split_t = st + (en - st) * (len(part1) / max(1, len(part1) + len(part2)))
            events.append(f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(split_t)},Sub,,0,0,0,,{_wrap_vi_lines(_esc_ass(part1))}")
            events.append(f"Dialogue: 0,{_fmt_ass_time(split_t)},{_fmt_ass_time(en)},Sub,,0,0,0,,{_wrap_vi_lines(_esc_ass(part2))}")
        else:
            events.append(f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(en)},Sub,,0,0,0,,{_wrap_vi_lines(_esc_ass(vi))}")

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render_short_clip(work: Path, clip: dict, out_path: Path, rows: dict[int, dict],
                      timeline: list[dict]) -> Path:
    """Xuất 1 clip YouTube Shorts dọc 1080x1920 (nền mờ + khung 16:9 nét ở giữa + phụ đề ASS burn-in)."""
    src_mp4 = work / "out" / "dubbed.mp4"
    if not src_mp4.exists():
        raise FileNotFoundError(f"Chưa thấy {src_mp4}. Hãy chạy pipeline xuất dubbed.mp4 trước.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path = out_path.with_suffix(".ass")
    write_short_ass(clip, rows, timeline, ass_path, header_title=str(clip.get("hook") or ""))

    start = float(clip["start"])
    dur = max(1.0, float(clip["end"]) - start)
    fc = (
        "[0:v]split=2[bg_in][fg_in];"
        "[bg_in]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "gblur=sigma=24,eq=brightness=-0.12[bg];"
        "[fg_in]scale=1080:-2[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2-40,ass={ass_path.name}[vout]"
    )
    cmd = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src_mp4.resolve()),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "0:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(out_path.name),
    ]
    res = subprocess.run(cmd, cwd=str(out_path.parent), capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg lỗi khi xuất Shorts {out_path.name}:\n{res.stderr.strip()}")
    return out_path


def run_publish_pack(work: Path, shorts_count: int = 2, render_shorts: bool = True,
                     max_chapters: int = 6) -> dict:
    """Tạo trọn bộ gói xuất bản YouTube: youtube_meta.txt/json + 1–3 clip YouTube Shorts dọc 9:16."""
    trans_path = work / "translated.json"
    if not trans_path.exists():
        raise FileNotFoundError(f"Chưa thấy {trans_path}. Hãy dịch và chạy pipeline trước.")
    rows_list = read_json(trans_path)
    rows_by_id = {r["id"]: r for r in rows_list}
    timeline = read_json(work / "timeline.json") if (work / "timeline.json").exists() else [
        {"id": r["id"], "start": r["start"], "duration": max(0.0, r["end"] - r["start"])} for r in rows_list
    ]
    prosody = read_json(work / "prosody.json") if (work / "prosody.json").exists() else None
    anchors = read_json(work / "anchors.json") if (work / "anchors.json").exists() else None

    meta_pack = generate_youtube_meta(work, max_chapters=max_chapters)
    highlights = pick_short_highlights(timeline, rows_list, prosody=prosody, anchors=anchors,
                                       count=max(0, int(shorts_count)))
    shorts_dir = work / "out" / "shorts"
    rendered: list[dict] = []
    if render_shorts and highlights and (work / "out" / "dubbed.mp4").exists():
        shorts_dir.mkdir(parents=True, exist_ok=True)
        for clip in highlights:
            mp4_out = shorts_dir / f"short_{clip['index']:02d}.mp4"
            log.info("Xuất YouTube Short %d/%d (%.1fs–%.1fs, %.0fs): %s",
                     clip["index"], len(highlights), clip["start"], clip["end"], clip["duration"], clip["hook"])
            render_short_clip(work, clip, mp4_out, rows_by_id, timeline)
            rendered.append({**clip, "file": mp4_out.relative_to(work).as_posix(), "path": str(mp4_out)})
        write_json(shorts_dir / "shorts.json", rendered)
    else:
        rendered = highlights

    log.info("Đã tạo gói xuất bản YouTube: %s (%d chapters, %d tags, %d Shorts).",
             meta_pack["txt_path"], len(meta_pack["chapters"]), len(meta_pack["tags"]), len(rendered))
    return {"meta": meta_pack, "shorts": rendered}
