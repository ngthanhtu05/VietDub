"""Gói xuất bản YouTube tự động (`publish-pack`): metadata sẵn sàng copy-paste
(`out/youtube_meta.txt` & `out/youtube_meta.json`) gồm tiêu đề gợi ý, mô tả ghi nguồn chuẩn,
Chapters tự động từ anchors/timeline, bộ Tags (<500 ký tự) và mẫu bình luận ghim.
"""

from __future__ import annotations

import re
from pathlib import Path

from dub.utils import log, read_json, write_json

ROOT = Path(__file__).resolve().parent.parent


def _fmt_chap(sec: float) -> str:
    s = max(0, int(round(sec)))
    h, rem = divmod(s, 3600)
    m, sec_i = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec_i:02d}" if h else f"{m:02d}:{sec_i:02d}"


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
    raw: list[str] = ["việt hóa", "lồng tiếng tiếng việt"]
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


def _parse_time_val(val) -> float | None:
    """Đọc mốc thời gian dạng số giây (125.5) hoặc chuỗi 'MM:SS' / 'H:MM:SS' / '125s'."""
    if isinstance(val, (int, float)):
        return float(val) if val >= 0 else None
    s = str(val or "").strip().lower().rstrip("s")
    if not s:
        return None
    if ":" in s:
        parts = s.split(":")
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            return None
        if len(nums) == 2:
            return nums[0] * 60.0 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]
        return None
    try:
        v = float(s)
        return v if v >= 0 else None
    except ValueError:
        return None


def export_publish_prompt(work: Path, root: Path | None = None, max_chapters: int = 6) -> dict:
    """Xuất 1 prompt gọn chứa lời thoại Việt kèm timestamp để ChatGPT/Claude biên tập Metadata YouTube."""
    from dub.translate import load_prompt, render
    from dub.tts import effective_text

    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rows = read_json(tr_path)
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    tl_path = work / "timeline.json"
    tl_by = {t["id"]: t for t in read_json(tl_path)} if tl_path.exists() else {}

    lines: list[str] = []
    for r in sorted(rows, key=lambda x: float(x.get("start", 0.0))):
        t = tl_by.get(r["id"]) or {}
        st = float(t.get("start", r.get("start", 0.0)))
        vi = effective_text(r, shortened).strip()
        if vi:
            lines.append(f"[{_fmt_chap(st)}] (#{r['id']}) {vi}")
    transcript = "\n".join(lines)
    if len(transcript) > 45000:
        transcript = transcript[:45000] + "\n[...lời thoại dài đã được rút gọn phần cuối...]"

    orig_chaps = _parse_orig_chapters(str(meta.get("description") or ""))
    orig_chap_str = "\n".join(f"- {_fmt_chap(sec)} {lbl}" for sec, lbl in orig_chaps) if orig_chaps else "(không có)"
    dur_val = float(meta.get("duration") or 0.0)
    if dur_val <= 0 and rows:
        dur_val = max(float(r.get("end", 0.0)) for r in rows)

    prompts_dir = (root / "prompts") if (root and (root / "prompts" / "publish.md").exists()) else (ROOT / "prompts")
    prompt_text = render(
        load_prompt("publish", prompts_dir),
        title=str(meta.get("title") or work.name),
        channel=str(meta.get("channel") or "(không rõ)"),
        duration=f"{_fmt_chap(dur_val)} ({int(round(dur_val))} giây)",
        orig_chapters=orig_chap_str,
        max_chapters=str(max(3, int(max_chapters))),
        transcript=transcript,
    )
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = manual_dir / "publish_prompt.txt"
    reply_path = manual_dir / "publish_reply.txt"
    prompt_path.write_text(prompt_text, encoding="utf-8")
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")
    return {"prompt_path": prompt_path, "reply_path": reply_path, "prompt_text": prompt_text}


def parse_publish_llm_payload(raw_text: str, total_dur: float = 0.0, max_chapters: int = 6) -> dict:
    """Đọc và chuẩn hóa JSON xuất bản từ ChatGPT/Claude/Gemini/Ollama thành cấu trúc an toàn cho publish-pack."""
    from dub.llm import parse_json

    data = parse_json(raw_text)
    if not isinstance(data, dict):
        raise ValueError("JSON xuất bản phải là một object {...}.")

    titles = [
        _clean_short_title(str(t), 85)
        for t in (data.get("titles") or [])
        if str(t or "").strip()
    ][:6]
    summary = " ".join(str(data.get("summary") or "").split()).strip()
    pinned = " ".join(str(data.get("pinned_comment") or "").split()).strip()

    parsed_chaps: list[tuple[float, str]] = []
    for c in (data.get("chapters") or []):
        if not isinstance(c, dict):
            continue
        sec = _parse_time_val(c.get("time") if "time" in c else c.get("timestamp"))
        title = _clean_short_title(str(c.get("title") or ""), 68)
        if sec is not None and title and (total_dur <= 0 or sec <= total_dur - 5.0):
            parsed_chaps.append((sec, title))
    parsed_chaps.sort(key=lambda x: x[0])
    chapters: list[dict] = []
    for idx_c, (sec, title) in enumerate(parsed_chaps):
        t_sec = 0.0 if idx_c == 0 else sec
        if chapters and t_sec - chapters[-1]["time"] < 10.0:
            continue
        chapters.append({"time": round(t_sec, 1), "timestamp": _fmt_chap(t_sec), "title": title})
        if len(chapters) >= max(3, int(max_chapters)):
            break

    tags: list[str] = []
    seen_t: set[str] = set()
    used_len = 0
    for raw_tag in (data.get("tags") or []):
        clean = " ".join(str(raw_tag or "").split()).strip(",")
        low = clean.lower()
        if not clean or low in seen_t or len(clean) > 40:
            continue
        add_len = len(clean) + (2 if tags else 0)
        if used_len + add_len > 460:
            break
        seen_t.add(low)
        tags.append(clean)
        used_len += add_len

    if not any([titles, summary, chapters, tags, pinned]):
        raise ValueError("JSON xuất bản không chứa trường hợp lệ nào (titles, chapters, summary, tags...).")

    return {
        "titles": titles,
        "summary": summary,
        "chapters": chapters,
        "tags": tags,
        "pinned_comment": pinned,
    }


def generate_youtube_meta(work: Path, max_chapters: int = 6, llm_pack: dict | None = None) -> dict:
    """Sinh file youtube_meta.txt và youtube_meta.json sẵn sàng đăng YouTube Studio (tự ưu tiên dữ liệu LLM nếu có)."""
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rows = read_json(work / "translated.json")
    timeline = read_json(work / "timeline.json") if (work / "timeline.json").exists() else [
        {"id": r["id"], "start": r["start"], "duration": max(0.0, r["end"] - r["start"])} for r in rows
    ]
    anchors = read_json(work / "anchors.json") if (work / "anchors.json").exists() else None
    phonemes = read_json(work / "phonemes.json") if (work / "phonemes.json").exists() else None
    terms_audit = read_json(work / "terms_audit.json") if (work / "terms_audit.json").exists() else None
    llm_path = work / "out" / "publish_llm.json"
    if llm_pack is None and llm_path.exists():
        try:
            llm_pack = read_json(llm_path)
        except Exception:  # noqa: BLE001
            llm_pack = None
    lp = llm_pack if isinstance(llm_pack, dict) else {}

    orig_title = str(meta.get("title") or work.name).strip()
    channel = str(meta.get("channel") or "").strip()
    url = str(meta.get("url") or f"https://www.youtube.com/watch?v={work.name}").strip()

    chapters = (
        lp["chapters"][:max_chapters]
        if (isinstance(lp.get("chapters"), list) and len(lp["chapters"]) >= 2)
        else extract_chapters(timeline, rows, anchors=anchors, meta=meta, max_chapters=max_chapters)
    )
    tags = (
        lp["tags"]
        if (isinstance(lp.get("tags"), list) and lp["tags"])
        else extract_tags(meta, rows, phonemes=phonemes, terms_audit=terms_audit)
    )

    # Ưu tiên tóm tắt từ LLM publish -> profile.json -> ghép 2–3 câu đầu của bản dịch
    profile_p = work / "profile.json"
    prof_sum = str((read_json(profile_p) if profile_p.exists() else {}).get("summary") or "").strip()
    opening = (
        str(lp.get("summary") or "").strip()
        or prof_sum
        or " ".join(str(r.get("vi") or "").strip() for r in rows[:3] if r.get("vi")).strip()
    )
    if len(opening) > 480:
        opening = _clean_short_title(opening, 480)

    if isinstance(lp.get("titles"), list) and lp["titles"]:
        title_options = list(lp["titles"])
    else:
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
    pinned_comment = str(lp.get("pinned_comment") or "").strip() or (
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
        "source": "llm" if lp else "heuristic",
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


def apply_publish_llm(work: Path, raw_text: str, max_chapters: int = 6) -> dict:
    """Nhập JSON xuất bản từ ChatGPT/Claude vào out/publish_llm.json và tạo lại youtube_meta.txt/json."""
    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch và chạy pipeline trước.")
    rows_list = read_json(tr_path)
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    total_dur = float(meta.get("duration") or 0.0) or max((float(r.get("end", 0.0)) for r in rows_list), default=0.0)
    parsed = parse_publish_llm_payload(raw_text, total_dur=total_dur, max_chapters=max_chapters)
    out_dir = work / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "publish_llm.json", parsed)
    return run_publish_pack(work, max_chapters=max_chapters)


def run_publish_pack(work: Path, max_chapters: int = 6, cfg_translate: dict | None = None,
                     root: Path | None = None, use_llm: bool = False) -> dict:
    """Tạo gói xuất bản YouTube: out/youtube_meta.txt và out/youtube_meta.json."""
    if not (work / "translated.json").exists():
        raise FileNotFoundError(f"Chưa thấy {work / 'translated.json'}. Hãy dịch và chạy pipeline trước.")
    llm_pack: dict | None = None
    if use_llm and cfg_translate:
        from dub.llm import make_client
        from dub.translate import uses_llm

        if uses_llm(cfg_translate):
            meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
            rows = read_json(work / "translated.json")
            total_dur = float(meta.get("duration") or 0.0) or max((float(r.get("end", 0.0)) for r in rows), default=0.0)
            exp = export_publish_prompt(work, root=root or ROOT, max_chapters=max_chapters)
            client = make_client(cfg_translate)
            log.info("Biên tập Metadata & Chapters YouTube bằng %s...", client.name)
            raw_reply = client.generate(exp["prompt_text"])
            llm_pack = parse_publish_llm_payload(raw_reply, total_dur=total_dur, max_chapters=max_chapters)
            (work / "out").mkdir(parents=True, exist_ok=True)
            write_json(work / "out" / "publish_llm.json", llm_pack)
    meta_pack = generate_youtube_meta(work, max_chapters=max_chapters, llm_pack=llm_pack)
    log.info("Đã tạo gói xuất bản YouTube (%s): %s (%d chapters, %d tags).",
             meta_pack.get("source", "heuristic"), meta_pack["txt_path"],
             len(meta_pack["chapters"]), len(meta_pack["tags"]))
    return {"meta": meta_pack}
