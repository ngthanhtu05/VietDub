"""Khâu 5 — xuất prompt, nhập và kiểm tra bản dịch thủ công.

`sentences.json` và `translated.json` dùng chung khóa `id`; không bao giờ gộp hay tách câu.
"""

from __future__ import annotations

import csv
import json
import math
import re
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from dub import edit_history, fidelity, sync, translation_parts, translation_transaction
from dub.prosody import DELIVERY_BIAS
from dub.textnorm import validate_ipa_table
from dub.utils import log, read_json, read_optional_json, require_json_type, write_json
from dub.vad import speech_slot, with_pauses

ROOT = Path(__file__).resolve().parent.parent
IPA_FILE = Path("dub/assets/phonemes_en.csv")


# ---------------------------------------------------------------- dữ liệu dùng chung

def _ipa_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        lines = (ln for ln in f if ln.strip() and not ln.lstrip().startswith("#"))
        for raw in csv.DictReader(lines):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            yield row.get("term") or row.get("en") or "", row.get("ipa") or ""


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
    for term, _ in _ipa_rows(csv_path):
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
    from dub.textnorm import (
        ipa_skeleton,
        is_native_english_ipa,
        looks_like_oxford_ipa,
        normalize_bilingual,
        sanitize_ipa,
    )

    if not work_ipa:
        return {}, []
    base_low = {k.lower(): sanitize_ipa(v) for k, v in (base_ipa or {}).items()}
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
                log.debug("Không đối chiếu được với sea-g2p, giữ phiên âm đã nhập.")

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
        for term, value in _ipa_rows(csv_path):
            ipa = sanitize_ipa(value)
            if term and ipa:
                by_low[term.lower()] = (term, ipa)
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
                        work_raw, skipped = filter_redundant_phonemes(work_raw, dict(by_low.values()))
                        if skipped:
                            log.debug(
                                "Bỏ qua %d mục IPA Oxford thừa từ phonemes.json (giữ espeak chuẩn của sea-g2p/phonemes_en.csv): %s",
                                len(skipped), ", ".join(skipped[:12]) + ("..." if len(skipped) > 12 else ""),
                            )
                    for t, ipa in work_raw.items():
                        by_low[t.lower()] = (t, ipa)
            except Exception as exc:  # noqa: BLE001
                log.warning("Không đọc được %s (%s); bỏ qua.", wpath, exc)
    return dict(by_low.values())


def save_phonemes(work: Path, root: Path, data: dict, tts_cfg: dict | None = None, *,
                  history: bool = True) -> list[int]:
    """Giữ từ điển gốc để đối chiếu các khóa cache kiểu cũ ở lần sửa IPA đầu."""
    from dub.tts import affected_ipa_ids

    path = work / "phonemes.json"
    if path.exists() and read_json(path) == data:
        return []
    affected = affected_ipa_ids(work, root, tts_cfg or {}, data)
    with edit_history.writing(work, "Trước khi sửa IPA") if history else nullcontext():
        snapshot = work / "tts" / "legacy_ipa.json"
        index = work / "tts" / "index.json"
        if index.exists() and not snapshot.exists() and any("qc_key" not in e for e in read_json(index).values()):
            write_json(snapshot, load_ipa_phonemes(root, work))
        write_json(path, data)
        sync.mark_edited(work, affected, checked_ipa=True)
    return affected


def load_prompt(name: str, prompts_dir: Path | None = None) -> str:
    return ((prompts_dir or ROOT / "prompts") / f"{name}.txt").read_text(encoding="utf-8")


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
    if not isinstance(style, dict):
        preset = style.strip() if isinstance(style, str) else "auto"
        if preset not in STYLE_PRESETS:
            preset = "auto"
        return {**STYLE_PRESETS[preset], "preset": preset}
    preset = str(style.get("preset") or style.get("video_type") or "auto").strip()
    base = dict(STYLE_PRESETS.get(preset, STYLE_PRESETS["auto"]))
    base["preset"] = preset if preset in STYLE_PRESETS else "custom"
    for key in ("video_type", "speaker_style", "target_audience", "formality", "address"):
        val = style.get(key)
        if val is not None and str(val).strip():
            base[key] = str(val).strip()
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
    """Kiểm tra cấu trúc gốc của phản hồi có mã phiên bản."""
    # Không để bộ đọc JSON cũ lấy câu từ khóa khác rồi bỏ qua kiểm tra ID.
    sentences = block.get("sentences")
    if "sentences" not in block and block.keys() <= {"request_id", "source_id", "phonemes", "ipa"}:
        sentences = []  # Phản hồi chỉ bổ sung IPA.
    require_json_type(sentences, list, "Cần danh sách câu trong sentences.")
    for row in sentences:
        if (not isinstance(row, dict) or type(row.get("id")) is not int
                or not isinstance(row.get("vi"), str) or not row["vi"].strip()):
            raise ValueError("Mỗi câu phải có ID số nguyên và lời thoại vi dạng văn bản.")
    validate_ipa_table(block.get("phonemes", block.get("ipa", {})))


@dataclass
class _Reply:
    blocks: list = field(default_factory=list)
    sentences: dict[int, str] = field(default_factory=dict)
    delivery: dict[str, str] = field(default_factory=dict)
    phonemes: dict[str, str] = field(default_factory=dict)
    ids: set[int] = field(default_factory=set)
    duplicates: set[int] = field(default_factory=set)
    conflicts: set[str] = field(default_factory=set)
    empty: set[int] = field(default_factory=set)

    def add(self, block) -> None:
        self.blocks.append(block)
        previous_ipa = {k.casefold(): v for k, v in self.phonemes.items()}
        for term, value in _extract_phonemes(block).items():
            if previous_ipa.get(term.casefold(), value) != value:
                self.conflicts.add(f"IPA {term}")
            previous_ipa[term.casefold()] = self.phonemes[term] = value
        data = block
        if isinstance(block, dict):
            data = block.get("sentences")
            if not isinstance(data, list):
                data = next((v for v in block.values() if isinstance(v, list)
                             and any(isinstance(i, dict) and "id" in i for i in v)), [block])
        seen = set()
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            raw_id = item.get("id")
            if type(raw_id) in (bool, float):
                raise ValueError("ID câu phải là số nguyên.")
            try:
                sid = int(raw_id)
            except (TypeError, ValueError, OverflowError):
                continue
            if sid in seen:
                self.duplicates.add(sid)
            seen.add(sid)
            text = item.get("vi") or item.get("text") or item.get("translation") or ""
            text = " ".join(str(text).split())
            if not text:
                self.empty.add(sid)
                continue
            if self.sentences.get(sid, text) != text:
                self.conflicts.add(f"lời câu {sid}")
            self.sentences[sid] = text
            if item.get("delivery") in DELIVERIES:
                if self.delivery.get(str(sid), item["delivery"]) != item["delivery"]:
                    self.conflicts.add(f"ngữ điệu câu {sid}")
                self.delivery[str(sid)] = item["delivery"]
        self.ids.update(seen)


def _parse_reply(raw: str) -> _Reply:
    """Tách JSON một lần. Cho phép cập nhật cùng ID khi dán nối khối mới."""
    result = _Reply()
    for block in _json_blocks(raw):
        result.add(block)
    return result


def _jsonl(rows: list[dict]) -> str:
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)


def _syllable_plan(sentences: list[dict], total: float | None = None,
                   align_cfg: dict | None = None) -> dict[int, tuple[int, int, int]]:
    """Tính một lần mức tối thiểu, mục tiêu và tối đa cho mỗi câu."""
    from dub.align import max_syllables, syllable_goal, windows

    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    speed = float(ac.get("shorten_target_speed", 1.05))
    min_gap = float(ac.get("min_gap", 0.18))
    ordered = sorted(sentences, key=lambda s: s["start"])
    duration = float(total) if total else max((s["end"] for s in ordered), default=0.0) + 1.0
    plan = {}
    for s, (_, window) in zip(ordered, windows(ordered, duration, min_gap, cfg_align=ac)):
        maximum = max_syllables(window, rate, speed)
        text = s.get("text") or s.get("en") or ""
        minimum, goal = syllable_goal(speech_slot(s), maximum, text, rate, ac)
        plan[s["id"]] = (minimum, goal, maximum)
    return plan


def write_srt_preview(work: Path, rows: list[dict]) -> None:
    from dub.subtitles import write_srt

    write_srt(work / "out" / "vi_nhap.srt", [(r["start"], r["end"], r["vi"]) for r in rows])


# ---------------------------------------------------------------- gợi ý sửa câu theo thời lượng

def _attach_neighbors(items: list[dict], ordered_ids: list[int], vi_by_id: dict[int, str]) -> None:
    """Ghép hai câu kề theo thời gian, giữ thứ tự và ID của các mục cần sửa."""
    by_id = {item["id"]: item for item in items}
    for i, sid in enumerate(ordered_ids):
        if sid not in by_id:
            continue
        for pos, key in ((i - 1, "prev_vi"), (i + 1, "next_vi")):
            if 0 <= pos < len(ordered_ids) and (text := vi_by_id.get(ordered_ids[pos], "").strip()):
                by_id[sid][key] = text


_DELTA_GUIDE = (
    "Dựa vào syl_now và delta_syllables để sửa. Dấu + là tăng, dấu - là giảm. "
    "delta_sec là số giây chênh với mục tiêu. Khoảng nghỉ gốc đã được trừ, không thêm chữ để lấp khoảng nghỉ. "
    "Nếu không thể đạt đích mà vẫn đúng ý, ưu tiên lời nói tự nhiên, không thêm thông tin.\n"
)


def duration_advice(row: dict, vi: str, action: str, entry: dict, window: float,
                    rate: float, cfg: dict, *, requested_sec: float | None = None) -> dict:
    """Dùng số âm tiết và thời lượng thực đã đọc để tính phần cần chỉnh."""
    from dub.align import max_syllables, syllable_goal
    from dub.textnorm import (
        count_syllables_bilingual,
        localize_numbers,
        normalize_bilingual,
    )

    slot = speech_slot(row)
    actual = float(entry.get("duration") or 0)
    n = int(entry.get("syllables") or count_syllables_bilingual(normalize_bilingual(localize_numbers(vi, row["en"]))))
    target = slot if requested_sec is None else requested_sec
    mx = max_syllables(window, rate, float(cfg.get("shorten_target_speed", 1.05)))
    mn, goal = syllable_goal(slot, mx, row["en"], rate, cfg)
    if action == "shorten" and actual > 0 and n > 1:
        if requested_sec is None:
            target = min(target, actual - min(actual / 2, 1 / rate))
        mx = max(1, min(n - 1, n - round((actual - target) * rate)))
        mn = min(mn, mx)
        goal = mx
    elif action == "expand" and 0 < actual < target and len(row["en"].split()) > 3:
        # Không ép kéo dài lời cảm thán hoặc lời chào ngắn.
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


def _qc_revision(work: Path) -> str:
    # Ràng buộc cả ngữ cảnh, IPA và kết quả đo, kể cả khi ID vẫn giống nhau.
    parts = [work.name]
    for name in ("sentences.json", "translated.json", "shortened.json", "phonemes.json",
                 "tts/index.json", "timeline.json", "qc_report.json", "vad.json"):
        path = work / name
        if not path.is_file():
            parts.append(None)
            continue
        data = read_json(path)
        if name == "qc_report.json":
            data.pop("voice_review", None)  # Rà giọng không đổi yêu cầu ③ đang chờ.
        parts.append(sync.digest(data))
    return sync.digest(parts)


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
                         content_ids=(), natural_ids=(), pronunciation_ids=(), preview_only=False) -> dict:
    """Xuất lượt ③ cho các câu cần sửa sau QC và các câu người biên tập chọn thêm."""
    from dub.align import measured_rate, needs_source_review, windows
    from dub.timeline import plan_speed_fixes
    from dub.tts import effective_text

    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    rows = with_pauses(work, read_json(tr_path))
    sync.validate_translation(work, rows)
    # Khi vừa căn xong, CLI chưa kịp ghi dấu vân tay align.
    status = sync.edit_state(work, mismatch=False)
    dirty = set(status["dirty_ids"])
    if status["stale"] and not dirty:
        raise ValueError("Báo cáo QC đã cũ. Hãy chạy lại TTS trước khi sửa QC.")
    by_id = {r["id"]: r for r in rows}
    meta = read_optional_json(work / "meta.json", {})
    shortened = read_optional_json(work / "shortened.json", {})
    tts_idx = read_optional_json(work / "tts" / "index.json", {})
    qc_path = work / "qc_report.json"
    qc = read_optional_json(qc_path, None)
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
        items.append(item)

    if dirty and not items and not source_review_ids:
        raise ValueError("Đã xử lý các cảnh báo cũ. Hãy chạy lại TTS để kiểm tra các câu đã sửa.")
    ids = [it["id"] for it in items]
    if preview_only:
        return {"ids": ids, "source_review_ids": source_review_ids}
    manual_dir = work / "manual"
    manual_dir.mkdir(parents=True, exist_ok=True)
    out_path = manual_dir / "qc_fix_prompt.txt"
    reply_path = manual_dir / "qc_fix_reply.txt"
    if not reply_path.exists():
        reply_path.write_text("", encoding="utf-8")

    _attach_neighbors(items, ordered_ids, vi_by_id)
    revision = _qc_revision(work)
    request_id = sync.digest([revision, items])
    strict = (work / "sentences.json").is_file() or any("issue_codes" in seg for seg in segments.values())
    write_json(manual_dir / "qc_request.json", {"request_id": request_id, "revision": revision,
               "ids": ids, "strict": strict, "source_review_ids": source_review_ids})
    if not items:
        out_path.write_text("", encoding="utf-8")
        return {"count": 0, "flagged_ids": [], "source_review_ids": source_review_ids,
                "prompt_path": out_path, "reply_path": reply_path, "prompt_text": ""}

    title = meta.get("title") or work.name
    flagged = sum(1 for sid in ids if segments[sid].get("manual_review"))
    selected = len(ids) - flagged
    groups = []
    if flagged:
        groups.append(f"{flagged} câu có cảnh báo QC")
    if selected:
        groups.append(f"{selected} câu do người biên tập chọn thêm")
    header = (
        f"Lượt ③ · Bạn là biên tập viên lồng tiếng Việt cho video \"{title}\".\n"
        f"Danh sách dưới đây gồm {' và '.join(groups)}. Tốc độ đọc khoảng {rate:.2f} âm tiết/giây.\n"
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
    return {
        "count": len(items),
        "flagged_ids": ids, "request_id": request_id, "items": items,
        "source_review_ids": source_review_ids,
        "prompt_path": out_path,
        "reply_path": reply_path,
        "prompt_text": prompt_text,
    }


def qc_groups(work: Path, root: Path, align_cfg: dict) -> dict:
    """Xem danh sách đang chờ, không tạo hay thay mã yêu cầu lượt ③."""
    request = read_optional_json(work / "manual/qc_request.json", {})
    if "source_review_ids" in request and request.get("revision") == _qc_revision(work):
        return request
    try:
        return export_qc_fix_prompt(work, root, align_cfg, preview_only=True)
    except (ValueError, OSError, KeyError):
        return {}  # Báo cáo cũ có thể thiếu số đo để lập đề xuất.


def apply_partial_reply(work: Path, root: Path, raw_text: str, *, tts_cfg: dict | None = None,
                        studio: bool = False) -> dict:
    """Gộp bản sửa JSON từng phần (vd chỉ 15–30 câu trượt QC) vào translated.json + phonemes.json hiện có."""
    tr_path = work / "translated.json"
    if not tr_path.exists():
        raise FileNotFoundError(f"Chưa thấy {tr_path}. Hãy dịch hoặc import-translate trước.")
    reply = _parse_reply(raw_text)
    got, phonemes_map, delivery = reply.sentences, reply.phonemes, reply.delivery
    if not got and not phonemes_map:
        raise ValueError("Không đọc được câu dịch hay bảng IPA JSON hợp lệ nào từ nội dung đã dán.")

    rows = read_json(tr_path)
    sync.validate_translation(work, rows)
    valid_ids = {r["id"] for r in rows}
    request_path = work / "manual/qc_request.json"
    request = read_json(request_path) if request_path.is_file() else {}
    blocks = reply.blocks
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
            if reply.duplicates or reply.empty or reply.ids - set(request["ids"]):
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
    audit = None
    with translation_transaction.writing(work) as key:
        existing_p = read_optional_json(work / "phonemes.json", {}) if phonemes_map else {}
        names = {name.strip().lower(): name for name in existing_p}
        merged = {**existing_p, **{names.get(k.lower(), k): v for k, v in phonemes_map.items()}}
        if phonemes_map:
            validate_ipa_table(merged)
        if updated_ids or merged != existing_p:
            edit_history.checkpoint(work, "Trước khi áp dụng lượt ③", key=key)
        if updated_ids:
            save_rows(work, rows, history=False)
        if merged != existing_p:
            save_phonemes(work, root, merged, tts_cfg, history=False)
        if studio:
            from dub.tts import audit_terms
            (work / "manual").mkdir(exist_ok=True)
            (work / "manual/qc_fix_reply.txt").write_text(raw_text, encoding="utf-8")
            audit = audit_terms(work, root, tts_cfg or {}, preview=False)

    return {
        "ok": True,
        "updated": len(updated_ids),
        "updated_ids": updated_ids,
        "matched": len(matched_ids),
        "ignored_ids": ignored_ids,
        "phonemes_added": len(phonemes_map),
        **({"terms_audit": audit} if studio else {}),
    }


# ---------------------------------------------------------------- dịch thủ công (1 file prompt -> 1 file reply)

MANUAL_FORMAT_PHONEMES = """Chỉ trả về MỘT object JSON hợp lệ (không giải thích thêm). Bắt buộc đặt toàn bộ kết quả JSON trong MỘT khối code Markdown (```json ... ```) và không viết thêm chữ ngoài khối code để hiển thị nút Copy. Object gồm 3 khóa:
- "source_id": chép đúng mã "{source_id}" để đối chiếu phiên bản lời gốc.
- "phonemes" chứa IPA chuẩn espeak/VieNeu. Ưu tiên từ điển đã xác minh rồi đến bộ G2P gốc. Chỉ bổ sung cách đọc còn thiếu hoặc dễ sai cho tên riêng, từ viết tắt, tên ghép và phần chữ trong mã. Kiểm tra cách đọc ở mọi lần xuất hiện trước khi thêm khóa một chữ cái.
  - Quy tắc IPA: KHÔNG bọc `/.../`, KHÔNG dùng dấu chấm tách âm tiết, KHÔNG dùng `ɝ` (dùng `ɜː`), đặt trọng âm `ˈ` ngay TRƯỚC nguyên âm (`pˈaɪθən`, `vˈiːt`), và **tách khoảng trắng từng chữ cái** với từ viết tắt đọc rời (`"AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː"`, `"RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː"`).
  - KHÔNG liệt kê các từ tiếng Anh phổ thông VieNeu đã tự đọc chuẩn (`code`, `file`, `server`, `Docker`, `video`, `terminal`, `runtime`, `API`, `CLI`, `buffer`, `database`, `framework`...). Không có từ hiếm thì để `{}`.
- "sentences": mảng các câu đã dịch đủ mọi "id"; mỗi phần tử gồm "id" và "vi" (giữ nguyên cách viết tên tiếng Anh để hiện phụ đề). Có thể thêm "delivery" để chọn ngữ điệu.

Ví dụ định dạng:
{
  "source_id": "{source_id}",
  "phonemes": {
    "RabbitMQ": "ɹˈæbɪt ˈɛm kjˈuː",
    "AMQP": "ˈeɪ ˈɛm kjˈuː pˈiː",
    "Vite": "vˈiːt"
  },
  "sentences": [
    {"id": 1, "vi": "...", "delivery": "explain"},
    {"id": 2, "vi": "..."}
  ]
}"""


def _extract_phonemes(obj) -> dict[str, str]:
    """Trích từ điển phiên âm IPA {"term": "ipa"} từ khóa "phonemes" hoặc "ipa" trong JSON."""
    if not isinstance(obj, dict):
        return {}
    return validate_ipa_table(obj.get("phonemes", obj.get("ipa", {})))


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
    return _parse_reply(raw).sentences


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


def validate_translation(rows: list[dict], phonemes: dict[str, str] | None = None,
                         root: Path | None = None, style: str | dict | None = None, raw_text: str | None = None,
                         *, reply: _Reply | None = None) -> dict:
    """Kiểm tra ID, nội dung, văn phong, định dạng và phiên âm của bản dịch."""
    reply = reply or _parse_reply(raw_text or "")
    valid_ids = {r["id"] for r in rows}
    duplicate_ids = sorted(reply.duplicates)
    unknown_ids = sorted(reply.ids - valid_ids)
    empty_ids = sorted(reply.empty | {r["id"] for r in rows if not str(r.get("vi") or "").strip()})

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

    # 4. Kiểm tra bảng IPA phonemes (ký tự không hợp lệ & mục Oxford trùng với phonemes_en.csv / sea-g2p)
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
        "ipa_invalid": ipa_invalid,
        "ipa_redundant": ipa_redundant,
        "summary": summary,
    }


def save_rows(work: Path, rows: list[dict], *, history: bool = True, label: str = "Trước khi sửa lời") -> None:
    from dub.emphasis import OFF, valid_phrase
    sync.validate_translation(work, rows)
    for row in rows:
        if row.get("emphasis") and row["emphasis"] != OFF and not valid_phrase(row["vi"], row["emphasis"]):
            row.pop("emphasis")
    path = work / "translated.json"
    old = read_optional_json(path, [])
    if old == rows:
        return
    with edit_history.writing(work, label) if history else nullcontext():
        if old:
            write_json(work / "translated.prev.json", old)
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
                       **({"emphasis": old["emphasis"]} if old.get("emphasis") else {}),
                       **({"delivery": tone} if tone in DELIVERIES else {})})
    return result


def _remember_source(work: Path, sentences: list[dict], pending: list[int]) -> None:
    manifest = work / "manual/source.json"
    previous = read_optional_json(manifest, {})
    reply = work / "manual/reply.txt"
    stale = previous.get("stale_reply")
    source_id = sync.digest(sentences)
    legacy = previous.get("legacy_reply") if previous.get("source") == source_id else None
    if previous.get("source") != source_id and reply.exists():
        raw = reply.read_text(encoding="utf-8-sig")
        # Dự án cũ chưa có source.json nhưng có thể đang giữ đúng phản hồi đã nhập.
        dst = work / "translated.json"
        if (previous or pending or not dst.exists() or
                parse_manual_replies(raw) != {r["id"]: r["vi"] for r in read_json(dst)}):
            stale = sync.digest(raw)
        else:
            # Chỉ công nhận tệp cũ đã nhập là bản lặp, không áp dụng lại lời hay IPA.
            legacy = sync.digest(raw)
    state = {"source": source_id, "pending": pending, "stale_reply": stale, "require_source_id": True}
    if legacy:
        state["legacy_reply"] = legacy
    write_json(manifest, state)


def _carry_imported(last: dict, kept: dict) -> dict:
    """Chuyển mốc phản hồi theo đúng câu đã ghép, không lấy lời đang biên tập làm mốc."""
    result = {}
    for key in ("vi", "delivery"):
        previous = last.get(key, {})
        result[key] = {str(sid): previous[str(row["id"])] for sid, row in kept.items()
                       if str(row["id"]) in previous}
    return result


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
    with translation_transaction.writing(work, group="prompt") as key:
        if not missing:
            path = work / "manual/imported.json"
            last = read_optional_json(path, {})
            edit_history.checkpoint(work, "Trước khi đồng bộ lời gốc", key=key)
            save_rows(work, _translated_rows(sentences, kept, {}), history=False)
            write_json(path, {"source": sync.digest(sentences), **_carry_imported(last, kept),
                              "phonemes": last.get("phonemes", {})})
        _remember_source(work, sentences, missing)
        if missing:
            _write_manual_prompt(work, root, sentences, align_cfg, missing, style)
    # Thiếu câu là điểm dừng có chủ đích sau khi đã lưu xong prompt bổ sung.
    if not missing:
        log.info("Đã đồng bộ %d câu gốc và giữ các bản dịch tương thích.", len(sentences))
    elif stop_on_missing:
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
    limits = _syllable_plan(ordered, total=meta.get("duration"), align_cfg=ac)
    block = 0
    items = []
    for s in ordered:
        sid = s["id"]
        if sid in fixed or not ac.get("dynamic_timeline"):
            block += 1
        mn, target, mx = limits[sid]
        items.append({
            "id": sid, "sec": round(speech_slot(s), 3), "target_syllables": target,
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
    return _write_manual_prompt(work, root, sentences, align_cfg, only_ids, style)


def _write_manual_prompt(work: Path, root: Path, sentences: list[dict], align_cfg: dict | None,
                         only_ids: list[int] | None, style: str | dict | None) -> tuple[Path, Path]:
    """Dùng lời gốc đã xác thực, không gọi lại bước đồng bộ khi chỉ xuất câu thiếu."""
    saved = pending_translation(work, sentences)
    if saved:
        only_ids = translation_parts.remaining(saved)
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


def pending_translation(work: Path, sentences: list[dict]) -> dict:
    state = read_optional_json(work / "manual/source.json", {})
    ids = state.get("pending") or [s["id"] for s in sentences]
    return translation_parts.pending(work, sync.digest(sentences), ids)


def translation_session(work: Path, key: str = "") -> dict:
    rows = read_json(work / "sentences.json")
    source_id = sync.digest(rows)
    state = read_optional_json(work / "manual/source.json", {})
    if state and state["source"] != source_id:
        raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt.")
    ids = state.get("pending") or [s["id"] for s in rows]
    saved = translation_parts.pending(work, source_id, ids)
    data = translation_parts.snapshot(work, key) if key else None
    selected = data["pending"] if data else saved
    reply = translation_parts.as_reply(selected) if selected else None
    restore = translation_parts.recoverable(data, rows, ids) if data else None
    return {"revision": sync.digest([source_id, ids, saved]), "active": bool(saved),
            "history": translation_parts.history(work), "reply": reply,
            "restore": restore, "ids": ids, "source_id": source_id}


def change_translation_session(work: Path, root: Path, body: dict, align_cfg: dict, style) -> None:
    action = body.get("action")
    key = body.get("key") if action == "restore" else ""
    session = translation_session(work, key)
    if body.get("revision") != session["revision"]:
        raise ValueError("Phần dịch hoặc lời gốc vừa thay đổi. Hãy tải lại trước khi sửa.")
    reply = None
    cancel = action == "cancel" and session["active"]
    if not cancel:
        if action == "restore" and key:
            block = session["restore"]
        elif action == "edit" and session["active"]:
            block = json.loads(body["reply_text"])
        else:
            raise ValueError("Hãy chọn phần dịch cần chỉnh sửa hoặc khôi phục.")
        if not isinstance(block, dict) or block.get("source_id") != session["source_id"] or "request_id" in block:
            raise ValueError("Cần JSON của lượt ② đúng source_id hiện tại.")
        _validate_manual_block(block)
        if not block.get("sentences") or any("delivery" in r and r["delivery"] not in DELIVERIES
                                             for r in block["sentences"]):
            raise ValueError("Cần ít nhất một câu và nhãn ngữ điệu hợp lệ.")
        reply = _Reply()
        reply.add(block)
        if reply.duplicates or reply.conflicts:
            raise ValueError("ID trùng hoặc IPA xung đột trong phần dịch.")
    with translation_transaction.writing(work, group="prompt"):
        translation_parts.replace(work, session["source_id"], session["ids"], reply)
        prompt, _ = export_manual_prompt(work, root, align_cfg, style=style)
        if prompt.name != "missing.txt":
            (work / "manual/missing.txt").unlink(missing_ok=True)


def prompt_parts(work: Path, root: Path, align_cfg: dict, style, limit: int) -> list[dict]:
    """Chia phần chỉ để gửi, không đổi ID hay mốc câu. Không ghi khi xem trong Studio."""
    sentences = read_json(work / "sentences.json")
    state = read_optional_json(work / "manual/source.json", {})
    if state and state["source"] != sync.digest(sentences):
        raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt.")
    saved = pending_translation(work, sentences)
    requested = translation_parts.remaining(saved) if saved else state.get("pending")
    plan = _timing_plan(work, sentences, align_cfg, save=False)
    wanted = set(requested or (s["id"] for s in sentences))
    items = [s for s in plan["sentences"] if s["id"] in wanted]
    return [{"ids": ids, "prompt_text": build_manual_prompt(work, root, sentences, align_cfg,
                                                            ids, style, plan=plan)}
            for ids in translation_parts.split_ids(items, limit)]


def build_manual_prompt(work: Path, root: Path, sentences: list[dict], align_cfg: dict | None,
                        only_ids: list[int] | None, style: str | dict | None, *, plan: dict | None = None) -> str:
    """Tạo nội dung để xem trước hoặc xuất file, không thay đổi dữ liệu dự án."""
    meta = read_optional_json(work / "meta.json", {})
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
    if want is not None:
        saved = pending_translation(work, sentences)
        known.update({int(i): {"vi": text} for i, text in saved.get("vi", {}).items()})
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
                 phonemes: dict, *, kept: dict, staged: bool = False) -> tuple[dict, dict]:
    """Giữ sửa tay khi dán nối, so sánh riêng từng trường với lần nhập thành công."""
    path = work / "manual/imported.json"
    last = read_json(path) if path.is_file() else {}
    # IPA áp dụng cho cả video. Không xóa mốc đối chiếu khi một câu đổi nguồn.
    previous_ipa = {k.casefold(): v for k, v in last.get("phonemes", {}).items()}
    original = {"source": source_id, **_carry_imported(last, kept)}
    original["vi"].update({str(i): v for i, v in got.items()})
    original["delivery"].update({str(i): delivery.get(str(i)) for i in got})
    if last.get("source") != source_id:
        last = {}

    def merge(field, name, local, incoming):
        previous = last.get(field, {})
        if name not in previous and (local is None or (not last and not staged)):
            return incoming
        if incoming == local and local != previous.get(name):
            # reply.txt sau khi gộp có thể chứa chính bản sửa tay. Đọc lại tệp đó
            # không được biến lời sửa thành mốc để lần sau ghi đè không báo trước.
            if name in previous:
                original[field][name] = previous[name]
            else:
                original[field].pop(name, None)
            return local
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
    ipa = read_optional_json(ipa_path, {})
    names = {k.casefold(): k for k in ipa}
    for term, value in phonemes.items():
        key = term.casefold()
        name = names.setdefault(key, term)
        local, previous = ipa.get(name), previous_ipa.get(key)
        if value == previous:
            continue  # Giữ cả thao tác xóa của người biên tập.
        if local not in (previous, value):
            raise ValueError(f"Xung đột IPA {name}. Đang dùng «{local or 'đã xóa'}», phản hồi «{value}». "
                             "Bỏ mục này trong JSON để giữ cách đọc đang dùng hoặc sửa trực tiếp bảng IPA.")
        if local == previous:
            ipa[name] = value
            previous_ipa[key] = value
    original["phonemes"] = {names.get(k, k): v for k, v in previous_ipa.items()}
    return ipa, original


def import_manual_reply(work: Path, root: Path, reply_path: Path | None = None, align_cfg: dict | None = None,
                        style: str | dict | None = None, *, raw_text: str | None = None,
                        tts_cfg: dict | None = None, studio: bool = False,
                        confirm_legacy: Callable[[list, dict, dict, dict], bool] | None = None) -> dict:
    """Đọc reply.txt từ ChatGPT, kiểm tra ràng buộc bằng Python (thiếu/trùng ID, số liệu, văn phong, IPA, độ dài),
    rồi ghi translated.json + phonemes.json + out/vi_nhap.srt."""
    sentences = read_json(work / "sentences.json")
    sync.validate_rows(sentences, source=True)
    rpath = Path(reply_path) if reply_path else (work / "manual" / "reply.txt")
    if raw_text is None and not rpath.exists():
        raise FileNotFoundError(f"Không tìm thấy file câu trả lời: {rpath}. Hãy dán JSON từ ChatGPT vào đó trước.")
    raw = raw_text if raw_text is not None else rpath.read_text(encoding="utf-8-sig")
    source_id = sync.digest(sentences)
    manifest = work / "manual/source.json"
    state = read_optional_json(manifest, {})
    reply_id = sync.digest(raw)
    if state and (state["source"] != source_id or state.get("stale_reply") == reply_id):
        raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt và dán phản hồi mới.")
    reply = _parse_reply(raw)
    if (state.get("legacy_reply") == reply_id and raw_text is None and not reply_path
            and (work / "translated.json").is_file()):
        return {"ok": True, "duplicate": True, "total": len(sentences), "translated_path": work / "translated.json",
                "phonemes_count": 0, "over_budget": []}
    # Các prompt V2 xuất trước khi có cờ cũng đã yêu cầu mã trong từng khối.
    unbound = any(not isinstance(b, dict) or "source_id" not in b for b in reply.blocks)
    if unbound:
        prompt = work / "manual" / ("missing.txt" if state.get("pending") else "prompt.txt")
        if (state.get("require_source_id") or re.search(r'"source_id"\s*:', raw)
                or (prompt.is_file() and '"source_id"' in prompt.read_text(encoding="utf-8"))
                or any(isinstance(b, dict) and "source_id" in b for b in reply.blocks)):
            raise ValueError("Có phần JSON lỗi hoặc thiếu source_id. Hãy dùng đúng mã từ prompt ② cho từng khối.")
        if studio or confirm_legacy is None:
            raise ValueError("Thiếu source_id. Dùng phản hồi của prompt ② hiện tại. Với dự án cũ chưa có mã, "
                             "dùng import-translate --legacy để xem và xác nhận.")
    for block in reply.blocks:
        if isinstance(block, dict) and ("request_id" in block or
                                       ("source_id" in block and block["source_id"] != source_id)):
            raise ValueError("Sai lượt hoặc sai phiên bản lời gốc. Hãy dùng phản hồi của prompt ② hiện tại.")
        if isinstance(block, dict) and "source_id" in block:
            _validate_manual_block(block)
    bad = reply.ids - {s["id"] for s in sentences}
    invalid = bad | reply.duplicates | reply.empty
    if invalid:
        raise ValueError(f"ID sai, trùng hoặc câu trống: {sorted(invalid)}.")
    got, phonemes_map, delivery = reply.sentences, reply.phonemes, reply.delivery
    dst = work / "translated.json"
    old = read_optional_json(dst, [])
    kept = {}
    requested = [s["id"] for s in sentences]
    current = old if sync.matches_source(sentences, old) else []
    if old and not current:
        kept, pending = sync.match_translations(sentences, old)
        if not pending or pending != state.get("pending") or set(got) - set(pending):
            raise ValueError("Câu gốc đã thay đổi. Hãy tạo lại prompt và chỉ dán các ID yêu cầu.")
        requested = pending
    if not got:
        raise ValueError(f"Không đọc được câu dịch JSON nào trong {rpath}. Hãy chắc chắn đã dán kết quả từ ChatGPT.")
    if unbound and confirm_legacy and not confirm_legacy(sentences, got, delivery, phonemes_map):
        raise ValueError("Đã hủy nhập phản hồi cũ. Không thay bản dịch.")

    staged, missing = translation_parts.collect(work, source_id, requested, reply, current=bool(current))
    if staged.get("duplicate"):
        return {"ok": True, "duplicate": True, "total": len(old), "translated_path": dst,
                "phonemes_count": 0, "over_budget": []}
    if missing:
        with translation_transaction.writing(work):
            write_json(work / translation_parts.PENDING, staged)
            miss_path, _ = export_manual_prompt(work, root, align_cfg=align_cfg,
                                                only_ids=missing, style=style)
        return {"ok": False, "missing": missing, "missing_file": miss_path,
                "found": len(sentences) - len(missing), "total": len(sentences)}

    phonemes_map, imported = _merge_reply(work, source_id, current, got, delivery, phonemes_map,
                                          kept=kept, staged=bool(staged))
    got.update({sid: r["vi"] for sid, r in kept.items()})
    rows = _translated_rows(sentences, kept, got, delivery)
    for prior, row in zip(current, rows):
        if prior.get("emphasis"):
            row["emphasis"] = prior["emphasis"]
        if prior["vi"] == row["vi"]:
            # Việc bổ sung IPA không được đánh dấu mọi câu cũ là đã sửa.
            if "vi_draft" in prior:
                row["vi_draft"] = prior["vi_draft"]
            else:
                row.pop("vi_draft", None)
    with translation_transaction.writing(work) as key:
        if old and (old != rows or phonemes_map != read_optional_json(work / "phonemes.json", {})):
            edit_history.checkpoint(work, "Trước khi nhập lượt ②", key=key)
        save_rows(work, rows, history=False)
        if phonemes_map:
            save_phonemes(work, root, phonemes_map, tts_cfg, history=False)
        partial = bool(kept and state.get("pending") and rpath == work / "manual/reply.txt")
        if partial:
            (work / "manual/partial_reply.txt").write_text(raw, encoding="utf-8")
        if staged or partial:
            write_json(work / "manual/reply.txt", {"source_id": source_id, "phonemes": phonemes_map,
                       "sentences": [{k: r[k] for k in ("id", "vi", "delivery") if k in r} for r in rows]})
        elif raw_text is not None:
            (work / "manual").mkdir(exist_ok=True)
            (work / "manual/reply.txt").write_text(raw, encoding="utf-8")
        if staged:
            imported["parts"] = staged["parts"]
        write_json(work / "manual/imported.json", imported)
        (work / translation_parts.PENDING).unlink(missing_ok=True)
        if state.get("pending"):
            export_manual_prompt(work, root, align_cfg, style=style)
        (work / "manual/missing.txt").unlink(missing_ok=True)
        result = _import_report(work, root, sentences, rows, got, phonemes_map, reply, align_cfg, style, tts_cfg)
        if studio:
            from dub.tts import audit_terms
            result["terms_audit"] = audit_terms(work, root, tts_cfg or {}, preview=False)
        return result


def _import_report(work, root, sentences, rows, got, phonemes_map, reply, align_cfg, style, tts_cfg):
    from dub.align import classify
    from dub.textnorm import count_syllables_bilingual, normalize_bilingual
    from dub.tts import expand_phoneme_keys, speech_input, voice_ipa

    meta = read_optional_json(work / "meta.json", {})

    # So sánh thời lượng dự đoán với khung từng câu và các mốc chuyển cảnh đã biết.
    from dub.timeline import dynamic_place, find_anchors, plan_speed_fixes
    from dub.timing import predict_seconds

    ac = align_cfg or {}
    rate = float(ac.get("syllables_per_second") or 4.7)
    total_dur = float(meta.get("duration") or 0.0) or (max((r["end"] for r in rows), default=0.0) + 1.0)
    ipa = voice_ipa(expand_phoneme_keys(load_ipa_phonemes(root, work)))
    normalized = {r["id"]: normalize_bilingual(speech_input(r, {}, tts_cfg)) for r in with_pauses(work, rows)}
    syl_map = {sid: count_syllables_bilingual(text, ipa) for sid, text in normalized.items()}
    est_durs = {sid: predict_seconds(text, syl_map[sid], ac) for sid, text in normalized.items()}
    ordered = sorted(with_pauses(work, sentences), key=lambda s: s["start"])
    timing = _timing_plan(work, sentences, ac, save=True)
    budgets = {s["id"]: s["max_syllables"] for s in timing["sentences"]}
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
    length_fix = _length_forecast(timing["sentences"], got, syl_map, ac, est_durs, plan)
    validation = validate_translation(
        rows, phonemes=phonemes_map, root=root, style=style, reply=reply,
    )
    return {
        "ok": True, "total": len(rows), "over_budget": over, "translated_path": work / "translated.json",
        "phonemes_count": len(phonemes_map), "phonemes_path": work / "phonemes.json" if phonemes_map else None,
        "length_fix": length_fix,
        "validation": validation,
    }


def _length_forecast(sentences: list[dict], got: dict[int, str], syllables: dict[int, int],
                     align_cfg: dict, estimates: dict[int, float], plan: dict[int, float | None]) -> dict:
    """Dự báo trong bộ nhớ. Chỉ xuất yêu cầu sửa lời sau khi đo WAV và căn giờ."""
    from dub.align import syllable_goal
    from dub.qc import silence_limit_ms

    # Prompt nhắm sàn 0,85 nhưng chỉ cảnh báo câu ngắn RÕ RỆT (sàn 0,80, vẫn giữ giới hạn chống độn chữ):
    # đo trên 4 video, mức này bắt 39/51 câu lỗi im lặng thật và báo nhầm 37 câu (sàn 0,85: báo nhầm 77).
    check_ratio = float(align_cfg.get("length_check_ratio", 0.80))
    floor_cfg = {**align_cfg, "min_syllable_ratio": check_ratio}
    ordered_ids = [s["id"] for s in sorted(sentences, key=lambda x: x["start"])]
    items: list[dict] = []
    rate = float(align_cfg.get("syllables_per_second") or 4.7)
    for s in sentences:
        sid = s["id"]
        mn, mx = s["min_syllables"], s["max_syllables"]
        floor, _ = syllable_goal(s["sec"], mx, s["en"], rate, floor_cfg)
        n = syllables[sid]
        correction = round(estimates[sid] * rate) - n
        # Câu dài ít từ có thể vượt sàn theo số từ nhưng vẫn hụt nhiều thời gian.
        # Chỉ cảnh báo trước, không thêm lời hay thay đổi điều kiện dừng QC.
        if s["sec"] >= 6 and len(s["en"].split()) >= 8 and s.get("anchor", True):
            limit = silence_limit_ms(s.get("frame_sec", s["sec"]), align_cfg.get("qc") or {}) / 1000
            slowest = float(align_cfg.get("min_atempo", 0.90))
            if slowest > 0 and s["sec"] - estimates[sid] / slowest > limit:
                floor = max(floor, min(s["target_syllables"], math.ceil(s["sec"] * rate * check_ratio)))
        if sid in plan and plan[sid] is None:
            continue
        if sid not in plan and floor <= n + correction <= mx:
            continue
        expand = sid not in plan and n + correction < floor
        mn, mx = max(1, mn - correction), max(1, mx - correction)
        goal = max(mn, min(mx, s["target_syllables"] - correction))
        if sid in plan:
            goal = mx = n + round((plan[sid] - estimates[sid]) * rate)
            mn = min(mn, mx)
        item = {"id": sid, "action": "expand" if expand else "shorten", "sec": round(s["sec"], 2),
                "estimated_sec": round(estimates[sid], 2), "delta_sec": round((goal - n) / rate, 2),
                "syl_now": n, "delta_syllables": goal - n,
                "target_syllables": goal, "min_syllables": mn, "max_syllables": mx,
                "en": s["en"], "vi": got[sid]}
        items.append(item)
    _attach_neighbors(items, ordered_ids, got)
    return {"short": [it["id"] for it in items if it["action"] == "expand"],
            "long": [it["id"] for it in items if it["action"] == "shorten"], "items": items}
