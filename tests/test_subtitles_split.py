import re

from dub.mix import subtitle_entries, write_subtitle_files
from dub.subtitles import split_bilingual_cue, split_cue, wrap_lines

LONG_VI = ("Ngoài ra, Python có cả một hệ sinh thái thư viện bên thứ ba khổng lồ, như các framework học sâu "
           "như TensorFlow, hay lớp bọc cho những gói hiệu năng cao cấp thấp như OpenCV, và hầu hết đều cài "
           "đặt nhanh gọn qua trình quản lý gói pip.")
LONG_EN = ("Additionally, Python has a huge ecosystem of third-party libraries, like deep learning frameworks "
           "such as TensorFlow, or wrappers for high-performance low-level packages like OpenCV, and most "
           "install quickly via the pip package manager.")


def _flat(text: str) -> str:
    return text.replace("\n", " ")


def test_long_sentence_becomes_contiguous_two_line_cues():
    cues = split_cue(121.16, 133.99, LONG_VI, max_chars=42, max_lines=2, min_dur=1.2)
    assert len(cues) >= 3
    assert all(len(t.split("\n")) <= 2 for _, _, t in cues)
    assert all(len(line) <= 42 for _, _, t in cues for line in t.split("\n"))
    assert " ".join(_flat(t) for _, _, t in cues) == LONG_VI  # không mất, không lặp chữ
    assert cues[0][0] == 121.16 and cues[-1][1] == 133.99
    assert all(a[1] == b[0] for a, b in zip(cues, cues[1:]))  # nối liền, không chồng, không hở
    assert all(e - s >= 1.2 for s, e, _ in cues)


def test_split_prefers_comma_over_mid_phrase():
    text = ("Hôm nay mình sẽ giới thiệu một công cụ rất thú vị, giúp các bạn tiết kiệm "
            "thời gian làm việc mỗi ngày.")
    cues = split_cue(0.0, 6.0, text, max_chars=42, max_lines=2, min_dur=1.0)
    assert len(cues) == 2
    assert _flat(cues[0][2]).endswith("thú vị,")


def test_wrap_lines_balances_and_prefers_punctuation():
    text = "Trên máy mình chạy ngon lành, nhưng máy bạn thì chưa chắc."
    assert wrap_lines(text, max_chars=42) == "Trên máy mình chạy ngon lành,\nnhưng máy bạn thì chưa chắc."
    assert wrap_lines("Xin chào các bạn.", max_chars=42) == "Xin chào các bạn."


def test_short_sentence_is_left_alone():
    assert split_cue(1.0, 3.0, "Xin chào các bạn.") == [(1.0, 3.0, "Xin chào các bạn.")]


def test_short_span_never_makes_flashing_cues():
    cues = split_cue(10.0, 11.5, LONG_VI, max_chars=42, max_lines=2, min_dur=1.2)
    assert len(cues) == 1
    assert _flat(cues[0][2]) == LONG_VI


def test_cue_boundaries_follow_speech_not_trailing_silence():
    cues = split_cue(0.0, 10.0, LONG_VI, max_chars=42, max_lines=2, min_dur=0.5, speech_end=6.0)
    assert all(e <= 6.0 + 1e-6 for _, e, _ in cues[:-1])
    assert cues[-1][1] == 10.0


def test_bilingual_split_keeps_both_languages_aligned():
    cues = split_bilingual_cue(121.16, 133.99, LONG_VI, LONG_EN, max_chars=42, lines_per_lang=1, min_dur=1.2)
    assert len(cues) >= 4
    assert " ".join(_flat(vi) for _, _, vi, _ in cues) == LONG_VI
    assert " ".join(_flat(en) for _, _, _, en in cues) == LONG_EN
    assert all(vi and en for _, _, vi, en in cues)
    assert all(len(line) <= 42 for _, _, vi, en in cues for line in (vi + "\n" + en).split("\n"))
    assert all(a[1] == b[0] for a, b in zip(cues, cues[1:]))


def _srt_cues(path):
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip())
    return [b.split("\n")[2:] for b in blocks if b.strip()]


def test_write_subtitle_files_splits_vi_bilingual_and_en(tmp_path):
    timeline = [
        {"id": 1, "start": 0.0, "duration": 11.0, "orig_end": 12.5, "file": "tts/0001.wav"},
        {"id": 2, "start": 13.0, "duration": 1.5, "orig_end": 14.8, "file": "tts/0002.wav"},
    ]
    rows = {
        1: {"id": 1, "start": 0.0, "end": 12.5, "vi": LONG_VI, "en": LONG_EN},
        2: {"id": 2, "start": 13.0, "end": 14.8, "vi": "Xin chào các bạn.", "en": "Hello everyone."},
    }
    subs = subtitle_entries(timeline, rows, {})
    write_subtitle_files(tmp_path, subs, rows, {"subtitle_max_chars": 42, "subtitle_max_lines": 2,
                                               "subtitle_min_duration": 1.2})
    vi = _srt_cues(tmp_path / "vi.srt")
    bi = _srt_cues(tmp_path / "song_ngu.srt")
    en = _srt_cues(tmp_path / "en.srt")
    assert len(vi) > 2 and len(bi) > 2 and len(en) > 2
    for cues, max_lines in ((vi, 2), (en, 2), (bi, 2)):
        assert all(len(c) <= max_lines for c in cues)
        assert all(len(line) <= 42 for c in cues for line in c)
    assert vi[-1] == ["Xin chào các bạn."]
    assert bi[-1] == ["Xin chào các bạn.", "Hello everyone."]
