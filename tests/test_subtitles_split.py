import itertools
import re

import pytest

from dub import cli, subtitles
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
    assert all(a[1] == b[0] for a, b in itertools.pairwise(cues))  # nối liền, không chồng, không hở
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


@pytest.mark.parametrize("text, width, phrase", [
    ("Số tin tuyển dụng ngành phần mềm vẫn ít hơn trên 1 phần 4.", 42, "phần mềm"),
    ("Và chúng ta không nên chờ thị trường quay lại như trước.", 42, "thị trường"),
    ("Mình cũng sẽ thôi sưu tầm danh sách những prompt thần kỳ.", 42, "danh sách"),
    ("Tại thành phố Hà Nội có nhiều hồ.", 22, "Hà Nội"),
    ("Tệp dữ liệu này nặng 1,5 GB sau khi nén và tải về.", 31, "1,5 GB"),
    ("Tỷ lệ đã giảm 1 phần 4 ngay trong năm nay.", 25, "1 phần 4"),
    ("It needs 500 MB of free storage.", 19, "500 MB"),
])
def test_natural_breaks_for_lines_and_cues(text, width, phrase):
    lines = wrap_lines(text, width).splitlines()
    cues = split_cue(0, 6, text, max_chars=width, max_lines=1)
    for chunks in (lines, [t for _, _, t in cues]):
        assert len(chunks) == 2 and " ".join(chunks) == text
        assert all(len(t) <= width for t in chunks)
        assert any(phrase in t for t in chunks)


def test_bilingual_cues_keep_compounds_and_aligned_times():
    vi = "Số tin tuyển dụng ngành phần mềm vẫn ít hơn trên 1 phần 4."
    en = "Software job postings are still down by more than a quarter."
    cues = split_bilingual_cue(1, 5, vi, en)
    assert len(cues) == 2
    assert any("phần mềm" in v for _, _, v, _ in cues)
    assert " ".join(v for _, _, v, _ in cues) == vi
    assert " ".join(e for _, _, _, e in cues) == en
    assert cues[0][1] == cues[1][0]


@pytest.mark.parametrize("text,phrase", [
    ("Khu này có cửa hàng bán đồ ăn.", "cửa hàng"),
    ("Phần hỗ trợ khách hàng đang hoạt động.", "khách hàng"),
    ("Hãy kiểm tra môi trường làm việc mới.", "môi trường"),
    ("Thử thuật toán hill climbing xem nhé.", "hill climbing"),
])
def test_keep_compounds_across_lines_and_frames(text, phrase):
    lines = wrap_lines(text, max_chars=26).splitlines()
    frames = split_bilingual_cue(0, 4, text, "Here is a short example.", max_chars=26)
    for parts in (lines, [v for _, _, v, _ in frames]):
        assert " ".join(parts) == text
        assert any(phrase in part for part in parts)
        assert all(len(part) <= 26 for part in parts)


def _rates(cues):
    return [1000 * max(len(" ".join(t.split())) for t in (v, e)) / (round(b*1000) - round(a*1000))
            for a, b, v, e in cues]


def test_technical_phrase_is_kept_in_both_languages():
    vi = "Mình sẽ nhờ nhóm chạy hill climbing để tìm kết quả mới."
    en = "We will ask the team to run hill climbing to get a new result."
    cues = split_bilingual_cue(0, 3.6, vi, en)
    for column, text in ((2, vi), (3, en)):
        assert " ".join(c[column] for c in cues) == text
        assert any("hill climbing" in c[column] for c in cues)
    assert max(_rates(cues)) <= 20


def test_bilingual_boundary_honors_each_language_at_the_millisecond():
    # Chỉ có một mốc khả thi để cả hai tiếng đều đọc kịp. Hai dòng dài nằm ở hai khung khác nhau.
    vi, en = "a"*8 + " " + "b"*32, "x"*33 + " " + "y"*8
    for first, second in ((vi, en), (en, vi)):
        cues = split_bilingual_cue(4.123, 7.373, first, second, max_chars=35)
        assert [(a, b) for a, b, _, _ in cues] == [(4.123, 5.773), (5.773, 7.373)]
        assert _rates(cues) == [20, 20]


def test_repartition_only_when_timing_alone_is_insufficient():
    vi = "Tiếp theo bạn hãy nhấn nút cài đặt ở phía dưới."
    en = "Open the settings on the main screen, then click install."
    roomy = split_bilingual_cue(0, 3.6, vi, en)
    assert roomy[0][3].endswith("screen,") and max(_rates(roomy)) <= 20
    # 37 ký tự của vế Anh đầu và 24 của vế Việt sau sẽ cần 3,05 giây.
    tight = split_bilingual_cue(0, 3, vi, en)
    assert len(tight) == 2 and max(_rates(tight)) <= 20
    assert " ".join(v for _, _, v, _ in tight) == vi
    assert " ".join(e for _, _, _, e in tight) == en
    assert any("cài đặt" in v for _, _, v, _ in tight)


def test_both_breaks_can_move_together_when_neither_can_move_alone():
    # Cách ngắt riêng cho ra 30/36 và 31/30 ký tự, thiếu 10 ms. Đổi cả hai
    # ranh giới giữ được “mô phỏng” và cho hai dòng dài nằm ở cùng khung.
    vi = "a"*26 + " bbb mô phỏng " + "c"*27
    en = "x"*22 + " " + "y"*8 + " " + "z"*30
    cues = split_bilingual_cue(0, 3.34, vi, en)
    assert len(cues) == 2 and max(_rates(cues)) <= 20
    assert "mô phỏng" in cues[1][2]
    assert " ".join(v for _, _, v, _ in cues) == vi
    assert " ".join(e for _, _, _, e in cues) == en


def test_impossible_reading_rate_reduces_peak_without_creating_another_fast_frame():
    vi, en = "a"*14 + " " + "b"*28, "x"*36 + " " + "y"*9
    cues = split_bilingual_cue(0, 2.8, vi, en, max_chars=36)
    first, last = _rates(cues)
    assert 20 < first < 30 and last <= 20
    assert cues[0][0] == 0 and cues[-1][1] == 2.8 and cues[0][1] == cues[1][0]


def test_bilingual_breaks_never_consume_trailing_silence_or_make_a_flash():
    vi, en = "a"*8 + " " + "b"*32, "x"*33 + " " + "y"*8
    cues = split_bilingual_cue(0, 7, vi, en, max_chars=35, speech_end=2.4)
    assert [(a, b) for a, b, _, _ in cues] == [(0, 1.2), (1.2, 7)]
    assert len(split_bilingual_cue(0, 7, vi, en, max_chars=35, speech_end=2.399)) == 1
    # Giữ phần cuối đến hết mốc hiển thị khi còn lặng sau giọng.
    cues = split_bilingual_cue(0, 7, vi, en, max_chars=35, speech_end=2.9)
    assert 1.65 <= cues[0][1] <= 1.7 and max(_rates(cues)) <= 20
    assert cues[-1][1] == 7


def test_half_millisecond_start_leaves_exact_minimum_for_every_frame():
    # Làm tròn giây và mili giây riêng rẽ từng làm khung đầu thiếu 1 ms.
    vi = " ".join(c*n for c, n in zip("abcd", [23, 21, 28, 48]))
    en = " ".join(c*n for c, n in zip("abcd", [6, 42, 17, 34]))
    stop = 216.7455
    cues = split_bilingual_cue(210.7455, stop + 0.2, vi, en, 48, min_dur=1.5, speech_end=stop)
    assert [round(a*1000) for a, *_ in cues] == [210746, 212246, 213746, 215246]
    assert (cues[0][0], cues[-1][1]) == (210.7455, stop + 0.2)


def test_single_language_and_missing_translation_use_the_same_millisecond_grid():
    text = " ".join("a"*40 for _ in range(4))
    mono = split_cue(210.7455, 216.7455, text, 48, 1, 1.5)
    fallback = split_bilingual_cue(210.7455, 216.7455, text, "", 48, 1, 1.5)
    assert len(mono) == len(fallback) == 4
    assert [f[:3] for f in fallback] == mono
    assert all(round(b*1000) - round(a*1000) == 1500 for a, b, _ in mono)


def test_repartition_avoids_leaving_articles_at_the_end_of_a_frame():
    vi = "Chào các bạn, chúng ta cùng bắt đầu học Docker nhé."
    en = "Hi, class, and welcome to your very first Docker workshop."
    cues = split_bilingual_cue(0, 3.08, vi, en)
    assert not any(e.endswith((" your", " the", " a", " to")) for _, _, _, e in cues[:-1])


def test_astronomy_terms_when_three_bilingual_cues_are_too_tight():
    vi = ("Nhờ vệ tinh Swift của NASA, các nhà thiên văn phát hiện một hố đen liên tục nuốt "
          "từng phần của một ngôi sao giống Mặt Trời.")
    en = "Astronomers spotted a black hole repeatedly munching on a Sun-like star thanks to NASA's SWIFT satellite."
    cues = split_bilingual_cue(0, 7.28, vi, en)
    assert all(e - s >= 1.2 and max(len(v), len(t)) <= 42 for s, e, v, t in cues)
    assert " ".join(c[3] for c in cues) == en
    for chunks in ([c[2] for c in cues], [line for _, _, v in split_cue(0, 7.28, vi) for line in v.splitlines()]):
        assert " ".join(chunks) == vi
        for phrase in ("nhà thiên văn", "hố đen", "ngôi sao"):
            assert any(phrase in chunk for chunk in chunks)
    assert len(split_bilingual_cue(0, 7.28, vi, en, speech_end=3.7)) == 3


def test_phrase_and_short_bilingual_overflow_keep_text_and_times(tmp_path):
    vi = "Mà các bạn biết điều gì thú vị ở mấy chú voi này không?"
    en = "The cool thing about these guys is that they have really, really, really long trunks."
    for _, _, text in split_cue(4.82, 8.035, vi):
        assert "thú vị" in text
    cues = split_bilingual_cue(4.82, 12.34, vi + " Chúng có những cái vòi dài, rất, rất dài luôn ấy.", en)
    assert any("thú vị" in v for _, _, v, _ in cues)
    vi, en = "Rồi, giờ mình đang đứng trước mấy chú voi.", "All right, so here we are, in front of the elephants."
    subs = [(1.2, 3.4, vi, en, 3.4)]
    rows = {1: {"start": 1.2, "end": 3.4, "en": en}}
    write_subtitle_files(tmp_path, subs, rows, {"subtitle_wrap_bilingual_overflow": True})
    block = (tmp_path / "song_ngu.srt").read_text(encoding="utf8").splitlines()
    assert block[1] == "00:00:01,200 --> 00:00:03,400"
    assert " ".join(block[2:]) == vi + " " + en
    assert max(map(len, block[2:])) <= 42
    assert split_bilingual_cue(1.2, 3.4, vi, en) == [(1.2, 3.4, vi, en)]


def test_short_window_limits_lines_without_losing_text_or_extending_time(tmp_path):
    text = "Một hai ba bốn năm sáu bảy tám chín mười."
    [(s, e, block)] = split_cue(2, 3, text, max_chars=10)
    assert (s, e) == (2, 3) and len(block.splitlines()) == 2 and _flat(block) == text
    assert split_bilingual_cue(2, 3, text, "One.", max_chars=10) == [(2, 3, text, "One.")]
    subtitles.write_srt(tmp_path / "a.srt", [(0, 0.15, "Ừ."), (0.15, 1, "Đúng rồi.")])
    assert "00:00:00,000 --> 00:00:00,150" in (tmp_path / "a.srt").read_text(encoding="utf-8")


def test_unbalanced_phrase_does_not_force_a_single_overlong_cue():
    cues = split_cue(0, 2.4, "Đây là ví dụ, còn đây là câu khá dài.", max_chars=25, max_lines=1)
    assert cues == [(0, 1.2, "Đây là ví dụ,"), (1.2, 2.4, "còn đây là câu khá dài.")]


def test_long_indivisible_word_does_not_force_other_words_onto_separate_lines():
    text = "Xin chào ABCDEFGHIJKLMNOP kết thúc"
    assert wrap_lines(text, 10) == "Xin chào\nABCDEFGHIJKLMNOP\nkết thúc"


def test_layout_version_only_invalidates_mix(tmp_path, monkeypatch):
    cfg = cli.read_config(cli.ROOT / "config.yaml")

    def stamps():
        stages = cli.build_stages("demo", tmp_path, cfg)
        mix = next(s for s in stages if s.name == "mix")
        assert {p.name for p in mix.outputs if p.suffix == ".srt"} == {"vi.srt", "song_ngu.srt", "en.srt"}
        return {s.name: cli._stamp(s, tmp_path) for s in stages}

    before = stamps()
    monkeypatch.setattr(subtitles, "LAYOUT_VERSION", subtitles.LAYOUT_VERSION + 1)
    after = stamps()
    assert [name for name in after if after[name] != before[name]] == ["mix"]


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
    assert all(a[1] == b[0] for a, b in itertools.pairwise(cues))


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
