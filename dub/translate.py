"""Khâu 5 — xuất prompt, nhập và kiểm tra bản dịch thủ công.

`sentences.json` và `translated.json` dùng chung khóa `id`; không bao giờ gộp hay tách câu.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
from pathlib import Path

from dub import fidelity, sync
from dub.prosody import DELIVERY_BIAS
from dub.vad import speech_slot, with_pauses
from dub.utils import log, read_json, write_json

ROOT = Path(__file__).resolve().parent.parent
IPA_FILE = Path("dub/assets/phonemes_en.csv")


# ---------------------------------------------------------------- dữ liệu dùng chung

def verified_ipa_terms_in_sentences(root: Path, sentences: list[dict]) -> list[str]:
    """Trả về các thuật ngữ ASCII đã có trong từ điển phát âm xác minh phonemes_en.csv và xuất hiện trong video."""
    csv_path = root / IPA_FILE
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
    csv_path = root / IPA_FILE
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


STYLE_PRESETS: dict[str, dict[str, str]] = {
    "auto": {
        "label": "Tự động theo video",
        "video_type": "auto",
        "speaker_style": "tự nhận diện từ tiêu đề, kênh và lời thoại",
        "target_audience": "người xem Việt Nam đúng đối tượng của video gốc",
        "formality": "auto",
        "address": "auto",
    },
    "technical_explainer": {
        "label": "Giải thích kỹ thuật nhanh (Fireship)",
        "video_type": "technical_explainer",
        "speaker_style": "nhanh, cô đọng, sắc sảo, pha chút dí dỏm",
        "target_audience": "lập trình viên Việt Nam",
        "formality": "casual",
        "address": 'người nói xưng "mình", nhóm của người nói là "tụi mình", gồm cả người xem là "chúng ta", người xem là "bạn"/"các bạn"',
    },
    "tutorial": {
        "label": "Tutorial lập trình",
        "video_type": "tutorial",
        "speaker_style": "gần gũi, hướng dẫn trực tiếp, rõ từng bước",
        "target_audience": "lập trình viên và người học lập trình Việt Nam",
        "formality": "casual",
        "address": 'người nói xưng "mình", nhóm là "tụi mình", cùng làm với người xem là "chúng ta", người xem là "bạn"/"các bạn"',
    },
    "ted_talk": {
        "label": "TED Talk / Diễn thuyết",
        "video_type": "ted_talk",
        "speaker_style": "truyền cảm, có nhịp điệu, mạch lạc và giàu hình ảnh",
        "target_audience": "khán giả Việt Nam phổ thông",
        "formality": "semi_formal",
        "address": 'người nói xưng "tôi", gọi khán giả là "các bạn", gồm cả khán giả là "chúng ta"',
    },
    "podcast": {
        "label": "Podcast / Trò chuyện",
        "video_type": "podcast",
        "speaker_style": "thân mật, trò chuyện tự nhiên, đời thường",
        "target_audience": "người nghe Việt Nam",
        "formality": "casual",
        "address": 'tự nhiên theo mối quan hệ người nói ("mình" – "bạn" / "tụi mình"), giữ riêng phong cách và xưng hô của từng diễn giả nếu có nhiều người',
    },
    "lecture": {
        "label": "Bài giảng / Học thuật",
        "video_type": "lecture",
        "speaker_style": "mạch lạc, chuẩn xác, dễ hiểu mà không khô cứng",
        "target_audience": "sinh viên và người học chuyên sâu",
        "formality": "semi_formal",
        "address": 'người nói xưng "tôi", gọi người học là "các bạn", cùng phân tích là "chúng ta"',
    },
    "interview": {
        "label": "Phỏng vấn / Hỏi đáp",
        "video_type": "interview",
        "speaker_style": "tự nhiên, giữ nguyên sắc thái và cá tính riêng của từng người nói",
        "target_audience": "người xem Việt Nam",
        "formality": "semi_formal",
        "address": 'giữ nhất quán đúng vai giữa người hỏi và khách mời (vd "tôi" – "bạn" hoặc "mình" – "bạn" tùy mức thân mật)',
    },
    "conference_talk": {
        "label": "Hội nghị công nghệ / Keynote",
        "video_type": "conference_talk",
        "speaker_style": "chuyên nghiệp, tự tin, súc tích và tự nhiên",
        "target_audience": "kỹ sư phần mềm và cộng đồng công nghệ Việt Nam",
        "formality": "semi_formal",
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
        for field in ("video_type", "speaker_style", "target_audience", "formality", "address"):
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
        f"- Đối tượng người xem: {cfg['target_audience']}",
        f"- Xưng hô (khóa nhất quán cả video): {cfg['address']}",
    ]
    if cfg.get("formality") == "casual" or '"mình"' in cfg.get("address", ""):
        lines.append('- Lưu ý xưng hô: KHÔNG chen "ta", "tôi", "chúng tôi" vào khi đã chọn "mình".')
    return "\n".join(lines)


DELIVERIES = tuple(DELIVERY_BIAS)
DELIVERY_GUIDE = """
Giữ đúng số liệu, đơn vị, phủ định, điều kiện, mức chắc chắn, tên model, phiên bản và lệnh.
Đọc liền các câu trước và sau, đặt dấu ngắt theo cụm ý. Không thêm từ để kéo dài lời.
Xác định điểm nhấn bằng trật tự từ, nhịp nghỉ bằng dấu câu và ngữ điệu từng câu bằng "delivery". Chọn một giá trị
explain (giải thích), emphatic (nhấn ý), question (hỏi), rhetorical (hỏi tu từ),
transition (chuyển chủ đề), continuation (ý còn nối sang câu sau), excited (hào hứng),
calm (trầm), humorous (hài hước), sarcastic (mỉa mai) hoặc neutral. Nếu không chắc thì bỏ qua.
Không viết nhãn hay chỉ dẫn diễn xuất vào "vi".
"""


def _validate_manual_block(block: dict) -> None:
    """Kiểm tra phản hồi có mã phiên bản trước khi đọc bằng bộ phân tích JSON cũ."""
    sentences = block.get("sentences", [])
    if not isinstance(sentences, list):
        raise ValueError("Cần danh sách câu trong sentences.")
    for row in sentences:
        if (not isinstance(row, dict) or type(row.get("id")) is not int
                or not isinstance(row.get("vi"), str) or not row["vi"].strip()):
            raise ValueError("Mỗi câu phải có ID số nguyên và lời thoại vi dạng văn bản.")
    ipa = block.get("phonemes", {})
    if not isinstance(ipa, dict) or any(not k.strip() or not isinstance(v, str) or not v.strip()
                                        for k, v in ipa.items()):
        raise ValueError("phonemes phải là từ điển tên và phiên âm IPA dạng văn bản.")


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


def _jsonl(rows: list[dict]) -> str:
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)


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


def write_srt_preview(work: Path, rows: list[dict]) -> None:
    from dub.subtitles import write_srt

    write_srt(work / "out" / "vi_nhap.srt", [(r["start"], r["end"], r["vi"]) for r in rows])


# ---------------------------------------------------------------- gợi ý sửa câu theo thời lượng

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


_DELTA_GUIDE = (
    "Dựa vào syl_now và delta_syllables để sửa. Dấu + là tăng, dấu - là giảm. "
    "delta_sec là số giây chênh với mục tiêu. Khoảng nghỉ gốc đã được trừ, không thêm chữ để lấp khoảng nghỉ. "
    "Nếu không thể đạt đích mà vẫn đúng ý, ưu tiên lời nói tự nhiên, không thêm thông tin.\n"
)


def duration_advice(row: dict, vi: str, action: str, entry: dict, window: float,
                    rate: float, cfg: dict, *, requested_sec: float | None = None) -> dict:
    """Dùng số âm tiết và thời lượng thực đã đọc để tính phần cần chỉnh."""
    from dub.align import max_syllables, syllable_goal
    from dub.textnorm import count_syllables_bilingual, normalize_bilingual

    slot = speech_slot(row)
    actual = float(entry.get("duration") or 0)
    n = int(entry.get("syllables") or count_syllables_bilingual(normalize_bilingual(vi)))
    target = slot if requested_sec is None else requested_sec
    mx = max_syllables(window, rate, float(cfg.get("shorten_target_speed", 1.05)))
    mn, goal = syllable_goal(slot, mx, row["en"], rate, cfg)
    if action == "shorten" and actual > 0 and n > 1:
        if requested_sec is None:
            target = min(target, actual - min(actual / 2, 1 / rate))
        mx = max(1, min(n - 1, n - round((actual - target) * rate)))
        mn = min(mn, mx)
        goal = mx
    elif action == "expand" and actual > 0 and target > actual:
        # Không ép kéo dài lời cảm thán hoặc lời chào ngắn.
        if len(row["en"].split()) > 3:
            delta = round((slot * float(cfg.get("target_syllable_ratio", .92)) - actual) * rate)
            goal = min(mx, max(mn, n + max(1, delta)))
    change = round(target - actual, 2)
    if (action == "expand" and (change <= 0 or goal <= n)) or (
            action == "shorten" and (change >= 0 or goal >= n)):
        action = "review_timing"
    return {
        "id": row["id"], "action": action, "actual_sec": round(actual, 2),
        "target_sec": round(target, 2), "delta_sec": round(target - actual, 2),
        "source_pause_sec": round(row["end"] - row["start"] - slot, 2),
        "syl_now": n, "delta_syllables": goal - n,
        "min_syllables": mn, "target_syllables": goal, "max_syllables": mx,
        "en": row["en"], "vi": vi,
    }


def export_duration_retranslate(work: Path, items: list[dict]) -> Path:
    """Xuất các câu cần sửa dựa trên thời lượng thật và mô phỏng theo cụm."""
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
    out.write_text(_DELTA_GUIDE + header + _jsonl(items) + "\n", encoding="utf-8")
    return out


def _qc_revision(work: Path) -> str:
    # Ràng buộc cả ngữ cảnh, IPA và kết quả đo, kể cả khi ID vẫn giống nhau.
    return sync.digest([work.name, *[sync.digest(read_json(work / name)) if (work / name).is_file() else None
                       for name in ("sentences.json", "translated.json", "shortened.json", "phonemes.json",
                                    "tts/index.json", "timeline.json", "qc_report.json", "vad.json")]])


def _qc_reasons(seg: dict) -> list[tuple[str, str]]:
    codes = seg.get("issue_codes") or []
    legacy = {"tốc độ": "speed", "lệch kết thúc": "end", "im lặng dư thừa": "silence",
              "cer": "cer", "ngập ngừng": "hesitation", "lệch bắt đầu": "start",
              "mượn quá": "borrow", "chồng lấn": "overlap"}
    result = []
    for i, issue in enumerate(seg.get("issues") or []):
        code = codes[i] if i < len(codes) else next(
            (v for k, v in legacy.items() if issue.lower().startswith(k)), "other")
        result.append((code, issue))
    return result


def export_qc_fix_prompt(work: Path, root: Path, align_cfg: dict | None = None, *,
                         content_ids=(), natural_ids=(), pronunciation_ids=()) -> dict:
    """Xuất prompt gọn cho ChatGPT/Claude để viết lại CHỈ những câu bị QC gắn cờ (quá ngắn/dài/vấp TTS)."""
    from dub.align import measured_rate, needs_source_review, windows
    from dub.timeline import plan_speed_fixes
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
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    ordered = sorted(rows, key=lambda r: r["start"])
    bounds = windows(ordered, total_dur, float(ac.get("min_gap", 0.18)), cfg_align=ac)
    win_by = {s["id"]: win for s, (_, win) in zip(ordered, bounds)}

    ordered_ids = [r["id"] for r in ordered]
    vi_by_id = {r["id"]: effective_text(r, shortened) for r in ordered}
    plan = plan_speed_fixes(ordered, [tl_by[i] for i in ordered_ids if i in tl_by], tts_idx, total_dur, ac, rate)

    items: list[dict] = []
    source_review_ids = []
    if not qc or not qc.get("segments"):
        raise ValueError("Cần tạo giọng, căn giờ và chạy QC trên WAV trước khi biên tập lượt ③.")
    extra = {"content": set(content_ids), "natural": set(natural_ids), "pronunciation": set(pronunciation_ids)}
    requested = set().union(*extra.values())
    segments = {seg["id"]: seg for seg in qc["segments"]}
    if requested - (set(by_id) & set(segments) - dirty):
        raise ValueError("ID yêu cầu chưa có QC hiện hành. Hãy kiểm tra lại danh sách câu.")
    for sid in ordered_ids:
        seg = segments.get(sid)
        if not seg or sid in dirty or not (seg.get("manual_review") or sid in requested):
            continue
        row = by_id[sid]
        entry = tts_idx.get(str(sid)) or {}
        aligned = tl_by.get(sid) or {}
        actual = float(entry.get("duration") or seg.get("actual_sec") or 0)
        if not actual and "issue_codes" not in seg:
            # Dự án trước GĐ 6 chỉ lưu tỷ lệ của WAV thô so với khung gốc.
            actual = float(seg.get("ratio") or 0) * (row["end"] - row["start"])
        reasons = _qc_reasons(seg)
        if sid in plan and plan[sid] is None:
            reasons = [(k, v) for k, v in reasons if k != "speed"]
        codes = {k for k, _ in reasons}
        needs_audio = codes & {"overlap", "borrow", "start"}
        actions = []
        if "speed" in codes or "end" in codes:
            if needs_source_review(speech_slot(row), entry) or seg.get("speed", 1) < 1:
                needs_audio = True
            elif "speed" in codes or actual > speech_slot(row):
                actions.append("shorten")
            else:
                needs_audio = True
        elif "silence" in codes:
            # Không kéo dài lời để bù nhịp nghỉ hoặc độ trễ do câu kế tiếp.
            if actual >= speech_slot(row) or (aligned and aligned.get("duration", 0) >= speech_slot(row)):
                needs_audio = True
            else:
                actions.append("expand")
        if codes & {"cer", "hesitation"} or sid in extra["pronunciation"]:
            actions.append("rewrite_pronounce")
        if sid in extra["pronunciation"]:
            reasons.append(("pronunciation", "Người nghe xác nhận phát âm sai"))
        if sid in extra["content"]:
            actions.append("correct_content")
            reasons.append(("content", "Người nghe xác nhận sai lệch nội dung"))
            reasons.extend(("content", i["reason"]) for i in fidelity.check(row["en"], vi_by_id[sid]))
        if sid in extra["natural"]:
            actions.append("naturalize")
            reasons.append(("natural", "Người nghe xác nhận lời thoại thiếu tự nhiên"))
        if not actions and not seg.get("issues") and "issue_codes" not in seg:
            actions.append("adjust")
        if needs_audio:
            source_review_ids.append(sid)
        if not actions:
            continue
        if not actual and "issue_codes" in seg:
            raise ValueError(f"Thiếu số đo WAV câu {sid}. Hãy chạy lại TTS và căn giờ.")
        item = duration_advice(row, vi_by_id[sid], actions[0], {**entry, "duration": actual},
                               win_by[sid], rate, ac, requested_sec=plan.get(sid))
        if item["action"] == "review_timing":
            if sid not in source_review_ids:
                source_review_ids.append(sid)
            actions.pop(0)
            if not actions:
                continue
            item["action"] = actions[0]
        item.update(actions=actions, issues=[v for _, v in reasons], issue_codes=[k for k, _ in reasons],
                    aligned_sec=aligned.get("duration", seg.get("aligned_sec")),
                    speed=aligned.get("speed", seg.get("speed")), delivery=row.get("delivery"))
        if "silence" in codes and "excess_silence_ms" in seg:
            item["excess_silence_sec"] = seg["excess_silence_ms"] / 1000
        if "rewrite_pronounce" in actions and entry.get("heard"):
            item["tts_heard"] = entry["heard"]
        items.append(_attach_neighbors(item, ordered_ids, vi_by_id, sid))

    if dirty and not items and not source_review_ids:
        raise ValueError("Đã xử lý các cảnh báo cũ. Hãy chạy lại TTS để kiểm tra các câu đã sửa.")
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    out_path = manual_dir / "qc_fix_prompt.txt"
    reply_path = manual_dir / "qc_fix_reply.txt"
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")

    ids = [it["id"] for it in items]
    revision = _qc_revision(work)
    request_id = sync.digest([revision, items])
    strict = (work / "sentences.json").is_file() or any("issue_codes" in seg for seg in segments.values())
    write_json(manual_dir / "qc_request.json", {"request_id": request_id, "revision": revision,
               "ids": ids, "strict": strict})
    if not items:
        (manual_dir / "retranslate_duration.txt").unlink(missing_ok=True)
        out_path.write_text("", encoding="utf-8")
        return {"count": 0, "flagged_ids": [], "source_review_ids": source_review_ids,
                "prompt_path": out_path, "reply_path": reply_path, "prompt_text": ""}

    title = meta.get("title") or work.name
    header = (
        f"Lượt ③ · Bạn là biên tập viên lồng tiếng Việt cho video \"{title}\".\n"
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
        "Xử lý đồng thời mọi yêu cầu trong actions. correct_content đối chiếu en và sửa sai lệch, "
        "naturalize biên tập văn nói, giữ ý, sắc thái, tên và số liệu. Chỉ đổi độ dài cho expand/shorten. "
        "actual_sec là WAV gốc, aligned_sec là sau căn giờ, target_sec là mục tiêu nói. "
        "prev_vi và next_vi chỉ để tham khảo. Chỉ sửa IPA từ thật sự phát âm sai trong các câu này.\n"
        "Trả về một khối code JSON, chép nguyên request_id, chỉ ghi ID có trong danh sách. "
        "Giữ nguyên vi nếu chỉ cần đổi IPA. Không viết giải thích.\n"
        f'{{"request_id":"{request_id}","phonemes":{{}},"sentences":[{{"id":{ids[0]},"vi":"..."}}]}}\n'
    )
    header += DELIVERY_GUIDE + _DELTA_GUIDE + "CÁC CÂU CẦN CHỈNH SỬA:\n"
    prompt_text = header + _jsonl(items) + "\n"
    out_path.write_text(prompt_text, encoding="utf-8")
    (manual_dir / "retranslate_duration.txt").write_text(prompt_text, encoding="utf-8")
    return {
        "count": len(items),
        "flagged_ids": ids, "request_id": request_id, "items": items,
        "source_review_ids": source_review_ids,
        "prompt_path": out_path,
        "reply_path": reply_path,
        "prompt_text": prompt_text,
    }


def apply_partial_reply(work: Path, root: Path, raw_text: str) -> dict:
    """Gộp bản sửa JSON từng phần (vd chỉ 15–30 câu trượt QC) vào translated.json + phonemes.json hiện có."""
    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    delivery = {}
    got, phonemes_map = parse_manual_full(raw_text, delivery)
    if not got and not phonemes_map:
        raise ValueError("Không đọc được câu dịch hay bảng IPA JSON hợp lệ nào từ nội dung đã dán.")

    rows = read_json(tr_path)
    sync.validate_translation(work, rows)
    valid_ids = {r["id"] for r in rows}
    request_path = work / "manual/qc_request.json"
    request = read_json(request_path) if request_path.is_file() else {}
    blocks = list(_json_blocks(raw_text))
    if not request and ((work / "sentences.json").exists() or any(
            isinstance(b, dict) and "request_id" in b for b in blocks)):
        raise ValueError("Hãy tạo prompt ③ trước khi gộp phản hồi.")
    if request:
        if request["revision"] != _qc_revision(work):
            raise ValueError("Bản dịch, lời gốc hoặc WAV đã thay đổi. Hãy tạo lại prompt ③.")
        if request.get("strict") and len(blocks) != 1:
            raise ValueError("Lượt ③ chỉ nhận một khối JSON.")
        for block in blocks:
            code = block.get("request_id") if isinstance(block, dict) else None
            if (request.get("strict") or code is not None) and code != request["request_id"]:
                raise ValueError("Thiếu hoặc sai request_id. Hãy dùng đúng phản hồi của lượt ③.")
        if not request["ids"] or (set(got) & valid_ids) - set(request["ids"]):
            raise ValueError("Phản hồi chứa ID ngoài danh sách cần sửa QC.")
        if request.get("strict"):
            _validate_manual_block(blocks[0])
            meta = _scan_raw_reply_meta(raw_text)
            if meta["duplicate_ids"] or meta["empty_ids"] or meta["all_seen_ids"] - set(request["ids"]):
                raise ValueError("ID trùng, trống hoặc ngoài yêu cầu sửa QC.")
            scope = " ".join(got.get(r["id"], r["vi"]) for r in rows if r["id"] in request["ids"])
            if any(term.casefold() not in scope.casefold() for term in phonemes_map):
                raise ValueError("Chỉ sửa IPA cho từ trong các câu được yêu cầu.")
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

    return {
        "ok": True,
        "updated": len(updated_ids),
        "updated_ids": updated_ids,
        "matched": len(matched_ids),
        "ignored_ids": ignored_ids,
        "phonemes_added": len(phonemes_map),
    }


# ---------------------------------------------------------------- dịch thủ công (1 file prompt -> 1 file reply)

MANUAL_FORMAT_PHONEMES = """Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm). Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy. Object gồm 3 khóa:
- "source_id": chép đúng mã "{source_id}" để đối chiếu phiên bản lời gốc.
- "phonemes": từ điển IPA chuẩn espeak/VieNeu (hệ thống ưu tiên: (1) từ điển phát âm xác minh có sẵn -> (2) bộ G2P gốc của VieNeu -> (3) khóa "phonemes" này CHỈ cho từ viết tắt mới, tên ghép hoặc tên sản phẩm/công cụ hiếm dễ bị Việt hóa sai như `RabbitMQ`, `Vite`, `Supabase`, `xAI`, `PyTorch`, `GraphQL`, `kubectl`).
  - Quy tắc IPA: KHÔNG bọc `/.../`, KHÔNG dùng dấu chấm tách âm tiết, KHÔNG dùng `ɝ` (dùng `ɜː`), đặt trọng âm `ˈ` ngay TRƯỚC nguyên âm (`pˈaɪθən`, `vˈiːt`), và **tách khoảng trắng từng chữ cái** với từ viết tắt đọc rời (`"AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː"`, `"RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː"`).
  - KHÔNG liệt kê các từ tiếng Anh phổ thông VieNeu đã tự đọc chuẩn (`code`, `file`, `server`, `Docker`, `video`, `terminal`, `runtime`, `API`, `CLI`, `buffer`, `database`, `framework`...). Không có từ hiếm thì để `{}`.
- "sentences": mảng các câu đã dịch đủ mọi "id"; mỗi phần tử gồm "id", "syl" (số âm tiết bạn ước đếm) và "vi" (giữ nguyên chữ tiếng Anh chuẩn đẹp để hiện phụ đề).

Ví dụ định dạng:
{
  "source_id": "{source_id}",
  "phonemes": {
    "RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː",
    "AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː",
    "Vite": "vˈiːt"
  },
  "sentences": [
    {"id": 1, "syl": 12, "vi": "...", "delivery": "explain"},
    {"id": 2, "syl": 9, "vi": "..."}
  ]
}"""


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


def parse_manual_full(raw: str, delivery: dict | None = None) -> tuple[dict[int, str], dict[str, str]]:
    """Đọc lời dịch và IPA từ JSON, JSONL hoặc các khối dán nối. Bản sau cùng được ưu tiên."""
    merged: dict[int, str] = {}
    phonemes: dict[str, str] = {}
    for obj in _json_blocks(raw):
        phonemes.update(_extract_phonemes(obj))
        merged.update(items_to_map(obj, delivery))
    return merged, phonemes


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


def parse_manual_replies(raw: str) -> dict[int, str]:
    """Tách tất cả khối JSON hợp lệ từ file reply.txt thành {id: vi}."""
    return parse_manual_full(raw)[0]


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


def validate_translation(rows: list[dict], phonemes: dict[str, str] | None = None,
                         root: Path | None = None, style: str | dict | None = None, raw_text: str | None = None,
                         syllables: dict[int, int] | None = None) -> dict:
    """Kiểm tra tự động bằng Python mọi ràng buộc định lượng & nhất quán cho bản dịch trước khi đưa vào TTS.

    LLM chịu trách nhiệm ngôn ngữ; Python kiểm tra: trùng/lạ ID, đuôi -s/-es tiếng Anh,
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

    # 1. Chỉ kiểm tra đuôi số nhiều sau lượng từ tiếng Việt.
    term_issues: list[dict] = []
    for r in rows:
        seen = set()
        for m in _VI_QUANTIFIER_PLURAL_RE.finditer(r.get("vi") or ""):
            word = m.group(1)
            if word.lower() not in seen:
                seen.add(word.lower())
                term_issues.append({
                    "id": r["id"], "term": word.rstrip("s"), "found": word,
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
        summary.append(f"{len(term_issues)} cảnh báo đuôi số nhiều tiếng Anh (vd ID {term_issues[0]['id']}: {term_issues[0]['reason']})")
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


def sync_manual(work: Path, root: Path, align_cfg: dict | None = None,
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
    export_manual_prompt(work, root, align_cfg, only_ids=missing, style=style)
    if stop_on_missing:
        raise ValueError(f"Đã giữ {len(kept)} câu. Cần dịch {len(missing)} câu thay đổi trong "
                         f"{work / 'manual/missing.txt'}. Thay nội dung reply.txt bằng JSON mới rồi nhập lại.")
    return missing


def _timing_plan(work: Path, sentences: list[dict], ac: dict, *, save: bool) -> dict:
    """Chốt khung hình, thời gian nói và cụm trước khi hỏi dịch. Xem trước không ghi file."""
    from dub.timeline import borrow_limit, find_anchors, run_anchors

    meta = read_json(work / "meta.json") if (work / "meta.json").is_file() else {}
    ordered = sorted(with_pauses(work, sentences), key=lambda s: s["start"])
    if save:
        anchors = run_anchors(work, ordered, ac)
    else:
        path = work / "anchors.json"
        anchors = read_json(path) if path.is_file() else {}
    scenes = anchors.get("scene_times") or []
    fixed = find_anchors(ordered, scenes, ac)
    ranges = _syllable_ranges(ordered, total=meta.get("duration"), align_cfg=ac)
    targets = _syllable_targets(ordered, ranges, align_cfg=ac)
    block = 0
    items = []
    for s in ordered:
        sid = s["id"]
        if sid in fixed or not ac.get("dynamic_timeline"):
            block += 1
        mn, mx = ranges[sid]
        items.append({
            "id": sid, "sec": round(speech_slot(s), 3), "target_syllables": targets[sid],
            "min_syllables": mn, "max_syllables": mx, "en": s["text"],
            "start": s["start"], "end": s["end"], "frame_sec": round(s["end"] - s["start"], 3),
            "block": block, "anchor": sid in fixed,
            "borrow_limit_sec": borrow_limit(ac) if ac.get("dynamic_timeline") and sid not in fixed else 0,
            "breaks": [[round(a - s["start"], 3), round(b - s["start"], 3)]
                       for a, b in s.get("source_breaks", [])],
            "tail_ms": s.get("source_tail_ms", 0),
        })
    plan = {"source": sync.digest(sentences), "scene_times": scenes,
            "rate": ac.get("syllables_per_second") or 4.7, "sentences": items}
    if save:
        write_json(work / "timing_plan.json", plan)
    return plan


def export_manual_prompt(work: Path, root: Path, align_cfg: dict | None = None,
                         only_ids: list[int] | None = None,
                         style: str | dict | None = None) -> tuple[Path, Path]:
    """Xuất 1 file prompt.txt chứa toàn bộ yêu cầu + câu cần dịch (hoặc missing.txt nếu chỉ xuất câu thiếu)."""
    sentences = read_json(work / "sentences.json")
    sync.validate_rows(sentences, source=True)
    if only_ids is None:
        if sync_manual(work, root, align_cfg, style, stop_on_missing=False):
            return work / "manual/missing.txt", work / "manual/reply.txt"
        _remember_source(work, sentences, [])
    plan = _timing_plan(work, sentences, align_cfg or {}, save=True)
    prompt = build_manual_prompt(work, root, sentences, align_cfg, only_ids, style, plan=plan)
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    reply_path = manual_dir / "reply.txt"
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")
    out_path = manual_dir / ("missing.txt" if only_ids is not None else "prompt.txt")
    out_path.write_text(prompt, encoding="utf-8")
    return out_path, reply_path


def build_manual_prompt(work: Path, root: Path, sentences: list[dict], align_cfg: dict | None,
                        only_ids: list[int] | None, style: str | dict | None, *, plan: dict | None = None) -> str:
    """Tạo nội dung để xem trước hoặc xuất file, không thay đổi dữ liệu dự án."""
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    from dub.source_review import current_review

    ac = align_cfg or {}
    plan = plan or _timing_plan(work, sentences, ac, save=False)
    review = current_review(work, sentences)
    profile = style_profile_text(style)
    if review.get("context"):
        profile += "\n- Ngữ cảnh từ lượt ① (ưu tiên lựa chọn riêng của người dùng) " + json.dumps(
            review["context"], ensure_ascii=False)
    want = set(only_ids) if only_ids is not None else None
    known = {}
    if want is not None and (work / "translated.json").is_file():
        known, _ = sync.match_translations(sentences, read_json(work / "translated.json"))
    items = plan["sentences"]
    rows = []
    for i, s in enumerate(items):
        if want is not None and s["id"] not in want:
            continue
        row = {k: s[k] for k in ("id", "sec", "target_syllables", "min_syllables", "max_syllables", "en")}
        if ac.get("dynamic_timeline"):
            row.update(block=s["block"], anchor=s["anchor"])
        if s["breaks"] or s["tail_ms"]:
            row.update(frame_sec=s["frame_sec"], breaks=s["breaks"], tail_ms=s["tail_ms"])
        if want is not None:
            for pos, key in ((i-1, "prev"), (i+1, "next")):
                if 0 <= pos < len(items):
                    neighbor = known.get(items[pos]["id"])
                    if neighbor:
                        row[key + "_vi"] = neighbor["vi"]
                    else:
                        row[key + "_en"] = items[pos]["en"]
        rows.append(row)
    fmt_block = MANUAL_FORMAT_PHONEMES.replace("{source_id}", plan["source"])
    verified = verified_ipa_terms_in_sentences(root, rows)
    if verified:
        fmt_block += (
            "\n\nTừ điển phát âm xác minh của hệ thống đã có sẵn cho các từ sau trong video này "
            '(KHÔNG cần ghi lại vào "phonemes"): ' + ", ".join(verified[:25]) + "."
        )

    return render(
        load_prompt("manual_translate", root / "prompts"),
        title=meta.get("title") or "(không rõ)",
        channel=meta.get("channel") or "(không rõ)",
        style_profile=profile,
        output_format=fmt_block + "\n" + DELIVERY_GUIDE,
        sentences=_jsonl(rows),
    )


def _merge_reply(work: Path, source_id: str, current: list, got: dict, delivery: dict,
                 phonemes: dict) -> tuple[dict, dict]:
    """Giữ sửa tay khi dán nối, so sánh riêng từng trường với lần nhập thành công."""
    path = work / "manual/imported.json"
    last = read_json(path) if path.is_file() else {}
    if last.get("source") != source_id:
        last = {}
    original = {"source": source_id, "vi": {str(i): v for i, v in got.items()},
                "delivery": {str(i): delivery.get(str(i)) for i in got}}

    def merge(field, name, local, incoming):
        previous = last.get(field, {})
        if name not in previous and (not last or local is None):
            return incoming
        if incoming == previous.get(name):
            return local
        if local not in (previous.get(name), incoming):
            raise ValueError(f"Xung đột {field} {name}. Đang dùng «{local}», phản hồi «{incoming}». "
                             "Chọn lại giá trị trong JSON hoặc sửa trực tiếp trước khi nhập.")
        return incoming

    for row in current:
        sid = row["id"]
        key = str(sid)
        got[sid] = merge("vi", key, row["vi"], got[sid])
        tone = row.get("delivery")
        if key in delivery:
            tone = merge("delivery", key, tone, delivery[key])
        elif key in last.get("delivery", {}):
            original["delivery"][key] = last["delivery"][key]
        delivery[key] = tone
    ipa_path = work / "phonemes.json"
    ipa = read_json(ipa_path) if ipa_path.exists() else {}
    for term, value in phonemes.items():
        merged = merge("phonemes", term, ipa.get(term), value)
        if merged:
            ipa[term] = merged
    original["phonemes"] = {**last.get("phonemes", {}), **phonemes}
    return ipa, original


def import_manual_reply(work: Path, root: Path, reply_path: Path | None = None, align_cfg: dict | None = None,
                        style: str | dict | None = None, *, raw_text: str | None = None) -> dict:
    """Đọc reply.txt từ ChatGPT, kiểm tra ràng buộc bằng Python (thiếu/trùng ID, số liệu, văn phong, IPA, độ dài),
    rồi ghi translated.json + phonemes.json + out/vi_nhap.srt."""
    from dub.align import classify
    from dub.textnorm import count_syllables_bilingual, normalize_bilingual
    from dub.tts import expand_phoneme_keys, voice_ipa

    sentences = read_json(work / "sentences.json")
    meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
    rpath = Path(reply_path) if reply_path else (work / "manual" / "reply.txt")
    if raw_text is None and not rpath.exists():
        raise FileNotFoundError(f"Không tìm thấy file câu trả lời: {rpath}. Hãy dán JSON từ ChatGPT vào đó trước.")
    raw = raw_text if raw_text is not None else rpath.read_text(encoding="utf-8-sig")
    source_id = sync.digest(sentences)
    for block in _json_blocks(raw):
        if isinstance(block, dict) and ("request_id" in block or block.get("source_id", source_id) != source_id):
            raise ValueError("Sai lượt hoặc sai phiên bản lời gốc. Hãy dùng phản hồi của prompt ② hiện tại.")
        if isinstance(block, dict) and "source_id" in block:
            _validate_manual_block(block)
    check = _scan_raw_reply_meta(raw)
    bad = check["all_seen_ids"] - {s["id"] for s in sentences}
    if bad or check["duplicate_ids"] or check["empty_ids"]:
        raise ValueError(f"ID sai, trùng hoặc câu trống: {sorted(bad | set(check['duplicate_ids'] + check['empty_ids']))}.")
    manifest = work / "manual/source.json"
    state = read_json(manifest) if manifest.exists() else {}
    if state and (state["source"] != sync.digest(sentences) or state.get("stale_reply") == sync.digest(raw)):
        raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt và dán phản hồi mới.")
    delivery = {}
    got, phonemes_map = parse_manual_full(raw, delivery)
    dst = work / "translated.json"
    old = read_json(dst) if dst.exists() else []
    kept = {}
    if old and not sync.matches_source(sentences, old):
        kept, pending = sync.match_translations(sentences, old)
        if not pending or pending != state.get("pending") or set(got) - set(pending):
            raise ValueError("Câu gốc đã thay đổi. Hãy tạo lại prompt và chỉ dán các ID yêu cầu.")
        got.update({sid: r["vi"] for sid, r in kept.items()})
    if not got:
        raise ValueError(f"Không đọc được câu dịch JSON nào trong {rpath}. Hãy chắc chắn đã dán kết quả từ ChatGPT.")

    missing = [s["id"] for s in sentences if s["id"] not in got]
    if missing:
        miss_path, _ = export_manual_prompt(work, root, align_cfg=align_cfg,
                                            only_ids=missing, style=style)
        return {"ok": False, "missing": missing, "missing_file": miss_path,
                "found": len(sentences) - len(missing), "total": len(sentences)}

    current = old if sync.matches_source(sentences, old) else []
    phonemes_map, imported = _merge_reply(work, source_id, current, got, delivery, phonemes_map)
    rows = _translated_rows(sentences, kept, got, delivery)
    for prior, row in zip(current, rows):
        if prior["vi"] == row["vi"]:
            row["vi_draft"] = prior.get("vi_draft", prior["vi"])
    save_rows(work, rows)
    phonemes_path = work / "phonemes.json"
    if phonemes_map:
        save_phonemes(work, root, phonemes_map)
    if raw_text is not None:
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_text(raw, encoding="utf-8")
    if kept:
        imported["delivery"].update({str(k): r["delivery"] for k, r in kept.items() if r.get("delivery")})
    write_json(work / "manual/imported.json", imported)
    if state.get("pending"):
        write_json(manifest, {"source": sync.digest(sentences)})
        if kept and reply_path in (None, work / "manual/reply.txt"):
            # Lưu phản hồi từng phần và dựng lại bản đầy đủ để người dùng đối chiếu.
            (work / "manual/partial_reply.txt").write_text(raw, encoding="utf-8")
            write_json(work / "manual/reply.txt", {"phonemes": phonemes_map,
                       "sentences": [{k: r[k] for k in ("id", "vi", "delivery") if k in r} for r in rows]})
        export_manual_prompt(work, root, align_cfg, style=style)
    (work / "manual/missing.txt").unlink(missing_ok=True)

    # So sánh thời lượng dự đoán với khung từng câu và các mốc chuyển cảnh đã biết.
    from dub.timing import predict_seconds
    from dub.timeline import dynamic_place, find_anchors, plan_speed_fixes

    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    ipa = voice_ipa(expand_phoneme_keys(load_ipa_phonemes(root, work)))
    normalized = {r["id"]: normalize_bilingual(r["vi"]) for r in rows}
    syl_map = {sid: count_syllables_bilingual(text, ipa) for sid, text in normalized.items()}
    est_durs = {sid: predict_seconds(text, syl_map[sid], ac) for sid, text in normalized.items()}
    ordered = sorted(with_pauses(work, sentences), key=lambda s: s["start"])
    budgets = _syllable_budgets(ordered, total=total_dur, align_cfg=ac)
    timing = _timing_plan(work, sentences, ac, save=True)
    plan = {}
    if ac.get("dynamic_timeline"):
        scenes = timing["scene_times"]
        placed = dynamic_place(ordered, est_durs, total_dur, ac, find_anchors(ordered, scenes, ac))
        estimated = {str(i): {"duration": d, "syllables": syl_map[i]} for i, d in est_durs.items()}
        plan = plan_speed_fixes(ordered, placed, estimated, total_dur, ac, rate)
    over = []
    for d in classify(ordered, est_durs, total_dur, ac):
        sid = d["id"]
        if sid in plan:
            if plan[sid] is None:
                continue
            maximum = syl_map[sid] + round((plan[sid] - est_durs[sid]) * rate)
        elif d["action"] == "shorten":
            maximum = max(1, budgets[sid] - round(est_durs[sid] * rate - syl_map[sid]))
        else:
            continue
        over.append({"id": sid, "syllables": syl_map[sid], "max_syllables": maximum, "vi": got[sid]})
    length_fix = _export_length_fix(work, ordered, got, syl_map, total_dur, ac, est_durs, plan)
    validation = validate_translation(
        rows, phonemes=phonemes_map, root=root, style=style, raw_text=raw, syllables=syl_map,
    )
    return {
        "ok": True, "total": len(rows), "over_budget": over, "translated_path": dst,
        "phonemes_count": len(phonemes_map), "phonemes_path": phonemes_path if phonemes_map else None,
        "length_fix": length_fix,
        "validation": validation,
    }


def _export_length_fix(work: Path, sentences: list[dict], got: dict[int, str], syllables: dict[int, int],
                       total: float, align_cfg: dict, estimates: dict[int, float],
                       plan: dict[int, float | None]) -> dict:
    """Dự báo để tham khảo trước TTS, giữ đường dẫn cũ cho dự án đã có."""
    ranges = _syllable_ranges(sentences, total=total, align_cfg=align_cfg)
    targets = _syllable_targets(sentences, ranges, align_cfg=align_cfg)
    # Prompt nhắm sàn 0,85 nhưng chỉ cảnh báo câu ngắn RÕ RỆT (sàn 0,80, vẫn giữ giới hạn chống độn chữ):
    # đo trên 4 video, mức này bắt 39/51 câu lỗi im lặng thật và báo nhầm 37 câu (sàn 0,85: báo nhầm 77).
    check_ratio = float(align_cfg.get("length_check_ratio", 0.80))
    floors = _syllable_ranges(sentences, total=total, align_cfg={**align_cfg, "min_syllable_ratio": check_ratio})
    ordered_ids = [s["id"] for s in sorted(sentences, key=lambda x: x["start"])]
    items: list[dict] = []
    rate = float(align_cfg.get("syllables_per_second") or 4.7)
    for s in sentences:
        sid = s["id"]
        mn, mx = ranges[sid]
        n = syllables[sid]
        correction = round(estimates[sid] * rate) - n
        if sid in plan and plan[sid] is None:
            continue
        if sid not in plan and floors[sid][0] <= n + correction <= mx:
            continue
        expand = sid not in plan and n + correction < floors[sid][0]
        mn, mx = max(1, mn - correction), max(1, mx - correction)
        goal = max(mn, min(mx, targets[sid] - correction))
        if sid in plan:
            goal = mx = n + round((plan[sid] - estimates[sid]) * rate)
            mn = min(mn, mx)
        item = {"id": sid, "action": "expand" if expand else "shorten", "sec": round(speech_slot(s), 2),
                "estimated_sec": round(estimates[sid], 2), "delta_sec": round((goal - n) / rate, 2),
                "syl_now": n, "delta_syllables": goal - n,
                "target_syllables": goal, "min_syllables": mn, "max_syllables": mx,
                "en": s["text"], "vi": got[sid]}
        items.append(_attach_neighbors(item, ordered_ids, got, sid))
    path = work / "manual" / "fix_length.txt"
    if not items:
        path.unlink(missing_ok=True)
        return {"short": [], "long": [], "path": None}
    header = (
        "Dự báo của Python trước khi đọc, dựa trên reply.txt. Chưa có WAV để kết luận.\n"
        "CÁC CÂU CẦN SỬA ĐỘ DÀI CHỈ ĐƯỢC XÁC ĐỊNH SAU QC.\n"
        "Các hướng tăng hoặc giảm dưới đây chỉ là ước lượng. Không cần gửi lại LLM.\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + _jsonl(items) + "\n", encoding="utf-8")
    return {"short": [it["id"] for it in items if it["action"] == "expand"],
            "long": [it["id"] for it in items if it["action"] == "shorten"], "path": path}
