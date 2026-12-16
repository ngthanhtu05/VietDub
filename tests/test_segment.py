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
    assert not is_sentence_end("hello,")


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
