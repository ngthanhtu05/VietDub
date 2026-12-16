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


def filter_redundant_phonemes(work_ipa: dict[str, str], base_ipa: dict[str, str] | None = None) -> tuple[dict[str, str], list[str]]:
    """Lọc bỏ các mục IPA kiểu Oxford thừa từ work/phonemes.json khi phonemes_en.csv hoặc sea-g2p gốc
    đã có phát âm tiếng Anh chuẩn espeak cùng khung âm vị (tránh lỗi đọc méo như CLI -> 'Sơ-ly', file -> 'phi',
    terminal -> 'ti-mi-nồ'). Mọi bản sửa phát âm thực sự khác (vd Vite: vˈaɪt -> vˈiːt) hoặc từ bị sea-g2p
    Việt hóa (vd RabbitMQ, AMQP, URL, pip) đều được giữ lại 100%."""
    from dub.textnorm import ipa_skeleton, is_native_english_ipa, looks_like_oxford_ipa, normalize_bilingual, sanitize_ipa

    if not work_ipa:
        return {}, []
    base_low = {k.lower(): sanitize_ipa(v) for k, v in (base_ipa or {}).items()}
    phonemize_fn = None
    try:
        from vieneu_utils.phonemize_text import phonemize_text_with_emotions

        phonemize_fn = phonemize_text_with_emotions
    except Exception:  # noqa: BLE001
        phonemize_fn = None

    pre_n, suf_n = 2, 1
    if phonemize_fn is not None:
        try:
            pre_n = len(phonemize_fn("đây là", phoneme_dict=None).strip().rstrip(".").split())
            suf_n = len(phonemize_fn("trong", phoneme_dict=None).strip().rstrip(".").split())
        except Exception:  # noqa: BLE001
            pre_n, suf_n = 2, 1

    kept: dict[str, str] = {}
    skipped: list[str] = []
    for term, raw_ipa in work_ipa.items():
        ipa = sanitize_ipa(raw_ipa)
        if not term or not ipa:
            continue
        oxf = looks_like_oxford_ipa(ipa)
        sk_user = ipa_skeleton(ipa)

        # 1) Bảo vệ bảng phonemes_en.csv chuẩn espeak trước bản Oxford đồng âm từ LLM
        csv_ipa = base_low.get(term.lower())
        if csv_ipa and oxf and sk_user == ipa_skeleton(csv_ipa):
            skipped.append(term)
            continue

        # 2) Bảo vệ sea-g2p gốc: nếu sea-g2p đã đọc tiếng Anh sạch và đồng âm với bản Oxford -> dùng sea-g2p gốc
        if oxf and phonemize_fn is not None:
            try:
                b = normalize_bilingual(term)
                framed = phonemize_fn(f"đây là {b} trong", phoneme_dict=None).strip().rstrip(".")
                toks = framed.split()
                nat = " ".join(toks[pre_n: len(toks) - suf_n]).strip() if len(toks) > pre_n + suf_n else ""
                if is_native_english_ipa(nat) and sk_user == ipa_skeleton(nat):
                    skipped.append(term)
                    continue
            except Exception:  # noqa: BLE001
                pass

        kept[term] = ipa
    return kept, skipped


def load_ipa_phonemes(root: Path, work: Path | None = None, filter_redundant: bool = True) -> dict[str, str]:
    """Nạp bảng ghi đè IPA tiếng Anh (phonemes_en.csv + tùy chọn work/<id>/phonemes.json) cho VieNeu-TTS.

    Giữ nguyên chữ hoa/thường gốc của khóa (vd YouTube, TensorFlow, URL) để expand_phoneme_keys
    sinh đủ khóa chuẩn hóa của sea-g2p. Khi filter_redundant=True, tự động bỏ qua các mục Oxford đồng âm
    từ phonemes.json để không làm hỏng phát âm espeak chuẩn của phonemes_en.csv và sea-g2p gốc.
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
    base_map = {orig: ipa for orig, ipa in by_low.values()}
    if work:
        wpath = Path(work) / "phonemes.json"
        if wpath.exists():
            try:
                data = read_json(wpath)
                if isinstance(data, dict):
                    work_raw = {}
                    for k, v in data.items():
                        t, ipa = str(k).strip(), sanitize_ipa(str(v))
                        if t and ipa:
                            work_raw[t] = ipa
                    if filter_redundant and work_raw:
                        work_raw, skipped = filter_redundant_phonemes(work_raw, base_map)
                        if skipped:
                            log.debug(
                                "Bỏ qua %d mục IPA Oxford thừa từ phonemes.json (giữ espeak chuẩn của sea-g2p/phonemes_en.csv): %s",
                                len(skipped), ", ".join(skipped[:12]) + ("..." if len(skipped) > 12 else ""),
                            )
                    for t, ipa in work_raw.items():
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
    if not values:
        return template
    pat = re.compile("|".join(re.escape("{" + k + "}") for k in values))
    return pat.sub(lambda m: values[m.group(0)[1:-1]], template)


_SENTENCE_META_KEYS = ("pause_after", "pause_type", "speaker", "anchor")


def _carry_meta(s: dict) -> dict:
    """Giữ lại metadata nhịp nghỉ/diễn giả từ sentences.json khi xuất translated.json để GĐ 6 dùng."""
    return {k: s[k] for k in _SENTENCE_META_KEYS if k in s}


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


def terms_block(terms: list[dict], heading: str) -> str:
    """Định dạng bảng thuật ngữ cho prompt: "en → vi"; các thuật ngữ giữ nguyên tiếng Anh gộp thành một dòng."""
    if not terms:
        return ""
    keep = [t["en"] for t in terms if t["vi"].strip().lower() == t["en"].strip().lower()]
    lines = [f"- {t['en']} → {t['vi']}" for t in terms if t["en"] not in keep]
    if keep:
        lines.append("- Giữ nguyên tiếng Anh: " + ", ".join(keep))
    return f"{heading}\n" + "\n".join(lines) + "\n\n"


def load_terms(work: Path) -> list[dict]:
    """Bảng thuật ngữ ChatGPT/Claude đã tự chọn cho video (work/<id>/terms.json, ghi khi import-translate)."""
    path = Path(work) / "terms.json"
    if not path.exists():
        return []
    try:
        return _normalize_terms(read_json(path))
    except Exception as exc:  # noqa: BLE001
        log.warning("Không đọc được %s (%s); bỏ qua.", path, exc)
        return []


def _normalize_terms(raw) -> list[dict]:
    """Chuẩn hóa [{"en", "vi"}] hoặc {"en": "vi"} thành danh sách {"en", "vi"} (bỏ trùng, giữ thứ tự)."""
    pairs = raw.items() if isinstance(raw, dict) else (
        (item.get("en") or item.get("term"), item.get("vi") or item.get("en") or item.get("term"))
        for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict))
    out: dict[str, dict] = {}
    for en, vi in pairs:
        en, vi = " ".join(str(en or "").split()), " ".join(str(vi or "").split())
        if en:
            out[en.lower()] = {"en": en, "vi": vi or en}
    return list(out.values())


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
        lists = [v for v in data.values() if isinstance(v, list)]
        data = (data["sentences"] if isinstance(data.get("sentences"), list)
                else next((v for v in lists if any(isinstance(i, dict) and "id" in i for i in v)), [data]))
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
    rate = float(ac.get("syllables_per_second") or 4.7)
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
    rate = float(ac.get("syllables_per_second") or 4.7)
    min_ratio = float(ac.get("min_syllable_ratio", 0.85))
    word_factor = float(ac.get("min_words_factor", 1.45))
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
            # Sàn >= 85% khung câu gốc ở ~4.7 âm tiết/s (đo trên VieNeu v3 Turbo): sàn 80% cũ làm câu dịch
            # chạm đáy đọc xong quá sớm (~60–70% khung) và bị QC gắn cờ im lặng dư thừa
            by_time = round(slot * rate * min_ratio)
            by_words = max(2, round(en_words * word_factor))
            mn = min(by_time, by_words, max(2, mx - 2))
            mn = max(2, mn)
        out[sid] = (mn, mx)
    return out


def _syllable_targets(sentences: list[dict], ranges: dict[int, tuple[int, int]],
                      align_cfg: dict | None = None) -> dict[int, int]:
    """Ước lượng số âm tiết đẹp nhất (target_syllables ~ 92% khung gốc, kẹp trong [min, max])."""
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    target_ratio = float(ac.get("target_syllable_ratio", 0.92))
    out: dict[int, int] = {}
    for s in sentences:
        sid = s["id"]
        mn, mx = ranges[sid]
        slot = max(0.0, float(s["end"]) - float(s["start"]))
        ideal = round(slot * rate * target_ratio)
        out[sid] = max(mn, min(mx, ideal))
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
    ranges = _syllable_ranges(sentences, total=total, align_cfg=align_cfg)
    targets = _syllable_targets(sentences, ranges, align_cfg=align_cfg)
    budgets = {sid: mx for sid, (_, mx) in ranges.items()}
    key = _hash(sentences, profile, user_glossary, t_tpl, e_tpl, budgets, targets, cfg.get("provider"), cfg.get(cfg.get("provider")))
    cache = read_json(cache_path) if cache_path.exists() else {}
    if cache.get("key") != key:
        cache = {"key": key, "draft": {}, "edited": {}}

    def save() -> None:
        write_json(cache_path, cache)

    draft, edited = cache["draft"], cache["edited"]
    _run_pass(client, t_tpl, sentences,
              lambda s: {"id": s["id"], "sec": round(s["end"] - s["start"], 1),
                         "min_syllables": ranges[s["id"]][0], "target_syllables": targets[s["id"]],
                         "max_syllables": budgets[s["id"]], "en": s["text"]},
              fixed, block, n_ctx, draft, lambda s: draft.get(str(s["id"]), ""), save, "Dịch", n_look)
    if cfg.get("edit_pass", True):
        _run_pass(client, e_tpl, sentences,
                  lambda s: {"id": s["id"], "min_syllables": ranges[s["id"]][0],
                             "target_syllables": targets[s["id"]], "max_syllables": budgets[s["id"]],
                             "en": s["text"], "vi": draft[str(s["id"])]},
                  fixed, block, n_ctx, edited, lambda s: edited.get(str(s["id"]), ""), save, "Biên tập", n_look)
    final = edited if cfg.get("edit_pass", True) else draft
    return [
        {"id": s["id"], "start": s["start"], "end": s["end"], "en": s["text"],
         "vi": final[str(s["id"])], "vi_draft": draft[str(s["id"])], **_carry_meta(s)}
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


def export_qc_fix_prompt(work: Path, root: Path, align_cfg: dict | None = None) -> dict:
    """Xuất prompt gọn cho ChatGPT/Claude để viết lại CHỈ những câu bị QC gắn cờ (quá ngắn/dài/vấp TTS)."""
    from dub.align import classify, max_syllables, measured_rate
    from dub.tts import effective_text

    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    rows = read_json(tr_path)
    by_id = {r["id"]: r for r in rows}
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    shortened = read_json(work / "shortened.json") if (work / "shortened.json").exists() else {}
    tts_idx = read_json(work / "tts" / "index.json") if (work / "tts" / "index.json").exists() else {}
    qc_path = work / "qc_report.json"
    qc = read_json(qc_path) if qc_path.exists() else None
    tl_path = work / "timeline.json"
    tl_by = {t["id"]: t for t in read_json(tl_path)} if tl_path.exists() else {}

    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or measured_rate(tts_idx) or 4.7)
    target_spd = float(ac.get("shorten_target_speed", 1.05))
    min_ratio = float(ac.get("min_syllable_ratio", 0.85))
    target_ratio = float(ac.get("target_syllable_ratio", 0.92))
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    ordered = sorted(rows, key=lambda r: r["start"])
    from dub.align import windows

    win_by = {
        s["id"]: (slot, win)
        for s, (slot, win) in zip(ordered, windows(ordered, total_dur, float(ac.get("min_gap", 0.18)), cfg_align=ac))
    }

    items: list[dict] = []
    if qc and qc.get("segments"):
        for seg in qc["segments"]:
            if not seg.get("manual_review"):
                continue
            sid = seg["id"]
            row = by_id.get(sid)
            if not row:
                continue
            issues = list(seg.get("issues") or [])
            issues_txt = " ".join(issues).lower()
            slot, win = win_by.get(sid, (max(0.0, row["end"] - row["start"]), max(0.0, row["end"] - row["start"])))
            t_ent = tts_idx.get(str(sid)) or {}
            tl_ent = tl_by.get(sid) or {}
            actual_sec = float(t_ent.get("duration") or tl_ent.get("duration") or 0.0)

            if any(k in issues_txt for k in ("tốc độ", "lệch kết thúc", "chồng lấn", "mượn quá")) or float(seg.get("ratio") or 1.0) > 1.15:
                action = "shorten"
            elif "im lặng dư thừa" in issues_txt:
                action = "expand"
            elif "cer" in issues_txt or "ngập ngừng" in issues_txt:
                action = "rewrite_pronounce"
            else:
                action = "adjust"

            mx = max_syllables(win, rate, target_spd)
            mn = max(2, min(round(slot * rate * min_ratio), max(2, mx - 2)))
            tgt = max(mn, min(mx, round(slot * rate * target_ratio)))
            item: dict = {
                "id": sid,
                "action": action,
                "issues": issues,
                "actual_sec": round(actual_sec, 2),
                "target_sec": round(slot, 2),
                "min_syllables": mn,
                "target_syllables": tgt,
                "max_syllables": mx,
                "en": row["en"],
                "vi": effective_text(row, shortened),
            }
            if action == "rewrite_pronounce" and t_ent.get("heard"):
                item["tts_heard"] = t_ent["heard"]
            items.append(item)
    elif tts_idx:
        durs = {r["id"]: float((tts_idx.get(str(r["id"])) or {}).get("duration") or 0.0) for r in ordered}
        for d in classify(ordered, durs, total_dur, ac):
            if d["action"] not in ("shorten", "expand"):
                continue
            sid = d["id"]
            row = by_id[sid]
            mx = max_syllables(d["window"], rate, target_spd)
            mn = max(2, min(round(d["slot"] * rate * min_ratio), max(2, mx - 2)))
            tgt = max(mn, min(mx, round(d["slot"] * rate * target_ratio)))
            items.append({
                "id": sid,
                "action": d["action"],
                "issues": [f"tỷ lệ R={d['ratio']}"],
                "actual_sec": round(d["duration"], 2),
                "target_sec": round(d["slot"], 2),
                "min_syllables": mn,
                "target_syllables": tgt,
                "max_syllables": mx,
                "en": row["en"],
                "vi": effective_text(row, shortened),
            })

    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    out_path = manual_dir / "qc_fix_prompt.txt"
    reply_path = manual_dir / "qc_fix_reply.txt"
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")

    if not items:
        out_path.write_text("", encoding="utf-8")
        return {"count": 0, "flagged_ids": [], "prompt_path": out_path, "reply_path": reply_path, "prompt_text": ""}

    title = meta.get("title") or work.name
    header = (
        f"Bạn là biên tập viên lồng tiếng Việt cho video \"{title}\".\n"
        f"Dưới đây là {len(items)} câu bị hệ thống QC gắn cờ sau khi đọc thử bằng VieNeu-TTS (tốc độ thực tế ~{rate:.2f} âm tiết/giây).\n"
        "Hãy viết lại ĐÚNG các câu này để đạt 100% QC:\n"
        "- action=\"expand\" (đọc xong sớm gây im lặng dư thừa): diễn đạt đầy đủ, tròn ý hơn theo đúng câu gốc \"en\" "
        "(TUYỆT ĐỐI KHÔNG bịa thông tin ngoài bản gốc, KHÔNG độn cụm văn viết rườm rà như \"một cách...\", \"tiến hành...\"), "
        "ưu tiên nhắm sát \"target_syllables\" trong khoảng [\"min_syllables\", \"max_syllables\"], đặt dấu phẩy (,) nghỉ hơi tự nhiên.\n"
        "- action=\"shorten\" (đọc quá dài / vượt tốc độ): viết gọn lại không vượt quá \"max_syllables\" âm tiết, giữ trọn ý kỹ thuật và thuật ngữ.\n"
        "- action=\"rewrite_pronounce\" (TTS đọc vấp / CER cao — xem thêm \"tts_heard\"): viết lại câu trôi chảy, dễ phát âm hơn với độ dài gần \"target_syllables\"; "
        "nếu lỗi do từ tiếng Anh đọc sai âm thì bổ sung IPA chuẩn vào khóa \"phonemes\".\n"
        "- Giữ thống nhất xưng hô, văn nói tự nhiên và đúng \"id\". KHÔNG gộp/tách câu.\n\n"
        "ĐỊNH DẠNG TRẢ VỀ (chỉ gồm các \"id\" trong danh sách bên dưới, không giải thích thêm):\n"
        "Trả về mảng JSON [{\"id\": 12, \"vi\": \"...\"}] hoặc object {\"phonemes\": {...}, \"sentences\": [{\"id\": 12, \"vi\": \"...\"}]}.\n\n"
    )
    header += terms_block(load_terms(work), "THUẬT NGỮ ĐÃ CHỌN (dùng đúng như vậy):") + "CÁC CÂU CẦN CHỈNH SỬA:\n"
    prompt_text = header + _jsonl(items) + "\n"
    out_path.write_text(prompt_text, encoding="utf-8")
    return {
        "count": len(items),
        "flagged_ids": [it["id"] for it in items],
        "prompt_path": out_path,
        "reply_path": reply_path,
        "prompt_text": prompt_text,
    }


def apply_partial_reply(work: Path, root: Path, raw_text: str) -> dict:
    """Gộp bản sửa JSON từng phần (vd chỉ 15–30 câu trượt QC) vào translated.json + phonemes.json/readings.json hiện có."""
    import shutil

    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    got, readings_map, phonemes_map = parse_manual_full(raw_text)
    if not got and not phonemes_map and not readings_map:
        raise ValueError("Không đọc được câu dịch hay bảng IPA JSON hợp lệ nào từ nội dung đã dán.")

    rows = read_json(tr_path)
    valid_ids = {r["id"] for r in rows}
    ignored_ids = sorted(sid for sid in got if sid not in valid_ids)
    updated_ids: list[int] = []
    matched_ids: list[int] = []

    if got:
        shutil.copyfile(tr_path, tr_path.with_name("translated.prev.json"))
        for r in rows:
            sid = r["id"]
            if sid in got:
                matched_ids.append(sid)
                new_vi = got[sid].strip()
                if new_vi and new_vi != r.get("vi"):
                    r["vi"] = new_vi
                    updated_ids.append(sid)
        write_json(tr_path, rows)
        write_srt_preview(work, rows)
        # Xóa bản rút gọn cũ (nếu có) của các câu vừa được sửa để dùng câu mới
        sh_path = work / "shortened.json"
        if updated_ids and sh_path.exists():
            sh = read_json(sh_path)
            dirty_sh = False
            for sid in updated_ids:
                if sh.pop(str(sid), None) is not None:
                    dirty_sh = True
            if dirty_sh:
                write_json(sh_path, sh)

    if phonemes_map:
        p_path = work / "phonemes.json"
        existing_p = read_json(p_path) if p_path.exists() else {}
        if not isinstance(existing_p, dict):
            existing_p = {}
        existing_p.update(phonemes_map)
        write_json(p_path, existing_p)

    if readings_map:
        r_path = work / "readings.json"
        existing_r = read_json(r_path) if r_path.exists() else {}
        if not isinstance(existing_r, dict):
            existing_r = {}
        existing_r.update(readings_map)
        write_json(r_path, existing_r)

    return {
        "ok": True,
        "updated": len(updated_ids),
        "updated_ids": updated_ids,
        "matched": len(matched_ids),
        "ignored_ids": ignored_ids,
        "phonemes_added": len(phonemes_map),
        "readings_added": len(readings_map),
    }


# ---------------------------------------------------------------- dịch thủ công (1 file prompt -> 1 file reply)

MANUAL_FORMAT_READINGS = """ĐỊNH DẠNG TRẢ VỀ:
Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm) gồm 3 khóa:
- "terms": bảng thuật ngữ bạn đã chọn cho video, mỗi mục {"en": "<thuật ngữ gốc>", "vi": "<cách viết dùng trong \"vi\">"} (giữ nguyên tiếng Anh thì "vi" trùng "en"). Không có thuật ngữ nào thì để [].
- "readings": từ điển phiên âm tiếng Việt (chữ thường, có dấu thanh, tách từng âm tiết dễ đọc) cho MỌI từ tiếng Anh, tên riêng, tên hàm/file giữ nguyên trong "vi" (ví dụ "GrokBot": "gờ róc bót", "agent": "ây giừn", "codebase": "cốt bây", "useEffect": "diu i phếch", "AGENTS.md": "ây giừn chấm em đi"). Nếu không có từ tiếng Anh nào thì để {}.
- "sentences": mảng các câu đã dịch đủ mọi "id"; mỗi phần tử gồm "id", "syl" (số âm tiết của "vi" do bạn tự đếm) và "vi" (giữ nguyên chữ tiếng Anh chuẩn đẹp để hiện phụ đề).

Ví dụ định dạng:
{
  "terms": [
    {"en": "pull request", "vi": "pull request"},
    {"en": "deep learning", "vi": "học sâu"}
  ],
  "readings": {
    "React": "ri ắc",
    "useEffect": "diu i phếch"
  },
  "sentences": [
    {"id": 1, "syl": 12, "vi": "..."},
    {"id": 2, "syl": 9, "vi": "..."}
  ]
}"""

MANUAL_FORMAT_PHONEMES = """ĐỊNH DẠNG TRẢ VỀ:
Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm) gồm 3 khóa:
- "terms": bảng thuật ngữ bạn đã chọn cho video, mỗi mục {"en": "<thuật ngữ gốc>", "vi": "<cách viết dùng trong \"vi\">"} (giữ nguyên tiếng Anh thì "vi" trùng "en"). Không có thuật ngữ nào thì để [].
- "phonemes": từ điển IPA chuẩn espeak/VieNeu (KHÔNG bọc dấu /.../, KHÔNG dùng dấu chấm tách âm tiết, KHÔNG dùng ký tự `ɝ` — hãy dùng `ɜː`, và đặt dấu trọng âm `ˈ` ngay TRƯỚC nguyên âm như `pˈaɪθən`, `vˈiːt`, `ɹˈæbɪt ˌɛm kjˈuː`). CHỈ đưa vào những từ viết tắt, tên ghép hoặc tên sản phẩm/công cụ hiếm dễ bị Việt hóa sai (ví dụ: `RabbitMQ`, `AMQP`, `Vite`, `Supabase`, `xAI`, `PyTorch`, `GraphQL`, `kubectl`, `Kubernetes`). KHÔNG liệt kê các từ tiếng Anh phổ thông mà VieNeu-TTS đã tự đọc chuẩn (`code`, `file`, `server`, `Docker`, `video`, `terminal`, `runtime`, `API`, `CLI`, `buffer`, `database`, `framework`...). Nếu không có từ hiếm/dễ đọc sai nào thì để `{}`.
- "sentences": mảng các câu đã dịch đủ mọi "id"; mỗi phần tử gồm "id", "syl" (số âm tiết của "vi" do bạn tự đếm) và "vi" (giữ nguyên chữ tiếng Anh chuẩn đẹp để hiện phụ đề).

Ví dụ định dạng:
{
  "terms": [
    {"en": "pull request", "vi": "pull request"},
    {"en": "deep learning", "vi": "học sâu"}
  ],
  "phonemes": {
    "RabbitMQ": "ɹˈæbɪt ˌɛm kjˈuː",
    "Vite": "vˈiːt",
    "Supabase": "sˈuːpɚ bˈeɪs"
  },
  "sentences": [
    {"id": 1, "syl": 12, "vi": "..."},
    {"id": 2, "syl": 9, "vi": "..."}
  ]
}"""


def _extract_readings(obj) -> dict[str, str]:
    """Trích từ điển phiên âm chữ Việt {"term": "doc_la"} từ object JSON trả về bởi ChatGPT (nếu có)."""
    if not isinstance(obj, dict):
        return {}
    raw = obj.get("readings")
    if not isinstance(raw, dict):
        reserved = {"id", "vi", "en", "text", "translation", "sentences", "items", "phonemes", "ipa", "terms",
                    "status", "ok", "error", "message", "note", "summary", "title"}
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
    merged: dict[int, str] = {}
    readings: dict[str, str] = {}
    phonemes: dict[str, str] = {}
    for obj in _json_blocks(raw):
        readings.update(_extract_readings(obj))
        phonemes.update(_extract_phonemes(obj))
        merged.update(items_to_map(obj))
    return merged, readings, phonemes


def _json_blocks(raw: str):
    """Lần lượt mọi khối JSON hợp lệ trong câu trả lời (chịu được rào ```json, chữ thừa, nhiều lượt dán nối)."""
    decoder = json.JSONDecoder()
    cleaned = re.sub(r"```(?:json)?", "\n", raw.strip())
    pos, n = 0, len(cleaned)
    while pos < n:
        starts = [i for i in (cleaned.find("[", pos), cleaned.find("{", pos)) if i >= 0]
        if not starts:
            break
        start = min(starts)
        try:
            obj, end = decoder.raw_decode(cleaned, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        yield obj
        pos = end


def parse_manual_terms(raw: str) -> list[dict]:
    """Bảng thuật ngữ mô hình tự chọn (khóa "terms" trong câu trả lời); bản dán sau ghi đè bản trước."""
    merged: dict[str, dict] = {}
    for obj in _json_blocks(raw):
        if isinstance(obj, dict) and obj.get("terms"):
            for t in _normalize_terms(obj["terms"]):
                merged[t["en"].lower()] = t
    return list(merged.values())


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
    ranges = _syllable_ranges(sentences, total=meta.get("duration"), align_cfg=align_cfg)
    targets = _syllable_targets(sentences, ranges, align_cfg=align_cfg)

    subset = sentences
    if only_ids is not None:
        want = set(only_ids)
        subset = [s for s in sentences if s["id"] in want]

    rows = [
        # target_syllables đứng trước min/max: mô hình hay bám con số đầu tiên, sàn chỉ là giới hạn
        {"id": s["id"], "sec": round(s["end"] - s["start"], 1), "target_syllables": targets[s["id"]],
         "min_syllables": ranges[s["id"]][0], "max_syllables": ranges[s["id"]][1], "en": s["text"]}
        for s in subset
    ]
    fmt_block = MANUAL_FORMAT_PHONEMES if engine == "vieneu" else MANUAL_FORMAT_READINGS
    prompt = render(
        load_prompt("manual_translate", root / "prompts"),
        title=meta.get("title") or "(không rõ)",
        channel=meta.get("channel") or "(không rõ)",
        # Bảng thuật ngữ do mô hình tự chọn (khóa "terms"); prompt hỏi bổ sung nhắc lại để giữ thống nhất
        glossary=(terms_block(load_terms(work), "THUẬT NGỮ ĐÃ CHỌN Ở PHẦN TRƯỚC (dùng đúng như vậy):")
                  if only_ids is not None else ""),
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
    terms = parse_manual_terms(raw)
    if terms:
        write_json(work / "terms.json", terms)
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
         "vi": got[s["id"]], "vi_draft": got[s["id"]], **_carry_meta(s)}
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
    rate = float(ac.get("syllables_per_second") or 4.7)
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
    length_fix = _export_length_fix(work, sentences, got, {r["id"]: round(est_durs[r["id"]] * rate) for r in rows},
                                    total_dur, ac)
    return {
        "ok": True, "total": len(rows), "over_budget": over, "translated_path": dst,
        "readings_count": len(readings_map), "readings_path": readings_path if readings_map else None,
        "phonemes_count": len(phonemes_map), "phonemes_path": phonemes_path if phonemes_map else None,
        "length_fix": length_fix,
    }


def _export_length_fix(work: Path, sentences: list[dict], got: dict[int, str], syllables: dict[int, int],
                       total: float, align_cfg: dict) -> dict:
    """Ngay sau khi import: câu nào nằm ngoài [min_syllables, max_syllables] thì xuất manual/fix_length.txt
    (prompt ngắn dán tiếp vào cùng cuộc trò chuyện), để sửa độ dài trước khi tốn công đọc TTS."""
    ranges = _syllable_ranges(sentences, total=total, align_cfg=align_cfg)
    targets = _syllable_targets(sentences, ranges, align_cfg=align_cfg)
    # Prompt nhắm sàn 0,85 nhưng chỉ cảnh báo câu ngắn RÕ RỆT (sàn 0,80, vẫn giữ giới hạn chống độn chữ):
    # đo trên 4 video, mức này bắt 39/51 câu lỗi im lặng thật và báo nhầm 37 câu (sàn 0,85: báo nhầm 77).
    check_ratio = float(align_cfg.get("length_check_ratio", 0.80))
    floors = _syllable_ranges(sentences, total=total, align_cfg={**align_cfg, "min_syllable_ratio": check_ratio})
    items: list[dict] = []
    for s in sentences:
        sid = s["id"]
        mn, mx = ranges[sid]
        n = syllables[sid]
        if floors[sid][0] <= n <= mx:
            continue
        items.append({"id": sid, "action": "expand" if n < mn else "shorten", "sec": round(s["end"] - s["start"], 1),
                      "syl_now": n, "target_syllables": targets[sid], "min_syllables": mn, "max_syllables": mx,
                      "en": s["text"], "vi": got[sid]})
    path = work / "manual" / "fix_length.txt"
    if not items:
        path.unlink(missing_ok=True)
        return {"short": [], "long": [], "path": None}
    header = (
        f"Có {len(items)} câu bạn vừa dịch chưa khớp độ dài (\"syl_now\" là số âm tiết hiện tại, đếm theo số tiếng; "
        "từ tiếng Anh tính theo số âm khi đọc). Hãy viết lại ĐÚNG các câu dưới đây, nhắm sát \"target_syllables\" "
        "(lệch tối đa ±2):\n"
        "- action=\"expand\" (quá ngắn, giọng đọc xong sớm để lại khoảng im lặng): diễn đạt đầy đủ, tròn ý hơn theo đúng "
        "câu gốc \"en\" bằng văn nói tự nhiên; KHÔNG bịa thêm thông tin, KHÔNG độn cụm văn viết rườm rà "
        "(\"một cách...\", \"tiến hành...\").\n"
        "- action=\"shorten\" (quá dài, sẽ bị tua nhanh): viết gọn lại, không vượt \"max_syllables\", giữ trọn ý kỹ thuật.\n"
        "- Giữ nguyên xưng hô, thuật ngữ và tên riêng như bản đang dùng; không gộp/tách câu.\n"
        "Chỉ trả về mảng JSON cho đúng các \"id\" bên dưới: [{\"id\": 12, \"syl\": 14, \"vi\": \"...\"}] "
        "(\"syl\" = số âm tiết bạn đã tự đếm).\n"
        "(Dán kết quả nối vào CUỐI file manual/reply.txt rồi chạy lại import-translate: bản sau ghi đè bản trước.)\n\n"
    )
    header += terms_block(load_terms(work), "THUẬT NGỮ ĐÃ CHỌN (dùng đúng như vậy):") + "CÁC CÂU CẦN SỬA ĐỘ DÀI:\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + _jsonl(items) + "\n", encoding="utf-8")
    return {"short": [it["id"] for it in items if it["action"] == "expand"],
            "long": [it["id"] for it in items if it["action"] == "shorten"], "path": path}
