from dub.segment import build_sentences, is_sentence_end


def words_from(text: str, start: float = 0.0, step: float = 0.3, pauses: dict | None = None):
    out, t = [], start
    for i, w in enumerate(text.split()):
        t += (pauses or {}).get(i, 0.0)
        out.append({"start": round(t, 3), "end": round(t + step * 0.8, 3), "word": " " + w})
        t += step
    return out


def test_sentence_end_rules():
    assert is_sentence_end("world.")
    assert is_sentence_end("really?")
    assert is_sentence_end('"done."')
    assert not is_sentence_end("Mr.")
    assert not is_sentence_end("U.S.")
    assert not is_sentence_end("so...")


def test_whisper_astronomy_term_preserves_raw_words_and_times(tmp_path):
    from dub import source_review
    from dub.segment import _review_words, join_words
    from dub.utils import write_json

    text = "Astronomers observed a sunlight star."
    original = words_from(text)
    data = {"model": "whisper", "language": "en", "segments": [{"text": text, "words": original}]}
    words, report = _review_words(data, [], True)
    assert join_words(words) == "Astronomers observed a Sun-like star."
    assert join_words(original) == report["recovered"][0]["text"] == text
    write_json(tmp_path / "asr.json", data)
    assert source_review._split_points(tmp_path, build_sentences(words))[1][2][1] == "a Sun-like star."
    assert [(w["start"], w["end"]) for w in words] == [(w["start"], w["end"]) for w in original]
    assert _review_words(data, [], False)[0] == original
    assert _review_words({**data, "model": "human_subtitles"}, [], True)[0] == original
    for other in ("We saw a sunlight star.", "Astronomers study sunlight.", "Astronomers like sunlight. Stars shine."):
        data["segments"] = [{"text": other, "words": words_from(other)}]
        assert join_words(_review_words(data, [], True)[0]) == other
    assert not is_sentence_end("hello,")


def test_lowercase_whisper_warning_and_contextual_correction():
    from dub.segment import _review_words, join_words

    def review(text, probability, model="large-v3-turbo"):
        words = words_from(text)
        words[-1]["p"] = probability
        data = {"model": model, "language": "en", "segments": [{"words": words, "text": text}]}
        selected, report = _review_words(data, [], True)
        assert join_words(words) == text
        return join_words(selected), report

    phrase = "The elephants have really long fronts."
    text, report = review(phrase, .447)
    assert text.endswith("long trunks.")
    assert report["uncertain_terms"][0]["term"] == "fronts"
    assert report["recovered"][0]["text"] == phrase
    assert review(phrase, .9)[0] == phrase
    assert review(phrase, .1, "human_subtitles")[0] == phrase
    text, report = review("There are long fronts.", .15)
    assert text.endswith("long fronts.") and not report["recovered"]
    assert report["uncertain_terms"][0]["p"] == .15


def test_split_on_punctuation():
    s = build_sentences(words_from("Hello there. How are you? I am fine!"))
    assert [x["text"] for x in s] == ["Hello there.", "How are you?", "I am fine!"]
    assert [x["id"] for x in s] == [1, 2, 3]
    assert s[0]["start"] == 0.0 and s[1]["start"] > s[0]["end"]


def test_split_on_long_pause():
    w = words_from("so we start here and then we continue", pauses={4: 1.5})
    s = build_sentences(w, max_pause=0.7)
    assert [x["text"] for x in s] == ["so we start here", "and then we continue"]


def test_abbreviation_does_not_split():
    s = build_sentences(words_from("I met Dr. Smith in the U.S. last year."))
    assert len(s) == 1


def test_long_sentence_split_at_comma_near_middle():
    text = ("one two three four five six seven, eight nine ten eleven twelve thirteen, "
            "fourteen fifteen sixteen seventeen eighteen nineteen twenty.")
    s = build_sentences(words_from(text, step=0.5), max_duration=6.0)
    assert len(s) >= 2
    assert all(x["end"] - x["start"] <= 6.0 for x in s)
    assert s[0]["text"].endswith(",")
    assert " ".join(x["text"] for x in s) == text


def test_empty():
    assert build_sentences([]) == []


def test_long_unpunctuated_splits_on_breath_pause():
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi"
    w = words_from(text, step=0.4, pauses={8: 0.22})
    s = build_sentences(w, max_duration=4.5, max_words=10)
    assert len(s) == 2
    assert s[0]["text"].endswith("theta")
    assert s[1]["text"].startswith("iota")


def test_merge_short_unended_fragment_forward():
    # "So," đứng riêng sau khoảng lặng 0.9s -> được gộp vào câu tiếp theo để không đọc rời 1 chữ
    w = words_from("So, when we build GrokBot it works well.", step=0.3, pauses={1: 0.9})
    s = build_sentences(w, max_pause=0.7, min_words=3, max_merge_gap=1.5)
    assert len(s) == 1
    assert s[0]["text"] == "So, when we build GrokBot it works well."


def test_smart_segment_avoids_dangling_words():
    # Chính giữa câu nằm ở giới từ/mạo từ ("of", "the") -> phải tránh cắt ngay sau từ treo lơ lửng
    text = "API provides interface for the application of the software system running smoothly"
    w = words_from(text, step=0.5)
    s = build_sentences(w, max_duration=3.5, max_words=7)
    assert len(s) >= 2
    for seg in s[:-1]:
        last = seg["text"].split()[-1].lower().strip(",.")
        assert last not in {"the", "of", "for", "a", "an", "to"}
    assert " ".join(x["text"] for x in s) == text


def test_vad_guided_split_and_pause_metadata():
    # Câu dài không dấu phẩy, word gap đều nhau nhưng Silero VAD có khoảng im lặng thực 0.45s giữa từ 4 và 5
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa"
    w = words_from(text, step=0.5)  # từ 4 ("epsilon") kết thúc 2.4, từ 5 ("zeta") bắt đầu 2.5
    vad = [{"start": 0.0, "end": 2.2}, {"start": 2.65, "end": 5.0}]
    s = build_sentences(w, max_duration=3.0, max_words=6, vad_segments=vad)
    assert len(s) == 2
    assert s[0]["text"] == "alpha beta gamma delta epsilon"
    assert s[1]["text"] == "zeta eta theta iota kappa"
    assert s[0]["pause_after"] == 0.45

    # Kiểm tra metadata pause_after & pause_type theo dấu câu + khoảng nghỉ
    w2 = words_from("First sentence. Next topic! Short clause, end.", step=0.3, pauses={2: 0.8, 4: 0.35})
    s2 = build_sentences(w2)
    assert s2[0]["pause_type"] == "topic_shift"
    assert s2[1]["pause_type"] == "sentence"
    assert s2[0]["pause_after"] >= 0.8


def test_vad_missed_speech_cannot_turn_a_short_pause_into_minutes():
    from dub.vad import vad_silence_between

    spans = [{"start": 51, "end": 52}, {"start": 263, "end": 264}]
    assert vad_silence_between(105.49, 177.99, spans) == 72.5
    assert vad_silence_between(157.45, 157.55, spans) == 0.1
    assert vad_silence_between(157.5, 157.5, spans) == 0
    assert vad_silence_between(52, 263, spans) == 211


def test_micro_one_word_sentence_merges_only_when_tightly_attached_and_vad_bisect():
    from dub.vad import vad_silence_between

    # "So." bám sát ngay trước câu tiếp theo (gap 0.1s) -> gộp vào câu sau tránh 1 từ đứng lẻ
    w_tight = words_from("So. Today we build an AI tool.", step=0.3)
    s_tight = build_sentences(w_tight)
    assert len(s_tight) == 1 and s_tight[0]["text"] == "So. Today we build an AI tool."

    # "No!" đứng riêng với khoảng nghỉ dài 1.2s -> giữ riêng để giữ nhịp nhấn
    w_drama = words_from("No! We should never do that.", step=0.3, pauses={1: 1.2})
    s_drama = build_sentences(w_drama)
    assert len(s_drama) == 2 and s_drama[0]["text"] == "No!"

    # Kiểm chứng vad_silence_between dùng bisect cho kết quả chính xác trên danh sách nhiều vùng thoại
    spans = [{"start": i * 2.0, "end": i * 2.0 + 1.4} for i in range(50)]
    assert vad_silence_between(1.4, 2.0, spans) == 0.6
    assert vad_silence_between(51.4, 52.0, spans) == 0.6
    assert vad_silence_between(10.2, 11.2, spans) == 0.0


def test_merge_short_discourse_fillers_and_subordinate_tails():
    # Chuỗi từ đệm "So." + "Okay." bám trước câu tiếp theo -> gộp thành 1 câu mượt
    w_chain = [
        {"start": 0.00, "end": 0.21, "word": " So."},
        {"start": 0.77, "end": 1.27, "word": " Okay."},
        {"start": 1.37, "end": 1.70, "word": " Now"},
        {"start": 1.72, "end": 2.00, "word": " we"},
        {"start": 2.02, "end": 2.40, "word": " run"},
        {"start": 2.42, "end": 2.80, "word": " it."},
    ]
    s_chain = build_sentences(w_chain, max_pause=0.85)
    assert len(s_chain) == 1
    assert s_chain[0]["text"] == "So. Okay. Now we run it."

    # Mệnh đề phụ ngắn bám sát ngay sau câu trước ("If you care about that.") -> gộp ngược vào câu trước
    w_sub = [
        {"start": 0.00, "end": 0.50, "word": " Add"},
        {"start": 0.52, "end": 1.00, "word": " a"},
        {"start": 1.02, "end": 1.50, "word": " rule"},
        {"start": 1.52, "end": 2.20, "word": " here."},
        {"start": 2.38, "end": 2.50, "word": " If"},
        {"start": 2.51, "end": 2.65, "word": " you"},
        {"start": 2.66, "end": 2.80, "word": " care"},
        {"start": 2.81, "end": 2.95, "word": " about"},
        {"start": 2.96, "end": 3.00, "word": " that."},
    ]
    s_sub = build_sentences(w_sub, max_pause=0.85)
    assert len(s_sub) == 1
    assert s_sub[0]["text"] == "Add a rule here. If you care about that."

    # Câu đuôi 2 từ siêu ngắn ("That's fine.", 0.38s, cách 0.10s) -> gộp ngược vào câu trước
    w_tail = [
        {"start": 0.00, "end": 0.40, "word": " Auto"},
        {"start": 0.42, "end": 0.80, "word": " mode"},
        {"start": 0.82, "end": 1.20, "word": " runs"},
        {"start": 1.22, "end": 1.50, "word": " it."},
        {"start": 1.60, "end": 1.78, "word": " That's"},
        {"start": 1.80, "end": 1.98, "word": " fine."},
    ]
    s_tail = build_sentences(w_tail, max_pause=0.85)
    assert len(s_tail) == 1
    assert s_tail[0]["text"] == "Auto mode runs it. That's fine."
