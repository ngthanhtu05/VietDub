"""Khâu 4 — gom các từ Whisper thành câu trọn vẹn.

Nối từ cho đến khi gặp dấu kết câu (. ? !) hoặc một khoảng lặng dài. Câu quá dài thì cắt ở
dấu phẩy gần giữa nhất, để TTS không phải đọc một mạch quá dài.
"""

from __future__ import annotations

import re
from pathlib import Path

from dub.utils import log, read_json, write_json

ABBREVIATIONS = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "st.", "vs.", "etc.", "e.g.", "i.e.",
    "inc.", "ltd.", "co.", "corp.", "no.", "approx.", "fig.", "vol.", "dept.", "est.", "mt.",
}
CLAUSE_END = (",", ";", ":", "—", "–")
CONJUNCTIONS = {"and", "but", "so", "because", "which", "that", "or", "when", "where", "while",
                "if", "then", "although", "since", "until", "unless", "however", "whereas"}
# Từ đệm mở đầu ngắn Whisper hay tự đóng dấu chấm riêng ("So.", "Okay.", "Right.")
DISCOURSE_FILLERS = {"so", "okay", "ok", "right", "well", "now", "alright", "yeah", "yes", "wait", "look", "actually"}
# Mệnh đề phụ ngắn bám ngay sau câu trước bị Whisper đặt dấu chấm sớm ("If you care about that.", "So they come along.")
SUBORDINATE_STARTERS = {"if", "so", "because", "cause", "which", "that", "unless", "although", "though",
                        "while", "when", "where", "since", "until", "and", "but", "or"}
# Không cắt ngay sau mạo từ, giới từ, từ sở hữu hay trợ động từ treo lơ lửng (tránh cắt giữa cụm danh/động từ)
NO_BREAK_AFTER = {
    "a", "an", "the", "of", "to", "for", "in", "on", "at", "by", "with", "from", "into", "about", "as",
    "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those",
    "is", "are", "was", "were", "be", "been", "has", "have", "had", "will", "would", "can", "could",
    "should", "may", "might", "not", "very", "more", "most", "each", "every", "some", "any", "no",
}
CLOSERS = "\"')]”’»"


def _clean(word: str) -> str:
    return word.strip().lower().rstrip(CLOSERS)


def _bare(word: str) -> str:
    return _clean(word).strip(",.;:!?—–\"'()[]")


def is_sentence_end(word: str) -> bool:
    w = _clean(word)
    if w.endswith(("?", "!")):
        return True
    # Whisper hay dùng dấu ba chấm cho chỗ ngập ngừng giữa câu.
    if not w.endswith(".") or w.endswith("...") or w in ABBREVIATIONS:
        return False
    return not re.fullmatch(r"(?:[a-z]\.){2,}", w)  # u.s., a.m.


def join_words(words: list[dict]) -> str:
    return re.sub(r"\s+", " ", "".join(w["word"] for w in words)).strip()


def _duration(words: list[dict]) -> float:
    return words[-1]["end"] - words[0]["start"]


def _pick_split(words: list[dict], min_side: int, vad_segments: list[dict] | None = None) -> int:
    """Trả về chỉ số i: tách thành words[:i+1] và words[i+1:] theo dấu câu, khoảng nghỉ VAD, liên từ và ranh giới cụm từ."""
    from dub.vad import vad_silence_between

    n = len(words)
    lo, hi = min_side - 1, n - min_side - 1
    if lo > hi:
        lo, hi = 0, n - 2
    all_cands = list(range(lo, hi + 1))
    # Ưu tiên tránh cắt ngay sau từ treo lơ lửng (mạo từ, giới từ, trợ động từ)
    safe = [i for i in all_cands if _bare(words[i]["word"]) not in NO_BREAK_AFTER]
    candidates = safe or all_cands
    mid = (words[0]["start"] + words[-1]["end"]) / 2

    def dist(i: int) -> float:
        return abs(words[i]["end"] - mid)

    commas = [i for i in candidates if _clean(words[i]["word"]).endswith(CLAUSE_END)]
    if commas:
        return min(commas, key=dist)
    if vad_segments:
        vad_gaps = [
            (vad_silence_between(words[i]["end"], words[i + 1]["start"], vad_segments), i)
            for i in candidates
        ]
        real_sil = [g for g in vad_gaps if g[0] >= 0.22]
        if real_sil:
            return max(real_sil)[1]
    gaps = [(words[i + 1]["start"] - words[i]["end"], i) for i in candidates]
    big = [g for g in gaps if g[0] >= 0.3]
    if big:
        return max(big)[1]
    conj = [i for i in candidates if _bare(words[i + 1]["word"]) in CONJUNCTIONS]
    if conj:
        return min(conj, key=dist)
    small = [g for g in gaps if g[0] >= 0.15]
    if small:
        return max(small)[1]
    return min(candidates, key=dist)


def split_long(words: list[dict], max_duration: float, max_words: int,
               vad_segments: list[dict] | None = None) -> list[list[dict]]:
    if len(words) < 4 or (_duration(words) <= max_duration and len(words) <= max_words):
        return [words]
    i = _pick_split(words, min_side=3, vad_segments=vad_segments)
    return (split_long(words[: i + 1], max_duration, max_words, vad_segments)
            + split_long(words[i + 1:], max_duration, max_words, vad_segments))


def merge_short_fragments(pieces: list[list[dict]], max_duration: float, max_words: int,
                          min_words: int = 3, max_merge_gap: float = 1.5) -> list[list[dict]]:
    """Gộp các mảnh cụt dở câu (<= min_words từ, chưa có dấu kết câu . ? !) và câu đệm/mệnh đề phụ cực ngắn
    (vd 'So.', 'Okay.', 'Right.', 'That's fine.', 'If you care about that.') vào câu kề nó để tránh nhịp cụt."""
    if min_words <= 0 or len(pieces) <= 1:
        return pieces
    pieces = list(pieces)
    out: list[list[dict]] = []
    i = 0
    n = len(pieces)
    while i < n:
        p = pieces[i]
        dur = _duration(p)
        last_clean = _clean(p[-1]["word"])
        has_end = is_sentence_end(p[-1]["word"])
        is_emphatic = last_clean.endswith(("?", "!"))
        is_short_frag = (len(p) <= min_words or dur < 1.0) and not has_end

        # 1) Từ đệm mở đầu ngắn ("So.", "Okay.", hoặc chuỗi "So. Okay.") bám trước câu tiếp theo -> gộp về sau
        all_fillers = all(_bare(w["word"]) in DISCOURSE_FILLERS for w in p)
        gap_fwd = (pieces[i + 1][0]["start"] - p[-1]["end"]) if i + 1 < n else 999.0
        is_micro_fwd = (
            not is_emphatic
            and i + 1 < n
            and (
                (len(p) == 1 and dur < 0.65 and gap_fwd <= (0.65 if all_fillers else 0.45))
                or (all_fillers and len(p) <= 2 and dur < 1.5 and gap_fwd <= 0.45)
            )
        )

        # 2) Đuôi cực ngắn hoặc mệnh đề phụ ngắn bám sát ngay sau câu trước -> gộp ngược về trước
        prev_emphatic = bool(out) and _clean(out[-1][-1]["word"]).endswith(("?", "!"))
        gap_bwd = (p[0]["start"] - out[-1][-1]["end"]) if out else 999.0
        is_micro_bwd = (
            bool(out)
            and not prev_emphatic
            and not is_emphatic
            and gap_bwd <= 0.28
            and (
                (len(p) == 1 and dur < 0.50)
                or (len(p) == 2 and dur < 0.45)
                or (len(p) <= 5 and dur < 0.80 and _bare(p[0]["word"]) in SUBORDINATE_STARTERS)
            )
        )

        if is_short_frag or is_micro_fwd:
            # Ưu tiên gộp về phía sau (vd "Vì vậy," + "khi xây dựng...", "So." + "Okay." + "Now...")
            if i + 1 < n:
                nxt = pieces[i + 1]
                if (gap_fwd <= max_merge_gap and len(p) + len(nxt) <= max_words
                        and nxt[-1]["end"] - p[0]["start"] <= max_duration * 1.15):
                    pieces[i + 1] = p + nxt
                    i += 1
                    continue
            # Nếu không gộp được về sau thì gộp vào mảnh dở phía trước
            if is_short_frag and out and not is_sentence_end(out[-1][-1]["word"]):
                prev = out[-1]
                if (gap_bwd <= max_merge_gap and len(prev) + len(p) <= max_words
                        and p[-1]["end"] - prev[0]["start"] <= max_duration * 1.15):
                    out[-1] = prev + p
                    i += 1
                    continue

        if is_micro_bwd:
            prev = out[-1]
            if (len(prev) + len(p) <= max_words
                    and p[-1]["end"] - prev[0]["start"] <= max_duration * 1.15):
                out[-1] = prev + p
                i += 1
                continue

        out.append(p)
        i += 1
    return out


def build_sentences(words: list[dict], max_pause: float = 0.7, max_duration: float = 12.0,
                    max_words: int = 40, min_words: int = 3, max_merge_gap: float = 1.5,
                    vad_segments: list[dict] | None = None) -> list[dict]:
    from dub.vad import classify_pause, vad_silence_between

    words = [w for w in words if w.get("word", "").strip()]
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if nxt is None:
            groups.append(cur)
            cur = []
            continue
        gap = nxt["start"] - w["end"]
        sil = vad_silence_between(w["end"], nxt["start"], vad_segments) if vad_segments else gap
        if is_sentence_end(w["word"]) or gap >= max_pause or sil >= max_pause:
            groups.append(cur)
            cur = []
    pieces: list[list[dict]] = []
    for g in groups:
        pieces.extend(split_long(g, max_duration, max_words, vad_segments=vad_segments))
    pieces = merge_short_fragments(pieces, max_duration, max_words, min_words=min_words, max_merge_gap=max_merge_gap)

    out = []
    for k, p in enumerate(pieces):
        st = round(p[0]["start"], 3)
        en = round(p[-1]["end"], 3)
        text = join_words(p)
        nxt_st = round(pieces[k + 1][0]["start"], 3) if k + 1 < len(pieces) else en
        raw_gap = max(0.0, nxt_st - en)
        eff_gap = vad_silence_between(en, nxt_st, vad_segments) if (vad_segments and raw_gap > 0) else raw_gap
        ptype, _ = classify_pause(eff_gap, text)
        out.append({
            "id": k + 1, "start": st, "end": en, "text": text,
            "pause_after": round(eff_gap, 3), "pause_type": ptype,
        })
    return out


def contextual_terms(words: list[dict]) -> list[dict]:
    """Chỉ sửa khi có ngữ cảnh trong cùng đoạn. Giữ mốc từ, không ghi đè lời Whisper."""
    text = join_words(words)
    astronomy = re.search(r"\b(?:astronomers?|black holes?|exoplanets?|stellar)\b", text, re.IGNORECASE)
    result = list(words)
    for i, word in enumerate(words):
        if (astronomy and i + 1 < len(words) and _clean(word["word"]) == "sunlight"
                and _bare(words[i + 1]["word"]) in {"star", "stars"}
                and words[i + 1]["start"] - word["end"] <= 0.25):
            result[i] = {**word, "word": re.sub("sunlight", "Sun-like", word["word"], flags=re.IGNORECASE)}
        if (i and word.get("p", 1) < 0.45 and _bare(word["word"]) in {"front", "fronts"}
                and _clean(words[i-1]["word"]) == "long" and word["start"] - words[i-1]["end"] <= 0.5
                and any(_bare(w["word"]) in {"elephant", "elephants"} for w in words[max(0, i-20):i])):
            result[i] = {**word, "word": re.sub("front", "trunk", word["word"], flags=re.IGNORECASE)}
    return result


def with_gap_words(words: list[dict], asr: dict) -> list[dict]:
    """Dùng chung thứ tự từ bổ sung khi chia câu và khi xác minh mốc tách ở lượt ①."""
    extra = [word for gap in asr.get("gap_reviews", []) for word in gap["words"]]
    return sorted(words + extra, key=lambda word: word["start"]) if extra else words


def _review_words(asr: dict, vad_segments: list, enabled: bool, *, preview=False) -> tuple[list, dict]:
    from dub.asr import suspect_segments

    review = enabled and asr.get("model") != "human_subtitles"
    suspects = suspect_segments(asr["segments"], vad_segments or []) if review else {}
    report = {"quarantined": [], "recovered": [], "warnings": [], "uncertain_terms": []}
    words = []

    def note_uncertain(group):
        for word in group:
            token = word["word"].strip(" .,!?;:\"'()")
            if word.get("p", 1) < 0.45 and len(token) >= 3:
                report["uncertain_terms"].append({"term": token, "start": word["start"], "p": word["p"]})

    for i, seg in enumerate(asr["segments"]):
        item = suspects.get(i)
        retry = (asr.get("retry_words") or {}).get(str(i)) if item else None
        if retry:
            report["recovered"].append({**item, "replacement": join_words(retry)})
        elif item:
            if item["quarantine"] and not preview:
                report["quarantined"].append(item)
                continue
            report["warnings"].append(item)
        selected = retry or seg["words"]
        if review and asr.get("language") == "en":
            corrected = contextual_terms(selected)
            if corrected != selected:
                report["recovered"].append({"start": selected[0]["start"], "end": selected[-1]["end"],
                                            "text": join_words(selected), "replacement": join_words(corrected),
                                            "reasons": ["ngữ cảnh trong đoạn"], "term_fix": True})
                selected = corrected
        words.extend(selected)
        if review:
            note_uncertain(retry or seg["words"])
    if review:
        for gap in asr.get("gap_reviews", []):
            note_uncertain(gap["words"])
            text = join_words(gap["words"]) if gap["words"] else "Chưa xác định được lời."
            reason = "Lời bổ sung khi bỏ lọc VAD" if gap["words"] else "Có tiếng nhưng chưa rõ lời"
            report["warnings"].append({"start": gap["start"], "end": gap["end"], "text": text, "reasons": [reason]})
        report["uncertain_terms"].sort(key=lambda term: term["start"])
        words = with_gap_words(words, asr)
    return words, report


def _spans(work: Path) -> list:
    from dub.vad import speech_spans
    return speech_spans(work)


def review_source(work: Path) -> dict:
    """Quét lại ASR đã lưu, đối chiếu với bản đang biên tập, không chia lại câu."""
    from dub.sync import digest

    asr = read_json(work / "asr.json")
    sentences = read_json(work / "sentences.json")
    _, report = _review_words(asr, _spans(work), True, preview=True)
    for item in report["warnings"]:
        item["source_ids"] = [s["id"] for s in sentences
                              if s["start"] < item["end"] and item["start"] < s["end"]]
    report["source_revision"] = digest(sentences)
    report["human_subtitles"] = asr.get("model") == "human_subtitles"
    return report


def apply_source_actions(sentences: list[dict], actions: dict, work: Path) -> list[dict]:
    """Giữ ID câu không đổi, chỉ gộp vào câu liền trước theo lựa chọn đã xác nhận."""
    from dub.sync import validate_rows
    from dub.vad import classify_pause, vad_silence_between

    if not isinstance(actions, dict) or set(actions) - {str(s["id"]) for s in sentences}:
        raise ValueError("Danh sách câu cần sửa không hợp lệ.")
    result = []
    for i, s in enumerate(sentences):
        action = actions.get(str(s["id"]), "keep")
        if action == "drop":
            continue
        if action == "merge":
            if not result or actions.get(str(sentences[i-1]["id"])) == "drop":
                raise ValueError("Không thể gộp khi thiếu câu liền trước.")
            previous = result[-1]
            previous["text"] += " " + s["text"]
            previous["end"] = max(previous["end"], s["end"])
        elif action == "keep":
            result.append(dict(s))
        else:
            raise ValueError("Thao tác sửa lời gốc không hợp lệ.")
    validate_rows(result, source=True)
    spans = _spans(work)
    for i, row in enumerate(result):
        end = row["end"]
        nxt = result[i+1]["start"] if i+1 < len(result) else end
        gap = vad_silence_between(end, nxt, spans) if nxt > end else 0
        row["pause_after"] = round(gap, 3)
        row["pause_type"] = classify_pause(gap, row["text"])[0]
    return result


def run(work: Path, cfg: dict) -> None:
    vad_segments = _spans(work)
    words, report = _review_words(read_json(work / "asr.json"), vad_segments, cfg.get("review_asr", True))
    write_json(work / "asr_review.json", report)
    if report["quarantined"]:
        log.warning("Tạm loại %d đoạn Whisper bất thường. Xem asr_review.json để kiểm tra.",
                    len(report["quarantined"]))
    if not words:
        raise ValueError("Không còn lời thoại hợp lệ, hãy kiểm tra asr.json và asr_review.json.")
    sentences = build_sentences(
        words,
        max_pause=float(cfg.get("max_pause", 0.85)),
        max_duration=float(cfg.get("max_duration", 13.5)),
        max_words=int(cfg.get("max_words", 45)),
        min_words=int(cfg.get("merge_short_words", 3)),
        max_merge_gap=float(cfg.get("merge_max_gap", 1.5)),
        vad_segments=vad_segments,
    )
    from dub.translation_parts import before_source_change
    before_source_change(work, sentences)
    write_json(work / "sentences.json", sentences)
    log.info("Gom được %d câu từ %d từ%s.", len(sentences), len(words),
             " (có kết hợp Silero VAD)" if vad_segments else "")
