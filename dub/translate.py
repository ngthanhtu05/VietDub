"""Khâu 4 — dịch tự nhiên: hồ sơ video, dịch theo khối có ngữ cảnh, lượt biên tập, rút gọn.

`sentences.json` và `translated.json` dùng chung khóa `id`; không bao giờ gộp hay tách câu.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Callable

from dub.llm import LLMError, parse_json
from dub.utils import log, read_json, write_json

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- dữ liệu dùng chung

def load_glossary(path: Path) -> list[dict]:
    if not path or not Path(path).exists():
        return []
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if row.get("en"):
                rows.append({"en": row["en"], "vi": row.get("vi", ""), "doc_la": row.get("doc_la", "")})
    return rows


def glossary_paths(root: Path, topic: str | None = None) -> list[Path]:
    """Danh sách file glossary theo thứ tự ưu tiên: glossary.csv của người dùng trước, rồi glossaries/<topic>.csv."""
    paths = [root / "glossary.csv"]
    if topic:
        for raw in re.split(r"[,;]+", str(topic)):
            name = raw.strip()
            if not name:
                continue
            cand = Path(name)
            if not cand.exists():
                cand = root / "glossaries" / (name if name.endswith(".csv") else f"{name}.csv")
            if cand.exists():
                if cand not in paths:
                    paths.append(cand)
            else:
                log.warning("Không tìm thấy glossary chủ đề '%s' (mong đợi tại %s).", name, cand)
    return paths


def load_glossaries(root: Path, topic: str | None = None) -> list[dict]:
    """Nạp và gộp glossary.csv cùng các glossary theo chủ đề (glossary.csv được ưu tiên cao nhất)."""
    merged, seen = [], set()
    for p in glossary_paths(root, topic):
        for row in load_glossary(p):
            k = row["en"].lower()
            if k not in seen:
                seen.add(k)
                merged.append(row)
    return merged


def load_pronunciation(root: Path) -> list[dict]:
    """Nạp từ điển phát âm pronunciation.csv (cột term, doc_la) dùng riêng cho chuẩn hóa TTS."""
    path = root / "pronunciation.csv"
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            term = row.get("term") or row.get("en") or ""
            doc = row.get("doc_la") or ""
            if term and doc:
                rows.append({"term": term, "doc_la": doc})
    return rows


def load_video_readings(work: Path | None) -> list[dict]:
    """Nạp bảng phiên âm riêng của video từ work/<id>/readings.json (ưu tiên cao nhất)."""
    if not work:
        return []
    path = Path(work) / "readings.json"
    if not path.exists():
        return []
    try:
        data = read_json(path)
    except Exception as exc:  # noqa: BLE001
        log.warning("Không đọc được %s (%s); bỏ qua.", path, exc)
        return []
    rows: list[dict] = []
    if isinstance(data, dict):
        for term, doc in data.items():
            t, d = str(term).strip(), str(doc).strip()
            if t and d:
                rows.append({"term": t, "doc_la": d})
    elif isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            t = str(item.get("term") or item.get("en") or "").strip()
            d = str(item.get("doc_la") or "").strip()
            if t and d:
                rows.append({"term": t, "doc_la": d})
    return rows


def load_ipa_phonemes(root: Path, work: Path | None = None) -> dict[str, str]:
    """Nạp bảng ghi đè IPA tiếng Anh (phonemes_en.csv + tùy chọn work/<id>/phonemes.json) cho VieNeu-TTS.

    Giữ nguyên chữ hoa/thường gốc của khóa (vd YouTube, TensorFlow, URL) để expand_phoneme_keys
    sinh đủ khóa chuẩn hóa của sea-g2p; khóa trong work/phonemes.json luôn ghi đè phonemes_en.csv.
    """
    from dub.textnorm import sanitize_ipa

    # Deduplicate không phân biệt hoa/thường nhưng giữ nguyên key gốc để sea-g2p nhận đúng CamelCase/ALLCAPS
    by_low: dict[str, tuple[str, str]] = {}
    csv_path = root / "phonemes_en.csv"
    if csv_path.exists():
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
        for row in csv.DictReader(lines):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            term = row.get("term") or row.get("en") or ""
            ipa = sanitize_ipa(row.get("ipa") or "")
            if term and ipa:
                by_low[term.lower()] = (term, ipa)
    if work:
        wpath = Path(work) / "phonemes.json"
        if wpath.exists():
            try:
                data = read_json(wpath)
                if isinstance(data, dict):
                    for k, v in data.items():
                        t, ipa = str(k).strip(), sanitize_ipa(str(v))
                        if t and ipa:
                            by_low[t.lower()] = (t, ipa)
            except Exception as exc:  # noqa: BLE001
                log.warning("Không đọc được %s (%s); bỏ qua.", wpath, exc)
    return {orig: ipa for orig, ipa in by_low.values()}


def load_tts_readings(root: Path, topic: str | None = None, work: Path | None = None) -> list[dict]:
    """Gộp cách đọc TTS theo thứ tự ưu tiên: work/readings.json -> glossary.csv -> glossaries/<topic>.csv -> pronunciation.csv."""
    return load_video_readings(work) + load_glossaries(root, topic) + load_pronunciation(root)


def load_prompt(name: str, prompts_dir: Path | None = None) -> str:
    return ((prompts_dir or ROOT / "prompts") / f"{name}.md").read_text(encoding="utf-8")


def render(template: str, **values: str) -> str:
    for key, val in values.items():
        template = template.replace("{" + key + "}", val)
    return template


def glossary_text(user_glossary: list[dict], profile: dict | None = None) -> str:
    lines, seen = [], set()
    for row in user_glossary:
        lines.append(f"- {row['en']} → {row['vi'] or row['en']}")
        seen.add(row["en"].lower())
    for row in (profile or {}).get("glossary") or []:
        en = str(row.get("en", "")).strip()
        if en and en.lower() not in seen:
            note = f" ({row['note']})" if row.get("note") else ""
            lines.append(f"- {en} → {row.get('vi') or en}{note}")
            seen.add(en.lower())
    return "\n".join(lines) or "(không có)"


def profile_text(profile: dict) -> str:
    addr = profile.get("address")
    if isinstance(addr, dict):
        addr = ", ".join(f"{k}: {v}" for k, v in addr.items())
    parts = [
        ("Tóm tắt", profile.get("summary")),
        ("Người nói", profile.get("speaker")),
        ("Người xem", profile.get("audience")),
        ("Giọng điệu", profile.get("tone")),
        ("Xưng hô", addr),
        ("Lưu ý văn phong", profile.get("style_notes")),
    ]
    out = []
    for label, val in parts:
        if isinstance(val, list):
            val = "; ".join(map(str, val))
        if val:
            out.append(f"{label}: {val}")
    return "\n".join(out) or "(không có)"


def items_to_map(data) -> dict[int, str]:
    """Đọc [{"id": .., "vi": ..}] (hoặc bọc trong một object) thành {id: vi}."""
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    out: dict[int, str] = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            sid = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        text = item.get("vi") or item.get("text") or item.get("translation") or ""
        text = " ".join(str(text).split())
        if text:
            out[sid] = text
    return out


def ask_items(client, make_prompt: Callable[[list[dict]], str], items: list[dict], rounds: int = 3) -> dict[int, str]:
    """Gửi một khối câu, nhận lại đúng các id. Câu bị thiếu thì hỏi lại riêng phần thiếu."""
    ids = [it["id"] for it in items]
    got: dict[int, str] = {}
    pending = items
    for _ in range(rounds):
        text = client.generate(make_prompt(pending))  # lỗi mạng, hết hạn mức... thì dừng hẳn
        try:
            answer = items_to_map(parse_json(text))
        except LLMError as exc:
            log.warning("Câu trả lời lỗi (%s), hỏi lại...", exc)
            continue
        got.update({k: v for k, v in answer.items() if k in ids})
        pending = [it for it in items if it["id"] not in got]
        if not pending:
            return got
        log.warning("Thiếu %d/%d câu trong câu trả lời, hỏi lại phần thiếu...", len(pending), len(items))
    if len(pending) > 1:  # chia nhỏ phần còn thiếu
        half = len(pending) // 2
        got.update(ask_items(client, make_prompt, pending[:half], rounds))
        got.update(ask_items(client, make_prompt, pending[half:], rounds))
        return got
    raise LLMError(f"Mô hình không trả về bản dịch cho câu id {pending[0]['id']}")


def _jsonl(rows: list[dict]) -> str:
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)


def _hash(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- bước hồ sơ

def make_profile(client, sentences: list[dict], meta: dict, user_glossary: list[dict], cfg: dict,
                 prompts_dir: Path | None = None) -> dict:
    transcript = "\n".join(s["text"] for s in sentences)
    limit = int(cfg.get("profile_max_chars", 60000))
    if len(transcript) > limit:
        transcript = transcript[:limit] + "\n[...transcript bị cắt bớt...]"
    prompt = render(
        load_prompt("profile", prompts_dir),
        title=meta.get("title", ""), channel=meta.get("channel", ""),
        glossary=glossary_text(user_glossary), transcript=transcript,
    )
    data = parse_json(client.generate(prompt))
    if isinstance(data, list):
        data = data[0] if data else {}
    profile = {
        "summary": data.get("summary", ""),
        "speaker": data.get("speaker", ""),
        "audience": data.get("audience", ""),
        "tone": data.get("tone", ""),
        "address": data.get("address", {}),
        "style_notes": data.get("style_notes", ""),
        "glossary": [g for g in data.get("glossary", []) if isinstance(g, dict) and g.get("en")],
    }
    return profile


def run_profile(work: Path, cfg: dict, root: Path, client=None, topic: str | None = None) -> None:
    from dub.llm import make_client

    client = client or make_client(cfg)
    sentences = read_json(work / "sentences.json")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    glossary = load_glossaries(root, topic)
    log.info("Lập hồ sơ video bằng %s...", client.name)
    profile = make_profile(client, sentences, meta, glossary, cfg, root / "prompts")
    write_json(work / "profile.json", profile)
    log.info("Hồ sơ: %s | xưng hô: %s | %d thuật ngữ. Sửa %s nếu cần rồi chạy lại.",
             profile.get("tone"), profile.get("address"), len(profile["glossary"]), work / "profile.json")


# ---------------------------------------------------------------- dịch và biên tập

def _run_pass(client, template: str, sentences: list[dict], line: Callable[[dict], dict], fixed: dict,
              block_size: int, n_ctx: int, results: dict[str, str], context_from: Callable[[dict], str],
              save: Callable[[], None], label: str, n_lookahead: int = 2) -> None:
    blocks = [sentences[i: i + block_size] for i in range(0, len(sentences), block_size)]
    for bi, block in enumerate(blocks):
        if all(str(s["id"]) in results for s in block):
            continue
        start = bi * block_size
        end = start + len(block)
        prev = sentences[max(0, start - n_ctx): start]
        nxt = sentences[end: end + n_lookahead] if n_lookahead > 0 else []
        previous = "\n".join(f"EN: {s['text']}\nVI: {context_from(s)}" for s in prev) or "(đây là đầu video)"
        upcoming = "\n".join(f"EN: {s['text']}" for s in nxt) or "(đây là cuối video)"

        def make_prompt(subset: list[dict], previous=previous, upcoming=upcoming) -> str:
            return render(template, previous=previous, upcoming=upcoming,
                          sentences=_jsonl([line(s) for s in subset]), **fixed)

        log.info("%s khối %d/%d (%d câu)...", label, bi + 1, len(blocks), len(block))
        got = ask_items(client, make_prompt, block)
        results.update({str(k): v for k, v in got.items()})
        save()


def _syllable_budgets(sentences: list[dict], total: float | None = None, align_cfg: dict | None = None) -> dict[int, int]:
    """Ước lượng số âm tiết tối đa cho từng câu theo khung thời gian để nhắc LLM ngay khi dịch/biên tập."""
    from dub.align import max_syllables, windows

    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.5)
    target = float(ac.get("shorten_target_speed", 1.05))
    min_gap = float(ac.get("min_gap", 0.18))
    ordered = sorted(sentences, key=lambda s: s["start"])
    dur_total = float(total) if total else (max((s["end"] for s in ordered), default=0.0) + 1.0)
    return {
        s["id"]: max_syllables(win, rate, target)
        for s, (_, win) in zip(ordered, windows(ordered, dur_total, min_gap))
    }


def _syllable_ranges(sentences: list[dict], total: float | None = None,
                     align_cfg: dict | None = None) -> dict[int, tuple[int, int]]:
    """Khoảng (min_syllables, max_syllables) mục tiêu để câu vừa đầy nhịp vừa chừa khoảng thở, không bị độn chữ."""
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.5)
    budgets = _syllable_budgets(sentences, total=total, align_cfg=align_cfg)
    out: dict[int, tuple[int, int]] = {}
    for s in sentences:
        sid = s["id"]
        mx = budgets[sid]
        slot = max(0.0, float(s["end"]) - float(s["start"]))
        en_words = len(re.findall(r"[A-Za-z0-9']+", str(s.get("text") or "")))
        if slot < 2.0 or en_words <= 3:
            mn = max(1, min(mx, max(1, round(en_words * 0.9))))
        else:
            # Nhắm >= 65% khung câu gốc (chừa khoảng nghỉ tự nhiên, không ép độn chữ văn viết)
            by_time = round(slot * rate * 0.65)
            by_words = max(2, round(en_words * 1.25))
            mn = min(by_time, by_words, max(2, mx - 3))
            mn = max(2, mn)
        out[sid] = (mn, mx)
    return out


def translate_all(client, sentences: list[dict], profile: dict, user_glossary: list[dict], cfg: dict,
                  cache_path: Path, prompts_dir: Path | None = None,
                  total: float | None = None, align_cfg: dict | None = None) -> list[dict]:
    block = int(cfg.get("block_size", 50))
    n_ctx = int(cfg.get("context_sentences", 5))
    n_look = int(cfg.get("lookahead_sentences", 2))
    fixed = {"profile": profile_text(profile), "glossary": glossary_text(user_glossary, profile)}
    t_tpl = load_prompt("translate", prompts_dir)
    e_tpl = load_prompt("edit", prompts_dir)
    budgets = _syllable_budgets(sentences, total=total, align_cfg=align_cfg)
    key = _hash(sentences, profile, user_glossary, t_tpl, e_tpl, budgets, cfg.get("provider"), cfg.get(cfg.get("provider")))
    cache = read_json(cache_path) if cache_path.exists() else {}
    if cache.get("key") != key:
        cache = {"key": key, "draft": {}, "edited": {}}

    def save() -> None:
        write_json(cache_path, cache)

    draft, edited = cache["draft"], cache["edited"]
    _run_pass(client, t_tpl, sentences,
              lambda s: {"id": s["id"], "sec": round(s["end"] - s["start"], 1),
                         "max_syllables": budgets[s["id"]], "en": s["text"]},
              fixed, block, n_ctx, draft, lambda s: draft.get(str(s["id"]), ""), save, "Dịch", n_look)
    if cfg.get("edit_pass", True):
        _run_pass(client, e_tpl, sentences,
                  lambda s: {"id": s["id"], "max_syllables": budgets[s["id"]],
                             "en": s["text"], "vi": draft[str(s["id"])]},
                  fixed, block, n_ctx, edited, lambda s: edited.get(str(s["id"]), ""), save, "Biên tập", n_look)
    final = edited if cfg.get("edit_pass", True) else draft
    return [
        {"id": s["id"], "start": s["start"], "end": s["end"], "en": s["text"],
         "vi": final[str(s["id"])], "vi_draft": draft[str(s["id"])]}
        for s in sentences
    ]


def run_translate(work: Path, cfg: dict, root: Path, client=None, align_cfg: dict | None = None,
                  topic: str | None = None) -> None:
    from dub.llm import make_client

    sentences = read_json(work / "sentences.json")
    client = client or make_client(cfg)
    profile = read_json(work / "profile.json")
    glossary = load_glossaries(root, topic)
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    log.info("Dịch %d câu bằng %s...", len(sentences), client.name)
    rows = translate_all(client, sentences, profile, glossary, cfg, work / "translate_cache.json", root / "prompts",
                         total=meta.get("duration"), align_cfg=align_cfg)
    write_json(work / "translated.json", rows)
    write_srt_preview(work, rows)
    log.info("Dịch xong. Xem nhanh bản dịch ở %s; sửa tay %s rồi chạy lại nếu cần.",
             work / "out" / "vi_nhap.srt", work / "translated.json")


def write_srt_preview(work: Path, rows: list[dict]) -> None:
    from dub.subtitles import write_srt

    write_srt(work / "out" / "vi_nhap.srt", [(r["start"], r["end"], r["vi"]) for r in rows])


# ---------------------------------------------------------------- rút gọn (gọi từ khâu căn thời gian)

LLM_PROVIDERS = ("gemini", "ollama")


def uses_llm(cfg: dict) -> bool:
    """Gemini/Ollama gọi API hoặc model local; manual là người dùng tự dịch ngoài."""
    return cfg.get("provider", "gemini") in LLM_PROVIDERS


def shorten(client, items: list[dict], profile: dict, prompts_dir: Path | None = None,
            block_size: int = 30) -> dict[int, str]:
    """items: [{"id", "en", "vi", "max_syllables", ...}] -> {id: câu rút gọn}"""
    tpl = load_prompt("shorten", prompts_dir)
    fixed = {"profile": profile_text(profile)}
    out: dict[int, str] = {}
    for i in range(0, len(items), block_size):
        block = items[i: i + block_size]

        def make_prompt(subset: list[dict]) -> str:
            return render(tpl, sentences=_jsonl(subset), **fixed)

        out.update(ask_items(client, make_prompt, block))
    return out


def expand(client, items: list[dict], profile: dict, prompts_dir: Path | None = None,
           block_size: int = 30) -> dict[int, str]:
    """items: [{"id", "en", "vi", "actual_sec", "target_sec", "min_syllables", "max_syllables"}] -> {id: câu đầy đủ hơn}"""
    tpl = load_prompt("expand", prompts_dir)
    fixed = {"profile": profile_text(profile)}
    out: dict[int, str] = {}
    for i in range(0, len(items), block_size):
        block = items[i: i + block_size]

        def make_prompt(subset: list[dict]) -> str:
            return render(tpl, sentences=_jsonl(subset), **fixed)

        out.update(ask_items(client, make_prompt, block))
    return out


def export_duration_retranslate(work: Path, items: list[dict]) -> Path:
    """Xuất danh sách các câu lệch thời lượng nặng (R < 0.75 hoặc R > 1.20) ở chế độ manual để sửa nhanh bằng ChatGPT."""
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    out = manual_dir / "retranslate_duration.txt"
    header = (
        "Hãy chỉnh lại độ dài các câu thuyết minh dưới đây cho khớp thời lượng mục tiêu \"target_sec\" giây "
        "(hiện tại TTS đọc \"actual_sec\" giây):\n"
        "- Với câu action=\"shorten\" (quá dài): viết gọn lại không vượt quá \"max_syllables\" âm tiết.\n"
        "- Với câu action=\"expand\" (quá ngắn): diễn đạt đầy đủ hơn theo đúng ý gốc tiếng Anh (không bịa thêm thông tin), "
        "nằm trong khoảng \"min_syllables\" đến \"max_syllables\" âm tiết.\n"
        "- Giữ nguyên thuật ngữ kỹ thuật, tên riêng và văn nói tự nhiên.\n"
        "- Chỉ trả về mảng JSON hợp lệ: [{\"id\": 1, \"vi\": \"...\"}]\n\n"
        "CÁC CÂU CẦN ĐIỀU CHỈNH THỜI LƯỢNG:\n"
    )
    out.write_text(header + _jsonl(items) + "\n", encoding="utf-8")
    return out


# ---------------------------------------------------------------- dịch thủ công (1 file prompt -> 1 file reply)

MANUAL_FORMAT_READINGS = """ĐỊNH DẠNG TRẢ VỀ:
Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm) gồm 2 khóa:
- "readings": từ điển phiên âm tiếng Việt (chữ thường, có dấu thanh, tách từng âm tiết dễ đọc) cho MỌI từ tiếng Anh, tên riêng, tên hàm/file giữ nguyên trong "vi" (ví dụ "GrokBot": "gờ róc bót", "agent": "ây giừn", "codebase": "cốt bây", "useEffect": "diu i phếch", "AGENTS.md": "ây giừn chấm em đi"). Nếu không có từ tiếng Anh nào thì để {}.
- "sentences": mảng các câu đã dịch đủ mọi "id", giữ nguyên chữ tiếng Anh chuẩn đẹp trong "vi" (để hiện phụ đề).

Ví dụ định dạng:
{
  "readings": {
    "React": "ri ắc",
    "useEffect": "diu i phếch"
  },
  "sentences": [
    {"id": 1, "vi": "..."},
    {"id": 2, "vi": "..."}
  ]
}"""

MANUAL_FORMAT_PHONEMES = """ĐỊNH DẠNG TRẢ VỀ:
Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm) gồm 2 khóa:
- "phonemes": từ điển phiên âm IPA chuẩn Anh-Mỹ (KHÔNG bọc dấu /.../, KHÔNG dùng dấu chấm tách âm tiết) cho MỌI từ tiếng Anh, tên riêng, tên sản phẩm/hàm/gói giữ nguyên trong "vi" để VieNeu-TTS đọc chuẩn và thống nhất 100% cả video (ví dụ "Python": "pˈaɪθən", "YouTube": "juː tˈuːb", "Django": "dʒˈæŋɡoʊ", "TensorFlow": "tˈɛnsɚ flˈoʊ", "pip": "pˈɪp", "URL": "jˌuːˌɑːɹˈɛl"). Nếu không có từ tiếng Anh nào thì để {}.
- "sentences": mảng các câu đã dịch đủ mọi "id", giữ nguyên chữ tiếng Anh chuẩn đẹp trong "vi" (để hiện phụ đề).

Ví dụ định dạng:
{
  "phonemes": {
    "Python": "pˈaɪθən",
    "Django": "dʒˈæŋɡoʊ",
    "pip": "pˈɪp"
  },
  "sentences": [
    {"id": 1, "vi": "..."},
    {"id": 2, "vi": "..."}
  ]
}"""


def _extract_readings(obj) -> dict[str, str]:
    """Trích từ điển phiên âm chữ Việt {"term": "doc_la"} từ object JSON trả về bởi ChatGPT (nếu có)."""
    if not isinstance(obj, dict):
        return {}
    raw = obj.get("readings")
    if not isinstance(raw, dict):
        reserved = {"id", "vi", "en", "text", "translation", "sentences", "items", "phonemes", "ipa"}
        if obj and not (reserved & set(obj.keys())) and all(isinstance(v, str) for v in obj.values()):
            raw = obj
        else:
            return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        term = str(k).strip()
        doc = " ".join(str(v).split())
        if term and doc:
            out[term] = doc
    return out


def _extract_phonemes(obj) -> dict[str, str]:
    """Trích từ điển phiên âm IPA {"term": "ipa"} từ khóa "phonemes" hoặc "ipa" trong JSON."""
    from dub.textnorm import sanitize_ipa

    if not isinstance(obj, dict):
        return {}
    raw = obj.get("phonemes") if isinstance(obj.get("phonemes"), dict) else obj.get("ipa")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        term = str(k).strip()
        ipa = sanitize_ipa(str(v))
        if term and ipa:
            out[term] = ipa
    return out


def parse_manual_full(raw: str) -> tuple[dict[int, str], dict[str, str], dict[str, str]]:
    """Tách tất cả khối JSON hợp lệ từ reply.txt thành ({id: vi}, {term: doc_la}, {term: ipa}).

    Hỗ trợ mảng cũ [{"id", "vi"}], object {"readings": ..., "sentences": ...}, object {"phonemes": ..., "sentences": ...},
    rào ```json, nhiều lượt dán nối tiếp và JSONL. Bản xuất hiện sau cùng sẽ ghi đè bản trước.
    """
    decoder = json.JSONDecoder()
    merged: dict[int, str] = {}
    readings: dict[str, str] = {}
    phonemes: dict[str, str] = {}
    text = raw.strip()
    if not text:
        return merged, readings, phonemes

    cleaned = re.sub(r"```(?:json)?", "\n", text)
    pos = 0
    n = len(cleaned)
    while pos < n:
        idx_arr = cleaned.find("[", pos)
        idx_obj = cleaned.find("{", pos)
        starts = [i for i in (idx_arr, idx_obj) if i >= 0]
        if not starts:
            break
        start = min(starts)
        try:
            obj, end = decoder.raw_decode(cleaned, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        readings.update(_extract_readings(obj))
        phonemes.update(_extract_phonemes(obj))
        merged.update(items_to_map(obj))
        pos = end
    return merged, readings, phonemes


def parse_manual_payload(raw: str) -> tuple[dict[int, str], dict[str, str]]:
    """Tách tất cả khối JSON hợp lệ từ reply.txt thành ({id: vi}, {term: doc_la})."""
    got, readings, _ = parse_manual_full(raw)
    return got, readings


def parse_manual_replies(raw: str) -> dict[int, str]:
    """Tách tất cả khối JSON hợp lệ từ file reply.txt thành {id: vi}."""
    return parse_manual_full(raw)[0]


def export_manual_prompt(work: Path, root: Path, align_cfg: dict | None = None, topic: str | None = None,
                         only_ids: list[int] | None = None, engine: str | None = None) -> tuple[Path, Path]:
    """Xuất 1 file prompt.txt chứa toàn bộ yêu cầu + câu cần dịch (hoặc missing.txt nếu chỉ xuất câu thiếu)."""
    sentences = read_json(work / "sentences.json")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    glossary = load_glossaries(root, topic)
    ranges = _syllable_ranges(sentences, total=meta.get("duration"), align_cfg=align_cfg)

    subset = sentences
    if only_ids is not None:
        want = set(only_ids)
        subset = [s for s in sentences if s["id"] in want]

    rows = [
        {"id": s["id"], "sec": round(s["end"] - s["start"], 1),
         "min_syllables": ranges[s["id"]][0], "max_syllables": ranges[s["id"]][1], "en": s["text"]}
        for s in subset
    ]
    fmt_block = MANUAL_FORMAT_PHONEMES if engine == "vieneu" else MANUAL_FORMAT_READINGS
    prompt = render(
        load_prompt("manual_translate", root / "prompts"),
        title=meta.get("title") or "(không rõ)",
        channel=meta.get("channel") or "(không rõ)",
        glossary=glossary_text(glossary),
        output_format=fmt_block,
        sentences=_jsonl(rows),
    )

    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    reply_path = manual_dir / "reply.txt"
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")
    out_path = manual_dir / ("missing.txt" if only_ids is not None else "prompt.txt")
    out_path.write_text(prompt, encoding="utf-8")
    return out_path, reply_path


def import_manual_reply(work: Path, root: Path, reply_path: Path | None = None, align_cfg: dict | None = None,
                        topic: str | None = None, engine: str | None = None) -> dict:
    """Đọc reply.txt từ ChatGPT, kiểm tra thiếu id và độ dài câu, rồi ghi translated.json + readings.json/phonemes.json + out/vi_nhap.srt."""
    import shutil
    from dub.align import classify
    from dub.textnorm import count_syllables, count_syllables_bilingual, normalize, normalize_bilingual

    sentences = read_json(work / "sentences.json")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rpath = Path(reply_path) if reply_path else (work / "manual" / "reply.txt")
    if not rpath.exists():
        raise FileNotFoundError(f"Không tìm thấy file câu trả lời: {rpath}. Hãy dán JSON từ ChatGPT vào đó trước.")
    raw = rpath.read_text(encoding="utf-8-sig")
    got, readings_map, phonemes_map = parse_manual_full(raw)
    if not got:
        raise ValueError(f"Không đọc được câu dịch JSON nào trong {rpath}. Hãy chắc chắn đã dán kết quả từ ChatGPT.")

    missing = [s["id"] for s in sentences if s["id"] not in got]
    if missing:
        miss_path, _ = export_manual_prompt(work, root, align_cfg=align_cfg, topic=topic,
                                            only_ids=missing, engine=engine)
        return {"ok": False, "missing": missing, "missing_file": miss_path,
                "found": len(sentences) - len(missing), "total": len(sentences)}

    rows = [
        {"id": s["id"], "start": s["start"], "end": s["end"], "en": s["text"],
         "vi": got[s["id"]], "vi_draft": got[s["id"]]}
        for s in sentences
    ]
    dst = work / "translated.json"
    if dst.exists():
        shutil.copyfile(dst, dst.with_name("translated.prev.json"))
    write_json(dst, rows)
    readings_path = work / "readings.json"
    if readings_map:
        write_json(readings_path, readings_map)
    phonemes_path = work / "phonemes.json"
    if phonemes_map:
        write_json(phonemes_path, phonemes_map)
    write_srt_preview(work, rows)

    # Ước lượng nhanh những câu còn dài hơn khung 1,25x để người dùng nắm trước
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.5)
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    if engine == "vieneu":
        est_durs = {r["id"]: count_syllables_bilingual(normalize_bilingual(r["vi"])) / rate for r in rows}
    else:
        readings = load_tts_readings(root, topic, work=work)
        est_durs = {r["id"]: count_syllables(normalize(r["vi"], readings)) / rate for r in rows}
    budgets = _syllable_budgets(sentences, total=total_dur, align_cfg=ac)
    decisions = classify(sorted(rows, key=lambda r: r["start"]), est_durs, total_dur, ac)
    over = [
        {"id": d["id"], "syllables": round(d["duration"] * rate), "max_syllables": budgets[d["id"]],
         "vi": got[d["id"]]}
        for d in decisions if d["action"] == "shorten"
    ]
    return {
        "ok": True, "total": len(rows), "over_budget": over, "translated_path": dst,
        "readings_count": len(readings_map), "readings_path": readings_path if readings_map else None,
        "phonemes_count": len(phonemes_map), "phonemes_path": phonemes_path if phonemes_map else None,
    }
