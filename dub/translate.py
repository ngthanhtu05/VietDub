"""Khâu 5a/5b — dịch tự nhiên: hồ sơ video, dịch theo khối có ngữ cảnh, lượt biên tập, rút gọn.

`sentences.json` và `translated.json` dùng chung khóa `id`; không bao giờ gộp hay tách câu.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Callable

from dub.llm import LLMError, parse_json
from dub import fidelity, sync
from dub.prosody import DELIVERY_BIAS
from dub.vad import speech_slot, with_pauses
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


def available_topics(root: Path) -> list[str]:
    """Liệt kê tên các glossary chủ đề có sẵn trong glossaries/*.csv."""
    gdir = root / "glossaries"
    if not gdir.is_dir():
        return []
    return sorted(p.stem for p in gdir.glob("*.csv") if p.is_file())


def matched_glossary_terms(root: Path, sentences: list[dict], topic: str | None) -> list[dict]:
    """Lọc glossary theo chủ đề chỉ lấy những thuật ngữ thực sự xuất hiện trong lời thoại (tránh phình prompt)."""
    if not topic:
        return []
    corpus = "\n".join(str(s.get("text") or s.get("en") or "") for s in sentences)
    if not corpus.strip():
        return []
    out: list[dict] = []
    for row in load_glossaries(root, topic):
        en = row["en"].strip()
        if not en:
            continue
        pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(en) + r"(?:s|es)?(?![A-Za-z0-9_])", re.IGNORECASE)
        if pat.search(corpus):
            out.append({"en": en, "vi": row.get("vi") or en})
    return out


def save_terms_to_glossary(work: Path, target_csv: Path, overwrite: bool = False) -> dict:
    """Lưu bảng thuật ngữ đã chốt (work/<id>/terms.json) vào file glossary dùng chung (glossaries/<topic>.csv hoặc glossary.csv)."""
    terms = load_terms(work)
    if not terms:
        return {"added": 0, "updated": 0, "skipped": 0, "total": 0, "path": target_csv}
    existing_rows = load_glossary(target_csv) if target_csv.exists() else []
    by_low: dict[str, dict] = {r["en"].lower(): dict(r) for r in existing_rows}
    added = updated = skipped = 0
    for t in terms:
        k = t["en"].lower()
        if k not in by_low:
            by_low[k] = {"en": t["en"], "vi": t["vi"], "doc_la": ""}
            added += 1
        elif overwrite and by_low[k].get("vi") != t["vi"]:
            by_low[k]["vi"] = t["vi"]
            updated += 1
        else:
            skipped += 1
    target_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(target_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["en", "vi", "doc_la"])
        w.writeheader()
        for row in by_low.values():
            w.writerow({"en": row["en"], "vi": row.get("vi", ""), "doc_la": row.get("doc_la", "")})
    return {"added": added, "updated": updated, "skipped": skipped, "total": len(by_low), "path": target_csv}


def verified_ipa_terms_in_sentences(root: Path, sentences: list[dict]) -> list[str]:
    """Trả về các thuật ngữ ASCII đã có trong từ điển phát âm xác minh phonemes_en.csv và xuất hiện trong video."""
    csv_path = root / "phonemes_en.csv"
    if not csv_path.exists() or not sentences:
        return []
    corpus = "\n".join(str(s.get("text") or s.get("en") or "") for s in sentences)
    if not corpus.strip():
        return []
    found: list[str] = []
    seen: set[str] = set()
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    for row in csv.DictReader(lines):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        term = row.get("term") or row.get("en") or ""
        if not term or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", term):
            continue
        low = term.lower()
        if low in seen:
            continue
        m = re.search(r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])", corpus, re.IGNORECASE)
        if m:
            seen.add(low)
            found.append(m.group(0))
    return found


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


def load_ipa_phonemes(root: Path, work: Path | None = None, filter_redundant: bool = True,
                      overrides: dict | None = None) -> dict[str, str]:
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
        if overrides is not None or wpath.exists():
            try:
                data = overrides if overrides is not None else read_json(wpath)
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


def save_phonemes(work: Path, root: Path, data: dict) -> None:
    """Giữ từ điển gốc để đối chiếu các khóa cache kiểu cũ ở lần sửa IPA đầu."""
    path = work / "phonemes.json"
    if path.exists() and read_json(path) == data:
        return
    snapshot = work / "tts" / "legacy_ipa.json"
    index = work / "tts" / "index.json"
    if index.exists() and not snapshot.exists() and any("qc_key" not in e for e in read_json(index).values()):
        write_json(snapshot, load_ipa_phonemes(root, work))
    write_json(path, data)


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


STYLE_PRESETS: dict[str, dict[str, str]] = {
    "auto": {
        "label": "Tự động theo video",
        "video_type": "auto",
        "speaker_style": "tự nhận diện từ tiêu đề, kênh và lời thoại",
        "target_audience": "người xem Việt Nam đúng đối tượng của video gốc",
        "formality": "auto",
        "terminology_policy": "developer_friendly",
        "address": "auto",
    },
    "technical_explainer": {
        "label": "Giải thích kỹ thuật nhanh (Fireship)",
        "video_type": "technical_explainer",
        "speaker_style": "nhanh, cô đọng, sắc sảo, pha chút dí dỏm",
        "target_audience": "lập trình viên Việt Nam",
        "formality": "casual",
        "terminology_policy": "developer_friendly",
        "address": 'người nói xưng "mình", nhóm của người nói là "tụi mình", gồm cả người xem là "chúng ta", người xem là "bạn"/"các bạn"',
    },
    "tutorial": {
        "label": "Tutorial lập trình",
        "video_type": "tutorial",
        "speaker_style": "gần gũi, hướng dẫn trực tiếp, rõ từng bước",
        "target_audience": "lập trình viên và người học lập trình Việt Nam",
        "formality": "casual",
        "terminology_policy": "developer_friendly",
        "address": 'người nói xưng "mình", nhóm là "tụi mình", cùng làm với người xem là "chúng ta", người xem là "bạn"/"các bạn"',
    },
    "ted_talk": {
        "label": "TED Talk / Diễn thuyết",
        "video_type": "ted_talk",
        "speaker_style": "truyền cảm, có nhịp điệu, mạch lạc và giàu hình ảnh",
        "target_audience": "khán giả Việt Nam phổ thông",
        "formality": "semi_formal",
        "terminology_policy": "beginner_friendly",
        "address": 'người nói xưng "tôi", gọi khán giả là "các bạn", gồm cả khán giả là "chúng ta"',
    },
    "podcast": {
        "label": "Podcast / Trò chuyện",
        "video_type": "podcast",
        "speaker_style": "thân mật, trò chuyện tự nhiên, đời thường",
        "target_audience": "người nghe Việt Nam",
        "formality": "casual",
        "terminology_policy": "developer_friendly",
        "address": 'tự nhiên theo mối quan hệ người nói ("mình" – "bạn" / "tụi mình"), giữ riêng phong cách và xưng hô của từng diễn giả nếu có nhiều người',
    },
    "lecture": {
        "label": "Bài giảng / Học thuật",
        "video_type": "lecture",
        "speaker_style": "mạch lạc, chuẩn xác, dễ hiểu mà không khô cứng",
        "target_audience": "sinh viên và người học chuyên sâu",
        "formality": "semi_formal",
        "terminology_policy": "developer_friendly",
        "address": 'người nói xưng "tôi", gọi người học là "các bạn", cùng phân tích là "chúng ta"',
    },
    "interview": {
        "label": "Phỏng vấn / Hỏi đáp",
        "video_type": "interview",
        "speaker_style": "tự nhiên, giữ nguyên sắc thái và cá tính riêng của từng người nói",
        "target_audience": "người xem Việt Nam",
        "formality": "semi_formal",
        "terminology_policy": "developer_friendly",
        "address": 'giữ nhất quán đúng vai giữa người hỏi và khách mời (vd "tôi" – "bạn" hoặc "mình" – "bạn" tùy mức thân mật)',
    },
    "conference_talk": {
        "label": "Hội nghị công nghệ / Keynote",
        "video_type": "conference_talk",
        "speaker_style": "chuyên nghiệp, tự tin, súc tích và tự nhiên",
        "target_audience": "kỹ sư phần mềm và cộng đồng công nghệ Việt Nam",
        "formality": "semi_formal",
        "terminology_policy": "developer_friendly",
        "address": 'người nói xưng "tôi", nhóm/công ty là "chúng tôi", gọi khán giả là "các bạn", gồm cả khán giả là "chúng ta"',
    },
}


def normalize_style_config(style: str | dict | None) -> dict[str, str]:
    """Chuẩn hóa cấu hình phong cách dịch (tên preset hoặc dict tùy biến) về bộ tham số đầy đủ."""
    if isinstance(style, str):
        key = style.strip() or "auto"
        base = dict(STYLE_PRESETS.get(key, STYLE_PRESETS["auto"]))
        base["preset"] = key if key in STYLE_PRESETS else "auto"
        return base
    if isinstance(style, dict):
        preset = str(style.get("preset") or style.get("video_type") or "auto").strip()
        base = dict(STYLE_PRESETS.get(preset, STYLE_PRESETS["auto"]))
        base["preset"] = preset if preset in STYLE_PRESETS else "custom"
        for field in ("video_type", "speaker_style", "target_audience", "formality", "terminology_policy", "address"):
            val = style.get(field)
            if val is not None and str(val).strip():
                base[field] = str(val).strip()
        return base
    base = dict(STYLE_PRESETS["auto"])
    base["preset"] = "auto"
    return base


def style_profile_text(style: str | dict | None = None) -> str:
    """Biên soạn khối hồ sơ phong cách & xưng hô đưa vào prompt dịch thủ công."""
    cfg = normalize_style_config(style)
    is_auto = (
        cfg.get("preset") == "auto"
        and cfg.get("video_type") == "auto"
        and cfg.get("formality") == "auto"
        and cfg.get("address") == "auto"
    )
    if is_auto:
        return (
            "- Phong cách & đối tượng: tự nhận diện từ tiêu đề, kênh và lời thoại "
            "(Fireship/explainer → nhanh, cô đọng, dí dỏm; tutorial → gần gũi; TED Talk → truyền cảm, có nhịp điệu; "
            "bài giảng/hội nghị → mạch lạc, chuyên nghiệp; podcast/phỏng vấn → thân mật, giữ nét riêng từng người nói).\n"
            "- Xưng hô (chọn 1 lần, khóa nhất quán cả video):\n"
            "  - Với video YouTube chia sẻ/tutorial/explainer gần gũi: người nói xưng \"mình\", "
            "nhóm của người nói là \"tụi mình\" (trang trọng hơn: \"chúng mình\"), gồm cả người xem là \"chúng ta\", "
            "người xem là \"bạn\"/\"các bạn\" — và KHÔNG chen \"ta\", \"tôi\", \"chúng tôi\" vào khi đã chọn \"mình\".\n"
            "  - Với TED Talk, bài giảng, hội nghị trang trọng hoặc phỏng vấn nhiều người nói: "
            "chọn cặp xưng hô tương xứng (\"tôi\" – \"các bạn/quý vị\", hoặc giữ đúng vai từng diễn giả) rồi giữ nhất quán 100% suốt video."
        )
    lines = [
        f"- Loại video: {cfg['video_type']} | Mức độ trang trọng: {cfg['formality']}",
        f"- Phong cách người nói: {cfg['speaker_style']}",
        f"- Đối tượng người xem: {cfg['target_audience']} | Chính sách thuật ngữ: {cfg['terminology_policy']}",
        f"- Xưng hô (khóa nhất quán cả video): {cfg['address']}",
    ]
    if cfg.get("formality") == "casual" or '"mình"' in cfg.get("address", ""):
        lines.append('- Lưu ý xưng hô: KHÔNG chen "ta", "tôi", "chúng tôi" vào khi đã chọn "mình".')
    return "\n".join(lines)


def profile_text(profile: dict) -> str:
    addr = profile.get("address")
    if isinstance(addr, dict):
        addr = ", ".join(f"{k}: {v}" for k, v in addr.items())
    parts = [
        ("Tóm tắt", profile.get("summary")),
        ("Loại video", profile.get("video_type")),
        ("Người nói", profile.get("speaker")),
        ("Người xem", profile.get("audience")),
        ("Giọng điệu", profile.get("tone")),
        ("Xưng hô", addr),
        ("Chính sách thuật ngữ", profile.get("terminology_policy")),
        ("Lưu ý văn phong", profile.get("style_notes")),
    ]
    out = []
    for label, val in parts:
        if isinstance(val, list):
            val = "; ".join(map(str, val))
        if val:
            out.append(f"{label}: {val}")
    return "\n".join(out) or "(không có)"


DELIVERIES = tuple(DELIVERY_BIAS)
DELIVERY_GUIDE = """
Giữ đúng số liệu, đơn vị, phủ định, điều kiện, mức chắc chắn, tên model, phiên bản và lệnh.
Đọc liền các câu trước và sau, đặt dấu ngắt theo cụm ý. Không thêm từ để kéo dài lời.
Trong mỗi mục có "id" và "vi", có thể thêm "delivery" nếu ngữ cảnh rõ. Chọn một giá trị
explain (giải thích), emphatic (nhấn ý), question (hỏi), rhetorical (hỏi tu từ),
transition (chuyển chủ đề), continuation (ý còn nối sang câu sau), excited (hào hứng),
calm (trầm), humorous (hài hước), sarcastic (mỉa mai) hoặc neutral. Nếu không chắc thì bỏ qua.
Không viết nhãn hay chỉ dẫn diễn xuất vào "vi".
"""


def items_to_map(data, delivery: dict | None = None) -> dict[int, str]:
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
            tone = item.get("delivery")
            if delivery is not None and tone in DELIVERIES:
                delivery[str(sid)] = tone
    return out


def ask_items(client, make_prompt: Callable[[list[dict]], str], items: list[dict], rounds: int = 3,
              delivery: dict | None = None) -> dict[int, str]:
    """Gửi một khối câu, nhận lại đúng các id. Câu bị thiếu thì hỏi lại riêng phần thiếu."""
    ids = [it["id"] for it in items]
    got: dict[int, str] = {}
    pending = items
    for _ in range(rounds):
        text = client.generate(make_prompt(pending))  # lỗi mạng, hết hạn mức... thì dừng hẳn
        try:
            tags = {}
            answer = items_to_map(parse_json(text), tags)
        except LLMError as exc:
            log.warning("Câu trả lời lỗi (%s), hỏi lại...", exc)
            continue
        for k, v in answer.items():
            if k in ids and k not in got:
                got[k] = v
                if delivery is not None and str(k) in tags:
                    delivery[str(k)] = tags[str(k)]
        pending = [it for it in items if it["id"] not in got]
        if not pending:
            return got
        log.warning("Thiếu %d/%d câu trong câu trả lời, hỏi lại phần thiếu...", len(pending), len(items))
    if len(pending) > 1:  # chia nhỏ phần còn thiếu
        half = len(pending) // 2
        got.update(ask_items(client, make_prompt, pending[:half], rounds, delivery))
        got.update(ask_items(client, make_prompt, pending[half:], rounds, delivery))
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
        "video_type": data.get("video_type", ""),
        "speaker": data.get("speaker", ""),
        "audience": data.get("audience", ""),
        "tone": data.get("tone", ""),
        "address": data.get("address", {}),
        "terminology_policy": data.get("terminology_policy", ""),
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
              save: Callable[[], None], label: str, n_lookahead: int = 2, delivery: dict | None = None) -> None:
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

        pending = [s for s in block if str(s["id"]) not in results]
        log.info("%s khối %d/%d (%d câu)...", label, bi + 1, len(blocks), len(pending))
        got = ask_items(client, make_prompt, pending, delivery=delivery)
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
        for s, (_, win) in zip(ordered, windows(ordered, dur_total, min_gap, cfg_align=ac))
    }


def _syllable_ranges(sentences: list[dict], total: float | None = None,
                     align_cfg: dict | None = None) -> dict[int, tuple[int, int]]:
    """Khoảng (min_syllables, max_syllables) mục tiêu để câu vừa đầy nhịp vừa chừa khoảng thở, không bị độn chữ."""
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    from dub.align import syllable_goal
    budgets = _syllable_budgets(sentences, total=total, align_cfg=align_cfg)
    out: dict[int, tuple[int, int]] = {}
    for s in sentences:
        sid = s["id"]
        mx = budgets[sid]
        slot = speech_slot(s)
        mn, _ = syllable_goal(slot, mx, s.get("text") or s.get("en") or "", rate, ac)
        out[sid] = (mn, mx)
    return out


def _syllable_targets(sentences: list[dict], ranges: dict[int, tuple[int, int]],
                      align_cfg: dict | None = None) -> dict[int, int]:
    """Ước lượng số âm tiết đẹp nhất (target_syllables ~ 92% khung gốc, kẹp trong [min, max])."""
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    from dub.align import syllable_goal
    out: dict[int, int] = {}
    for s in sentences:
        sid = s["id"]
        mn, mx = ranges[sid]
        slot = speech_slot(s)
        _, ideal = syllable_goal(slot, mx, s.get("text") or s.get("en") or "", rate, ac)
        out[sid] = max(mn, min(mx, ideal))
    return out


def translate_all(client, sentences: list[dict], profile: dict, user_glossary: list[dict], cfg: dict,
                  cache_path: Path, prompts_dir: Path | None = None,
                  total: float | None = None, align_cfg: dict | None = None,
                  kept: dict | None = None) -> list[dict]:
    block = int(cfg.get("block_size", 50))
    n_ctx = int(cfg.get("context_sentences", 5))
    n_look = int(cfg.get("lookahead_sentences", 2))
    fixed = {"profile": profile_text(profile), "glossary": glossary_text(user_glossary, profile)}
    t_tpl = DELIVERY_GUIDE + load_prompt("translate", prompts_dir)
    e_tpl = DELIVERY_GUIDE + load_prompt("edit", prompts_dir)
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
    draft_tags = cache.setdefault("draft_delivery", {})
    edited_tags = cache.setdefault("edited_delivery", {})
    for sid, row in (kept or {}).items():
        draft[str(sid)] = row.get("vi_draft", row["vi"]) if cfg.get("edit_pass", True) else row["vi"]
        edited[str(sid)] = row["vi"]
        if row.get("delivery") in DELIVERIES:
            edited_tags[str(sid)] = draft_tags[str(sid)] = row["delivery"]
    _run_pass(client, t_tpl, sentences,
              lambda s: {"id": s["id"], "sec": round(s["end"] - s["start"], 1),
                         "min_syllables": ranges[s["id"]][0], "target_syllables": targets[s["id"]],
                         "max_syllables": budgets[s["id"]], "en": s["text"]},
              fixed, block, n_ctx, draft, lambda s: draft.get(str(s["id"]), ""), save, "Dịch", n_look, draft_tags)
    if cfg.get("edit_pass", True):
        _run_pass(client, e_tpl, sentences,
                  lambda s: {"id": s["id"], "min_syllables": ranges[s["id"]][0],
                             "target_syllables": targets[s["id"]], "max_syllables": budgets[s["id"]],
                             "en": s["text"], "vi": draft[str(s["id"])]},
                  fixed, block, n_ctx, edited, lambda s: edited.get(str(s["id"]), ""), save, "Biên tập", n_look, edited_tags)
    rows = []
    for s in sentences:
        sid = str(s["id"])
        vi, tone = draft[sid], draft_tags.get(sid)
        if cfg.get("edit_pass", True):
            if s["id"] in (kept or {}) or not fidelity.introduces_error(s["text"], vi, edited[sid]):
                vi, tone = edited[sid], edited_tags.get(sid, tone)
            else:
                log.warning("Giữ bản dịch đầu của câu %s do bản biên tập có thể làm sai nội dung.", sid)
        rows.append({"id": s["id"], "start": s["start"], "end": s["end"], "en": s["text"],
                     "vi": vi, "vi_draft": draft[sid], **_carry_meta(s), **({"delivery": tone} if tone else {})})
    return rows


def run_translate(work: Path, cfg: dict, root: Path, client=None, align_cfg: dict | None = None,
                  topic: str | None = None, reuse: bool = True) -> None:
    from dub.llm import make_client

    sentences = read_json(work / "sentences.json")
    sync.validate_rows(sentences, source=True)
    kept = {}
    path = work / "translated.json"
    if reuse and path.exists():
        old = read_json(path)
        if not sync.matches_source(sentences, old):
            kept, missing = sync.match_translations(sentences, old)
            if not missing:
                save_rows(work, _translated_rows(sentences, kept, {}))
                return
    client = client or make_client(cfg)
    profile = read_json(work / "profile.json")
    glossary = load_glossaries(root, topic)
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    log.info("Dịch %d câu bằng %s...", len(sentences), client.name)
    rows = translate_all(client, with_pauses(work, sentences), profile, glossary, cfg, work / "translate_cache.json", root / "prompts",
                         total=meta.get("duration"), align_cfg=align_cfg, kept=kept)
    save_rows(work, rows)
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


def _attach_neighbors(item: dict, ordered_ids: list[int], vi_by_id: dict[int, str], sid: int) -> dict:
    """Gắn ngữ cảnh câu trước/sau (prev_vi / next_vi) để LLM giữ mạch liền lạc khi sửa riêng từng câu."""
    try:
        idx = ordered_ids.index(sid)
    except ValueError:
        return item
    if idx > 0:
        prev_txt = vi_by_id.get(ordered_ids[idx - 1], "").strip()
        if prev_txt:
            item["prev_vi"] = prev_txt
    if idx + 1 < len(ordered_ids):
        next_txt = vi_by_id.get(ordered_ids[idx + 1], "").strip()
        if next_txt:
            item["next_vi"] = next_txt
    return item


def export_duration_retranslate(work: Path, items: list[dict]) -> Path:
    """Xuất danh sách các câu lệch thời lượng nặng (R < 0.75 hoặc R > 1.20) ở chế độ manual để sửa nhanh bằng ChatGPT."""
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    out = manual_dir / "retranslate_duration.txt"
    header = (
        "Hãy chỉnh lại độ dài các câu thuyết minh dưới đây theo thời lượng audio thực tế sau TTS "
        "(hiện tại đọc \"actual_sec\" giây, mục tiêu \"target_sec\" giây).\n"
        "Thứ tự ưu tiên: (1) chính xác nội dung kỹ thuật và sắc thái (`may/might/could`), "
        "(2) văn nói tiếng Việt tự nhiên, nối mượt với \"prev_vi\"/\"next_vi\" (nếu có), "
        "(3) khớp khung âm tiết mục tiêu:\n"
        "- action=\"shorten\" (quá dài): viết gọn lại không vượt quá \"max_syllables\" âm tiết.\n"
        "- action=\"expand\" (quá ngắn): diễn đạt đầy đủ hơn theo đúng ý gốc tiếng Anh (TUYỆT ĐỐI không bịa thêm ý "
        "hay độn cụm văn viết rườm rà), nằm trong khoảng [\"min_syllables\", \"max_syllables\"].\n"
        "- Giữ nguyên thuật ngữ kỹ thuật, tên riêng (không thêm -s/-es), xưng hô và dùng dấu câu theo nhịp ngữ nghĩa tự nhiên.\n"
        "- Chỉ trả về mảng JSON hợp lệ: [{\"id\": 1, \"vi\": \"...\"}]. Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy.\n\n"
        "CÁC CÂU CẦN ĐIỀU CHỈNH THỜI LƯỢNG:\n"
    )
    out.write_text(header + _jsonl(items) + "\n", encoding="utf-8")
    return out


def export_qc_fix_prompt(work: Path, root: Path, align_cfg: dict | None = None) -> dict:
    """Xuất prompt gọn cho ChatGPT/Claude để viết lại CHỈ những câu bị QC gắn cờ (quá ngắn/dài/vấp TTS)."""
    from dub.align import classify, max_syllables, measured_rate, syllable_goal
    from dub.tts import effective_text

    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    rows = with_pauses(work, read_json(tr_path))
    sync.validate_translation(work, rows)
    status = sync.render_state(work, mismatch=False)
    dirty = set(status["dirty_ids"])
    if status["stale"] and not dirty:
        raise ValueError("Báo cáo QC đã cũ. Hãy chạy lại TTS trước khi sửa QC.")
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
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    ordered = sorted(rows, key=lambda r: r["start"])
    from dub.align import windows

    win_by = {
        s["id"]: (slot, win)
        for s, (slot, win) in zip(ordered, windows(ordered, total_dur, float(ac.get("min_gap", 0.18)), cfg_align=ac))
    }

    ordered_ids = [r["id"] for r in ordered]
    vi_by_id = {r["id"]: effective_text(r, shortened) for r in ordered}

    items: list[dict] = []
    if qc and qc.get("segments"):
        for seg in qc["segments"]:
            if not seg.get("manual_review") or seg["id"] in dirty:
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
            slot = speech_slot(row)
            mn, tgt = syllable_goal(slot, mx, row["en"], rate, ac)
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
                "vi": vi_by_id[sid],
            }
            if action == "rewrite_pronounce" and t_ent.get("heard"):
                item["tts_heard"] = t_ent["heard"]
            items.append(_attach_neighbors(item, ordered_ids, vi_by_id, sid))
    elif tts_idx:
        durs = {r["id"]: float((tts_idx.get(str(r["id"])) or {}).get("duration") or 0.0) for r in ordered}
        for d in classify(ordered, durs, total_dur, ac):
            if d["action"] not in ("shorten", "expand") or d["id"] in dirty:
                continue
            sid = d["id"]
            row = by_id[sid]
            mx = max_syllables(d["window"], rate, target_spd)
            mn, tgt = syllable_goal(d["slot"], mx, row["en"], rate, ac)
            item = {
                "id": sid,
                "action": d["action"],
                "issues": [f"tỷ lệ R={d['ratio']}"],
                "actual_sec": round(d["duration"], 2),
                "target_sec": round(d["slot"], 2),
                "min_syllables": mn,
                "target_syllables": tgt,
                "max_syllables": mx,
                "en": row["en"],
                "vi": vi_by_id[sid],
            }
            items.append(_attach_neighbors(item, ordered_ids, vi_by_id, sid))

    if dirty and not items:
        raise ValueError("Đã xử lý các cảnh báo cũ. Hãy chạy lại TTS để kiểm tra các câu đã sửa.")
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
        f"Dưới đây là {len(items)} câu bị hệ thống QC gắn cờ sau khi đo audio thực tế bằng VieNeu-TTS (tốc độ thực tế ~{rate:.2f} âm tiết/giây).\n"
        "Thứ tự ưu tiên khi sửa: (1) chính xác nội dung kỹ thuật và sắc thái (`may/might/could`), "
        "(2) tự nhiên và nối mượt với \"prev_vi\"/\"next_vi\" (nếu có), (3) khớp thời lượng mục tiêu:\n"
        "- action=\"expand\" (đọc xong sớm gây im lặng dư thừa): diễn đạt đầy đủ, tròn ý hơn theo đúng câu gốc \"en\" "
        "(TUYỆT ĐỐI KHÔNG bịa thông tin ngoài bản gốc, KHÔNG độn cụm văn viết rườm rà như \"một cách...\", \"tiến hành...\"), "
        "nhắm gần \"target_syllables\" trong [\"min_syllables\", \"max_syllables\"].\n"
        "- action=\"shorten\" (đọc quá dài / vượt tốc độ): viết gọn lại không vượt quá \"max_syllables\" âm tiết, giữ trọn ý kỹ thuật và thuật ngữ.\n"
        "- action=\"rewrite_pronounce\" (TTS đọc vấp / CER cao — xem thêm \"tts_heard\"): viết lại câu trôi chảy, dễ phát âm hơn với độ dài gần \"target_syllables\"; "
        "nếu lỗi do từ viết tắt/tên riêng đọc sai âm thì bổ sung IPA chuẩn espeak (tách khoảng trắng từng chữ cái đọc rời, vd `ˈeɪ ˈɛm kjˈuː pˈiː`) vào khóa \"phonemes\".\n"
        "- Dùng dấu câu theo ngữ nghĩa và nhịp thở tự nhiên (không chèn dấu phẩy máy móc); giữ thống nhất xưng hô, thuật ngữ và đúng \"id\". KHÔNG gộp/tách câu.\n\n"
        "ĐỊNH DẠNG TRẢ VỀ (chỉ gồm các \"id\" trong danh sách bên dưới, không giải thích thêm):\n"
        "Trả về mảng JSON [{\"id\": 12, \"vi\": \"...\"}] hoặc object {\"phonemes\": {...}, \"sentences\": [{\"id\": 12, \"vi\": \"...\"}]}.\n"
        "Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy.\n\n"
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
    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    delivery = {}
    got, readings_map, phonemes_map = parse_manual_full(raw_text, delivery)
    if not got and not phonemes_map and not readings_map:
        raise ValueError("Không đọc được câu dịch hay bảng IPA JSON hợp lệ nào từ nội dung đã dán.")

    rows = read_json(tr_path)
    sync.validate_translation(work, rows)
    valid_ids = {r["id"] for r in rows}
    ignored_ids = sorted(sid for sid in got if sid not in valid_ids)
    updated_ids: list[int] = []
    matched_ids: list[int] = []

    if got:
        for r in rows:
            sid = r["id"]
            if sid in got:
                matched_ids.append(sid)
                new_vi = got[sid].strip()
                tone = delivery.get(str(sid), r.get("delivery"))
                if new_vi and (new_vi != r.get("vi") or tone != r.get("delivery")):
                    r["vi"] = new_vi
                    if tone:
                        r["delivery"] = tone
                    updated_ids.append(sid)
        if updated_ids:
            save_rows(work, rows)

    if phonemes_map:
        p_path = work / "phonemes.json"
        existing_p = read_json(p_path) if p_path.exists() else {}
        if not isinstance(existing_p, dict):
            existing_p = {}
        existing_p.update(phonemes_map)
        save_phonemes(work, root, existing_p)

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
Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm). Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy. Object gồm 3 khóa:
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

MANUAL_FORMAT_PHONEMES = """Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm). Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy. Object gồm 3 khóa:
- "terms": bảng thuật ngữ bạn đã chọn cho video, mỗi mục {"en": "<thuật ngữ gốc>", "vi": "<cách viết dùng trong \"vi\">"} (giữ nguyên tiếng Anh thì "vi" trùng "en"). Không có thuật ngữ nào thì để [].
- "phonemes": từ điển IPA chuẩn espeak/VieNeu (hệ thống ưu tiên: (1) từ điển phát âm xác minh có sẵn -> (2) bộ G2P gốc của VieNeu -> (3) khóa "phonemes" này CHỈ cho từ viết tắt mới, tên ghép hoặc tên sản phẩm/công cụ hiếm dễ bị Việt hóa sai như `RabbitMQ`, `Vite`, `Supabase`, `xAI`, `PyTorch`, `GraphQL`, `kubectl`).
  - Quy tắc IPA: KHÔNG bọc `/.../`, KHÔNG dùng dấu chấm tách âm tiết, KHÔNG dùng `ɝ` (dùng `ɜː`), đặt trọng âm `ˈ` ngay TRƯỚC nguyên âm (`pˈaɪθən`, `vˈiːt`), và **tách khoảng trắng từng chữ cái** với từ viết tắt đọc rời (`"AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː"`, `"RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː"`).
  - KHÔNG liệt kê các từ tiếng Anh phổ thông VieNeu đã tự đọc chuẩn (`code`, `file`, `server`, `Docker`, `video`, `terminal`, `runtime`, `API`, `CLI`, `buffer`, `database`, `framework`...). Không có từ hiếm thì để `{}`.
- "sentences": mảng các câu đã dịch đủ mọi "id"; mỗi phần tử gồm "id", "syl" (số âm tiết bạn ước đếm) và "vi" (giữ nguyên chữ tiếng Anh chuẩn đẹp để hiện phụ đề).

Ví dụ định dạng:
{
  "terms": [
    {"en": "pull request", "vi": "pull request"},
    {"en": "deep learning", "vi": "học sâu"}
  ],
  "phonemes": {
    "RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː",
    "AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː",
    "Vite": "vˈiːt"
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


def parse_manual_full(raw: str, delivery: dict | None = None) -> tuple[dict[int, str], dict[str, str], dict[str, str]]:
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
        merged.update(items_to_map(obj, delivery))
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


_PLURAL_ALLOWLIST = frozenset({
    "windows", "skills", "actions", "docs", "sheets", "slides", "settings", "devtools",
    "props", "hooks", "tools", "types", "devops", "mlops", "gitops", "kubernetes",
    "postgres", "redis", "nextjs", "nodejs", "vuejs", "reactjs", "expressjs", "nestjs",
    "threejs", "rxjs", "axios", "pandas", "keras", "cors", "https", "css", "dns", "tls",
    "ssl", "saas", "paas", "iaas", "aws", "ios", "macos", "linux", "emacs", "jenkins",
    "prometheus", "canvas", "status", "class", "process", "address", "access", "progress",
    "focus", "bonus", "bus", "plus", "minus", "alias", "bias", "basis", "analysis", "series",
    "species", "news", "physics", "graphics", "analytics", "metrics", "basics", "generics",
    "comics", "robotics", "electronics", "logistics", "statistics", "economics", "dynamics",
    "microservices"  # chỉ bắt khi đứng sau lượng từ hoặc có singular trong terms
})
_VI_QUANTIFIER_PLURAL_RE = re.compile(
    r"\b(?:các|những|nhiều|mọi|vài|một số|hai|ba|bốn|năm)\s+"
    r"(APIs|URLs|SDKs|CLIs|LLMs|GPUs|CPUs|containers|servers|microservices|queues|brokers|exchanges|"
    r"clusters|endpoints|workers|tokens|prompts|agents|commits|branches|requests|messages|buffers|"
    r"callbacks|files|terminals|packages|modules|plugins|pipelines|threads|nodes|pods|tables|schemas)\b",
    re.IGNORECASE,
)
_MARKDOWN_RE = re.compile(r"(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|^\s*#{1,6}\s+)")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_IPA_BAD_CHARS_RE = re.compile(
    r"[0-9A-ZàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđĐ!?;,@#$%^&*(){}<>\"'=+]")


def _scan_raw_reply_meta(raw: str) -> dict:
    """Quét cấu trúc JSON thô trong reply.txt để bắt trùng ID trong cùng 1 khối, ID trống và số syl LLM tự khai báo."""
    duplicate_ids: list[int] = []
    empty_ids: list[int] = []
    all_seen_ids: set[int] = set()
    declared_syl: dict[int, int] = {}

    for obj in _json_blocks(raw):
        data = obj
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list)]
            data = (data["sentences"] if isinstance(data.get("sentences"), list)
                    else next((v for v in lists if any(isinstance(i, dict) and "id" in i for i in v)), [data]))
        if not isinstance(data, list):
            continue
        block_seen: set[int] = set()
        for item in data:
            if not isinstance(item, dict) or "id" not in item:
                continue
            try:
                sid = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            all_seen_ids.add(sid)
            if sid in block_seen and sid not in duplicate_ids:
                duplicate_ids.append(sid)
            block_seen.add(sid)
            text = " ".join(str(item.get("vi") or item.get("text") or item.get("translation") or "").split())
            if not text and sid not in empty_ids:
                empty_ids.append(sid)
            if item.get("syl") is not None:
                try:
                    declared_syl[sid] = int(item["syl"])
                except (TypeError, ValueError):
                    pass
    return {
        "duplicate_ids": sorted(duplicate_ids),
        "empty_ids": sorted(empty_ids),
        "all_seen_ids": all_seen_ids,
        "declared_syl": declared_syl,
    }


def validate_translation(rows: list[dict], terms: list[dict] | None = None, phonemes: dict[str, str] | None = None,
                         root: Path | None = None, style: str | dict | None = None, raw_text: str | None = None,
                         syllables: dict[int, int] | None = None) -> dict:
    """Kiểm tra tự động bằng Python mọi ràng buộc định lượng & nhất quán cho bản dịch trước khi đưa vào TTS.

    LLM chịu trách nhiệm ngôn ngữ; Python kiểm tra: trùng/lạ ID, nhất quán thuật ngữ, đuôi -s/-es tiếng Anh,
    markdown/emoji, trộn xưng hô, mở đầu câu bằng 'Nó'/'Chúng', lặp chủ ngữ 3+ câu liền, sai lệch đếm âm tiết,
    và ký tự IPA không hợp lệ / IPA Oxford trùng với từ điển hệ thống.
    """
    from dub.textnorm import count_syllables_bilingual, normalize_bilingual

    valid_ids = {r["id"] for r in rows}
    raw_meta = _scan_raw_reply_meta(raw_text) if raw_text else {
        "duplicate_ids": [], "empty_ids": [], "all_seen_ids": set(), "declared_syl": {},
    }
    duplicate_ids = raw_meta["duplicate_ids"]
    unknown_ids = sorted(sid for sid in raw_meta["all_seen_ids"] if sid not in valid_ids)
    empty_ids = sorted(set(raw_meta["empty_ids"]) | {r["id"] for r in rows if not str(r.get("vi") or "").strip()})

    # 1. Kiểm tra nhất quán thuật ngữ & đuôi số nhiều -s/-es
    term_issues: list[dict] = []
    seen_term_flag: set[tuple[int, str]] = set()
    norm_terms = _normalize_terms(terms or [])
    kept_multi = [t["en"] for t in norm_terms if t["vi"].lower() == t["en"].lower() and " " in t["en"]]
    for r in rows:
        sid = r["id"]
        en_txt = str(r.get("en") or "")
        vi_txt = str(r.get("vi") or "")
        if not vi_txt:
            continue
        for t in norm_terms:
            en_t, vi_t = t["en"], t["vi"]
            if len(en_t) < 2:
                continue
            if vi_t.lower() != en_t.lower():
                # Bỏ qua các cụm thuật ngữ dài hơn được giữ nguyên tiếng Anh (vd 'message broker' khi kiểm 'message')
                vi_masked = vi_txt
                for km in kept_multi:
                    if en_t.lower() in km.lower() and km.lower() != en_t.lower():
                        vi_masked = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(km) + r"(?![A-Za-z0-9_])", "", vi_masked, flags=re.IGNORECASE)
                # Thuật ngữ đã chọn dịch sang tiếng Việt -> kiểm tra có bị lọt nguyên tiếng Anh không
                pat_en = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(en_t) + r"(?:s|es)?(?![A-Za-z0-9_])", re.IGNORECASE)
                if pat_en.search(en_txt) and pat_en.search(vi_masked) and vi_t.lower() not in vi_txt.lower():
                    key = (sid, f"untranslated:{en_t.lower()}")
                    if key not in seen_term_flag:
                        seen_term_flag.add(key)
                        term_issues.append({
                            "id": sid, "term": en_t, "expected": vi_t,
                            "reason": f"lọt '{en_t}' chưa dịch theo bảng thuật ngữ ('{vi_t}')",
                        })
            else:
                # Thuật ngữ giữ tiếng Anh -> kiểm tra đuôi số nhiều -s/-es thừa
                if not en_t.lower().endswith("s") and en_t.lower() not in _PLURAL_ALLOWLIST:
                    pl_pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(en_t) + r"(?:s|es)(?![A-Za-z0-9_])", re.IGNORECASE)
                    m = pl_pat.search(vi_txt)
                    if m and m.group(0).lower() not in _PLURAL_ALLOWLIST - {"microservices"}:
                        key = (sid, f"plural:{m.group(0).lower()}")
                        if key not in seen_term_flag:
                            seen_term_flag.add(key)
                            term_issues.append({
                                "id": sid, "term": en_t, "found": m.group(0),
                                "reason": f"còn đuôi số nhiều tiếng Anh '{m.group(0)}' (nên dùng '{en_t}')",
                            })
        for m in _VI_QUANTIFIER_PLURAL_RE.finditer(vi_txt):
            w = m.group(1)
            key = (sid, f"plural:{w.lower()}")
            if key not in seen_term_flag:
                seen_term_flag.add(key)
                term_issues.append({
                    "id": sid, "term": w.rstrip("s"), "found": w,
                    "reason": f"còn đuôi số nhiều tiếng Anh sau lượng từ Việt ('{m.group(0)}')",
                })

    # 2. Kiểm tra định dạng (markdown, emoji, ngoặc kép trang trí bọc cả câu)
    format_issues: list[dict] = []
    for r in rows:
        sid, vi_txt = r["id"], str(r.get("vi") or "").strip()
        if not vi_txt:
            continue
        if _MARKDOWN_RE.search(vi_txt):
            format_issues.append({"id": sid, "reason": "chứa ký hiệu markdown (**, __, `, #)"})
        if _EMOJI_RE.search(vi_txt):
            format_issues.append({"id": sid, "reason": "chứa emoji trong lời đọc"})
        if len(vi_txt) >= 4 and ((vi_txt[0] == '"' and vi_txt[-1] == '"') or (vi_txt[0] == "“" and vi_txt[-1] == "”")):
            format_issues.append({"id": sid, "reason": "bọc cả câu trong ngoặc kép trang trí"})

    # 3. Kiểm tra văn phong & liền mạch (trộn xưng hô, mở đầu "Nó"/"Chúng", lặp chủ ngữ 3+ câu liền)
    style_issues: list[dict] = []
    speakers = {r.get("speaker") for r in rows if r.get("speaker")}
    multi_speaker = len(speakers) > 1 or normalize_style_config(style).get("video_type") in ("interview", "podcast")
    if not multi_speaker:
        minh_ids = [r["id"] for r in rows if re.search(r"\b(?:mình|tụi mình|chúng mình)\b", str(r.get("vi") or ""), re.IGNORECASE)]
        if len(minh_ids) >= 2:
            for r in rows:
                vi_txt = str(r.get("vi") or "")
                m = re.search(r"\b(tôi|chúng tôi|ta có thể|ta sẽ|ta thấy)\b", vi_txt, re.IGNORECASE)
                if m:
                    style_issues.append({"id": r["id"], "reason": f"trộn xưng hô ('{m.group(1)}' khi cả video đang xưng 'mình')"})
    openers: list[tuple[int, str]] = []
    for r in rows:
        sid, vi_txt = r["id"], str(r.get("vi") or "").strip()
        if not vi_txt:
            continue
        if re.match(r"^(?:Nó|Chúng)\b", vi_txt):
            style_issues.append({"id": sid, "reason": "mở đầu câu bằng 'Nó'/'Chúng'"})
        first = re.match(r"^([A-Za-zÀ-ỹ0-9_.-]+)", vi_txt)
        openers.append((sid, first.group(1).lower() if first else ""))
    run_len = 1
    for i in range(1, len(openers)):
        tok = openers[i][1]
        if tok and tok == openers[i - 1][1] and tok not in {"và", "nhưng", "còn", "khi", "nếu", "để"}:
            run_len += 1
            if run_len == 3:
                style_issues.append({
                    "id": openers[i][0],
                    "reason": f"3 câu liên tiếp cùng mở đầu bằng '{tok}' (nên đa dạng/lược chủ ngữ)",
                })
        else:
            run_len = 1

    # 4. Kiểm tra sai lệch giữa số âm tiết LLM tự khai ("syl") và Python đo thực tế
    syl_mismatch: list[dict] = []
    declared_syl = raw_meta["declared_syl"]
    for r in rows:
        sid = r["id"]
        if sid not in declared_syl:
            continue
        actual_syl = (syllables or {}).get(sid)
        if actual_syl is None:
            actual_syl = count_syllables_bilingual(normalize_bilingual(str(r.get("vi") or "")))
        diff = actual_syl - declared_syl[sid]
        if abs(diff) >= 4:
            syl_mismatch.append({"id": sid, "declared": declared_syl[sid], "actual": actual_syl, "diff": diff})

    # 5. Kiểm tra bảng IPA phonemes (ký tự không hợp lệ & mục Oxford trùng với phonemes_en.csv / sea-g2p)
    ipa_invalid: list[dict] = []
    ipa_redundant: list[str] = []
    if phonemes:
        for term, ipa in phonemes.items():
            if _IPA_BAD_CHARS_RE.search(str(ipa)):
                ipa_invalid.append({"term": term, "ipa": ipa, "reason": "chứa ký tự không thuộc bảng IPA espeak/VieNeu"})
        if root is not None:
            base_map = load_ipa_phonemes(root, work=None, filter_redundant=False)
            _, ipa_redundant = filter_redundant_phonemes(phonemes, base_map)

    fidelity_issues = fidelity.review(rows)
    summary: list[str] = []
    if fidelity_issues:
        samples = ", ".join(f"#{i['id']} {i['reason']}" for i in fidelity_issues[:5])
        summary.append(f"{len(fidelity_issues)} chi tiết cần đối chiếu với bản gốc · {samples}")
    if duplicate_ids:
        summary.append(f"Trùng ID trong cùng khối JSON: {duplicate_ids[:10]}")
    if unknown_ids:
        summary.append(f"ID không tồn tại trong video: {unknown_ids[:10]}")
    if empty_ids:
        summary.append(f"Câu dịch trống: {empty_ids[:10]}")
    if term_issues:
        summary.append(f"{len(term_issues)} lỗi nhất quán thuật ngữ / đuôi -s (vd ID {term_issues[0]['id']}: {term_issues[0]['reason']})")
    if format_issues:
        summary.append(f"{len(format_issues)} lỗi định dạng markdown/emoji (ID {[x['id'] for x in format_issues[:6]]})")
    if style_issues:
        summary.append(f"{len(style_issues)} cảnh báo văn phong/liền mạch (vd ID {style_issues[0]['id']}: {style_issues[0]['reason']})")
    if ipa_invalid:
        summary.append(f"{len(ipa_invalid)} mục IPA có ký tự không hợp lệ ({[x['term'] for x in ipa_invalid[:6]]})")
    if ipa_redundant:
        summary.append(f"{len(ipa_redundant)} mục IPA Oxford trùng từ điển hệ thống sẽ tự bỏ qua khi đọc TTS ({ipa_redundant[:6]})")
    if syl_mismatch:
        summary.append(f"{len(syl_mismatch)} câu LLM tự đếm lệch >=4 âm tiết so với Python (ID {[x['id'] for x in syl_mismatch[:6]]})")

    warning_count = (
        len(duplicate_ids) + len(unknown_ids) + len(empty_ids) + len(term_issues)
        + len(format_issues) + len(style_issues) + len(ipa_invalid) + len(fidelity_issues)
    )
    return {
        "ok": warning_count == 0,
        "warning_count": warning_count,
        "duplicate_ids": duplicate_ids,
        "unknown_ids": unknown_ids,
        "empty_ids": empty_ids,
        "term_issues": term_issues,
        "fidelity_issues": fidelity_issues,
        "format_issues": format_issues,
        "style_issues": style_issues,
        "syl_mismatch": syl_mismatch,
        "ipa_invalid": ipa_invalid,
        "ipa_redundant": ipa_redundant,
        "summary": summary,
    }


def save_rows(work: Path, rows: list[dict]) -> None:
    sync.validate_translation(work, rows)
    path = work / "translated.json"
    old = read_json(path) if path.exists() else []
    if old == rows:
        return
    if old:
        shutil.copyfile(path, work / "translated.prev.json")
    old_by_id = {r["id"]: r for r in old}
    changed = [r["id"] for r in rows if r != old_by_id.get(r["id"])]
    sync.mark_edited(work, changed)
    # Bản đọc rút gọn / mở rộng phụ thuộc cả lời dịch lẫn độ dài khung.
    sh_path = work / "shortened.json"
    if sh_path.exists():
        shortened = read_json(sh_path)
        unchanged = {str(r["id"]) for r in rows if r["id"] in old_by_id and
                     all(r.get(k) == old_by_id[r["id"]].get(k) for k in ("start", "end", "en", "vi"))}
        kept = {sid: item for sid, item in shortened.items() if sid in unchanged}
        if kept != shortened:
            write_json(sh_path, kept)
    write_json(path, rows)
    write_srt_preview(work, rows)


def _translated_rows(sentences: list[dict], kept: dict, got: dict, delivery: dict | None = None) -> list[dict]:
    result = []
    for s in sentences:
        sid = s["id"]
        old = kept.get(sid, {})
        vi = old["vi"] if old else got[sid]
        tone = old.get("delivery") if old else (delivery or {}).get(str(sid))
        result.append({"id": sid, "start": s["start"], "end": s["end"], "en": s["text"],
                       "vi": vi, "vi_draft": old.get("vi_draft", vi), **_carry_meta(s),
                       **({"delivery": tone} if tone in DELIVERIES else {})})
    return result


def _remember_source(work: Path, sentences: list[dict], pending: list[int]) -> None:
    manifest = work / "manual/source.json"
    previous = read_json(manifest) if manifest.exists() else {}
    reply = work / "manual/reply.txt"
    stale = previous.get("stale_reply")
    if previous.get("source") != sync.digest(sentences) and reply.exists():
        raw = reply.read_text(encoding="utf-8-sig")
        # Dự án cũ chưa có source.json nhưng có thể đang giữ đúng phản hồi đã nhập.
        dst = work / "translated.json"
        if (previous or pending or not dst.exists() or
                parse_manual_replies(raw) != {r["id"]: r["vi"] for r in read_json(dst)}):
            stale = sync.digest(raw)
    write_json(manifest, {"source": sync.digest(sentences), "pending": pending, "stale_reply": stale})


def sync_manual(work: Path, root: Path, align_cfg: dict | None = None, topic: str | None = None,
                style=None, *, stop_on_missing: bool = True) -> list[int]:
    """Không thay bản dịch đang dùng cho tới khi đủ hết câu nguồn mới."""
    path = work / "translated.json"
    if not path.exists():
        return []
    sentences, rows = read_json(work / "sentences.json"), read_json(path)
    if sync.matches_source(sentences, rows):
        sync.validate_rows(rows)
        return []
    kept, missing = sync.match_translations(sentences, rows)
    if not missing:
        save_rows(work, _translated_rows(sentences, kept, {}))
        _remember_source(work, sentences, [])
        log.info("Đã đồng bộ %d câu gốc và giữ các bản dịch tương thích.", len(sentences))
        return []
    _remember_source(work, sentences, missing)
    export_manual_prompt(work, root, align_cfg, topic, only_ids=missing, engine="vieneu", style=style)
    if stop_on_missing:
        raise ValueError(f"Đã giữ {len(kept)} câu. Cần dịch {len(missing)} câu thay đổi trong "
                         f"{work / 'manual/missing.txt'}. Thay nội dung reply.txt bằng JSON mới rồi nhập lại.")
    return missing


def export_manual_prompt(work: Path, root: Path, align_cfg: dict | None = None, topic: str | None = None,
                         only_ids: list[int] | None = None, engine: str | None = None,
                         style: str | dict | None = None) -> tuple[Path, Path]:
    """Xuất 1 file prompt.txt chứa toàn bộ yêu cầu + câu cần dịch (hoặc missing.txt nếu chỉ xuất câu thiếu)."""
    sentences = read_json(work / "sentences.json")
    sync.validate_rows(sentences, source=True)
    if only_ids is None:
        if sync_manual(work, root, align_cfg, topic, style, stop_on_missing=False):
            return work / "manual/missing.txt", work / "manual/reply.txt"
        _remember_source(work, sentences, [])
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    sentences = with_pauses(work, sentences)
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
    if engine == "vieneu":
        verified = verified_ipa_terms_in_sentences(root, subset)
        if verified:
            fmt_block += (
                "\n\nTừ điển phát âm xác minh của hệ thống đã có sẵn cho các từ sau trong video này "
                "(KHÔNG cần ghi lại vào \"phonemes\"): " + ", ".join(verified[:25]) + "."
            )

    if only_ids is not None:
        gloss_txt = terms_block(load_terms(work), "THUẬT NGỮ ĐÃ CHỌN Ở PHẦN TRƯỚC (dùng đúng như vậy):")
    elif topic:
        matched_g = matched_glossary_terms(root, subset, topic)
        gloss_txt = terms_block(matched_g, "THUẬT NGỮ DÙNG CHUNG TỪ GLOSSARY CHỦ ĐỀ (ưu tiên giữ nhất quán giữa các video):")
    else:
        gloss_txt = ""

    prompt = render(
        load_prompt("manual_translate", root / "prompts"),
        title=meta.get("title") or "(không rõ)",
        channel=meta.get("channel") or "(không rõ)",
        style_profile=style_profile_text(style),
        glossary=gloss_txt,
        output_format=fmt_block + "\n" + DELIVERY_GUIDE,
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
                        topic: str | None = None, engine: str | None = None,
                        style: str | dict | None = None) -> dict:
    """Đọc reply.txt từ ChatGPT, kiểm tra ràng buộc bằng Python (thiếu/trùng ID, thuật ngữ, văn phong, IPA, độ dài),
    rồi ghi translated.json + readings.json/phonemes.json + out/vi_nhap.srt."""
    from dub.align import classify
    from dub.textnorm import count_syllables, count_syllables_bilingual, normalize, normalize_bilingual

    sentences = read_json(work / "sentences.json")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rpath = Path(reply_path) if reply_path else (work / "manual" / "reply.txt")
    if not rpath.exists():
        raise FileNotFoundError(f"Không tìm thấy file câu trả lời: {rpath}. Hãy dán JSON từ ChatGPT vào đó trước.")
    raw = rpath.read_text(encoding="utf-8-sig")
    manifest = work / "manual/source.json"
    state = read_json(manifest) if manifest.exists() else {}
    if state and (state["source"] != sync.digest(sentences) or state.get("stale_reply") == sync.digest(raw)):
        raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt và dán phản hồi mới.")
    delivery = {}
    got, readings_map, phonemes_map = parse_manual_full(raw, delivery)
    dst = work / "translated.json"
    old = read_json(dst) if dst.exists() else []
    kept = {}
    if old and not sync.matches_source(sentences, old):
        kept, pending = sync.match_translations(sentences, old)
        if not pending or pending != state.get("pending") or set(got) - set(pending):
            raise ValueError("Câu gốc đã thay đổi. Hãy tạo lại prompt và chỉ dán các ID yêu cầu.")
        got.update({sid: r["vi"] for sid, r in kept.items()})
    terms = parse_manual_terms(raw)
    if terms:
        if kept:
            terms = _normalize_terms([*load_terms(work), *terms])
        write_json(work / "terms.json", terms)
    if not got:
        raise ValueError(f"Không đọc được câu dịch JSON nào trong {rpath}. Hãy chắc chắn đã dán kết quả từ ChatGPT.")

    missing = [s["id"] for s in sentences if s["id"] not in got]
    if missing:
        miss_path, _ = export_manual_prompt(work, root, align_cfg=align_cfg, topic=topic,
                                            only_ids=missing, engine=engine, style=style)
        return {"ok": False, "missing": missing, "missing_file": miss_path,
                "found": len(sentences) - len(missing), "total": len(sentences)}

    if old and sync.matches_source(sentences, old):
        for row in old:
            if row.get("delivery") and row["vi"] == got.get(row["id"]):
                delivery.setdefault(str(row["id"]), row["delivery"])
    rows = _translated_rows(sentences, kept, got, delivery)
    save_rows(work, rows)
    readings_path = work / "readings.json"
    if readings_map:
        if kept and readings_path.exists():
            readings_map = {**read_json(readings_path), **readings_map}
        write_json(readings_path, readings_map)
    phonemes_path = work / "phonemes.json"
    if phonemes_map:
        if kept and phonemes_path.exists():
            phonemes_map = {**read_json(phonemes_path), **phonemes_map}
        save_phonemes(work, root, phonemes_map)
    if state.get("pending"):
        write_json(manifest, {"source": sync.digest(sentences)})
        if kept and reply_path in (None, work / "manual/reply.txt"):
            # Có thể dán nối các sửa đổi độ dài vào cùng một file đầy đủ.
            (work / "manual/partial_reply.txt").write_text(raw, encoding="utf-8")
            write_json(work / "manual/reply.txt", {"terms": load_terms(work), "phonemes": phonemes_map,
                       "sentences": [{k: r[k] for k in ("id", "vi", "delivery") if k in r} for r in rows]})
        export_manual_prompt(work, root, align_cfg, topic, engine=engine, style=style)
    (work / "manual/missing.txt").unlink(missing_ok=True)

    # Ước lượng nhanh những câu còn dài hơn khung 1,25x để người dùng nắm trước
    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    if engine == "vieneu":
        from dub.tts import expand_phoneme_keys, voice_ipa

        ipa = voice_ipa(expand_phoneme_keys(load_ipa_phonemes(root, work)))
        est_durs = {r["id"]: count_syllables_bilingual(normalize_bilingual(r["vi"]), ipa) / rate for r in rows}
    else:
        readings = load_tts_readings(root, topic, work=work)
        est_durs = {r["id"]: count_syllables(normalize(r["vi"], readings)) / rate for r in rows}
    syl_map = {r["id"]: round(est_durs[r["id"]] * rate) for r in rows}
    budgets = _syllable_budgets(sentences, total=total_dur, align_cfg=ac)
    decisions = classify(sorted(rows, key=lambda r: r["start"]), est_durs, total_dur, ac)
    over = [
        {"id": d["id"], "syllables": round(d["duration"] * rate), "max_syllables": budgets[d["id"]],
         "vi": got[d["id"]]}
        for d in decisions if d["action"] == "shorten"
    ]
    length_fix = _export_length_fix(work, with_pauses(work, sentences), got, syl_map, total_dur, ac)
    eff_terms = terms or load_terms(work)
    validation = validate_translation(
        rows, terms=eff_terms, phonemes=phonemes_map, root=root, style=style, raw_text=raw, syllables=syl_map,
    )
    return {
        "ok": True, "total": len(rows), "over_budget": over, "translated_path": dst,
        "readings_count": len(readings_map), "readings_path": readings_path if readings_map else None,
        "phonemes_count": len(phonemes_map), "phonemes_path": phonemes_path if phonemes_map else None,
        "length_fix": length_fix,
        "validation": validation,
    }


def _export_length_fix(work: Path, sentences: list[dict], got: dict[int, str], syllables: dict[int, int],
                       total: float, align_cfg: dict) -> dict:
    """Ngay sau khi import: câu nào nằm ngoài [min_syllables, max_syllables] thì xuất manual/fix_length.txt
    (prompt ngắn dán tiếp vào cùng cuộc trò chuyện), kèm ngữ cảnh câu kề để giữ mạch liền lạc."""
    ranges = _syllable_ranges(sentences, total=total, align_cfg=align_cfg)
    targets = _syllable_targets(sentences, ranges, align_cfg=align_cfg)
    # Prompt nhắm sàn 0,85 nhưng chỉ cảnh báo câu ngắn RÕ RỆT (sàn 0,80, vẫn giữ giới hạn chống độn chữ):
    # đo trên 4 video, mức này bắt 39/51 câu lỗi im lặng thật và báo nhầm 37 câu (sàn 0,85: báo nhầm 77).
    check_ratio = float(align_cfg.get("length_check_ratio", 0.80))
    floors = _syllable_ranges(sentences, total=total, align_cfg={**align_cfg, "min_syllable_ratio": check_ratio})
    ordered_ids = [s["id"] for s in sorted(sentences, key=lambda x: x["start"])]
    items: list[dict] = []
    for s in sentences:
        sid = s["id"]
        mn, mx = ranges[sid]
        n = syllables[sid]
        if floors[sid][0] <= n <= mx:
            continue
        item = {"id": sid, "action": "expand" if n < mn else "shorten", "sec": round(s["end"] - s["start"], 1),
                "syl_now": n, "target_syllables": targets[sid], "min_syllables": mn, "max_syllables": mx,
                "en": s["text"], "vi": got[sid]}
        items.append(_attach_neighbors(item, ordered_ids, got, sid))
    path = work / "manual" / "fix_length.txt"
    if not items:
        path.unlink(missing_ok=True)
        return {"short": [], "long": [], "path": None}
    header = (
        f"Có {len(items)} câu bạn vừa dịch chưa khớp độ dài (\"syl_now\" là số âm tiết Python đo được; "
        "từ tiếng Anh tính theo âm đọc). Hãy viết lại ĐÚNG các câu dưới đây theo thứ tự ưu tiên: "
        "(1) chính xác nội dung kỹ thuật và sắc thái (`may/might/could`), "
        "(2) văn nói tự nhiên, nối mượt với \"prev_vi\"/\"next_vi\" (nếu có), "
        "(3) gần \"target_syllables\" (lệch tối đa ±2 khi không làm mất ý):\n"
        "- action=\"expand\" (quá ngắn, dễ để lại khoảng im lặng): diễn đạt đầy đủ, tròn ý hơn theo đúng "
        "câu gốc \"en\"; KHÔNG bịa thêm thông tin, KHÔNG độn cụm văn viết rườm rà "
        "(\"một cách...\", \"tiến hành...\").\n"
        "- action=\"shorten\" (quá dài, sẽ bị tua nhanh): viết gọn lại, không vượt \"max_syllables\", giữ trọn ý kỹ thuật.\n"
        "- Dùng dấu câu theo ngữ nghĩa và nhịp thở tự nhiên; giữ nguyên xưng hô, thuật ngữ và tên riêng; không gộp/tách câu.\n"
        "Chỉ trả về mảng JSON cho đúng các \"id\" bên dưới: [{\"id\": 12, \"syl\": 14, \"vi\": \"...\"}] "
        "(\"syl\" = số âm tiết bạn ước đếm). Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy.\n"
        "(Dán kết quả nối vào CUỐI file manual/reply.txt rồi chạy lại import-translate: bản sau ghi đè bản trước.)\n\n"
    )
    header += terms_block(load_terms(work), "THUẬT NGỮ ĐÃ CHỌN (dùng đúng như vậy):") + "CÁC CÂU CẦN SỬA ĐỘ DÀI:\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + _jsonl(items) + "\n", encoding="utf-8")
    return {"short": [it["id"] for it in items if it["action"] == "expand"],
            "long": [it["id"] for it in items if it["action"] == "shorten"], "path": path}
