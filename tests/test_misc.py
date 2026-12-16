import numpy as np

from dub.mix import subtitle_entries
from dub.subtitles import srt_time, write_srt
from dub.tts import cer, effective_text, text_hash
from dub.utils import trim_silence


def test_srt(tmp_path):
    assert srt_time(3725.5) == "01:02:05,500"
    write_srt(tmp_path / "a.srt", [(0, 1.2, "Xin chào"), (2, 2.1, ""), (3, 4, "Hai\ndòng")])
    text = (tmp_path / "a.srt").read_text(encoding="utf-8")
    assert text.startswith("1\n00:00:00,000 --> 00:00:01,200\nXin chào\n")
    assert "2\n00:00:03,000 --> 00:00:04,000\nHai\ndòng" in text


def test_trim_silence():
    sr = 1000
    audio = np.concatenate([np.zeros(500), 0.5 * np.ones(300), np.zeros(700)]).astype(np.float32)
    out = trim_silence(audio, sr, pad=0.0)
    assert 290 <= out.size <= 320


def test_cer():
    assert cer("xin chào các bạn", "Xin chào các bạn.") == 0
    assert 0 < cer("xin chào các bạn", "xin chào") < 1


def test_effective_text_uses_short_only_when_current():
    row = {"id": 1, "vi": "Một câu rất dài"}
    short = {"1": {"src": text_hash("Một câu rất dài"), "vi": "Câu ngắn"}}
    assert effective_text(row, short) == "Câu ngắn"
    row2 = {"id": 1, "vi": "Câu đã sửa tay"}
    assert effective_text(row2, short) == "Câu đã sửa tay"


def test_subtitle_entries_no_overlap():
    timeline = [
        {"id": 1, "start": 0.0, "duration": 1.0, "orig_end": 3.0, "file": "a"},
        {"id": 2, "start": 2.0, "duration": 1.5, "orig_end": 3.2, "file": "b"},
    ]
    rows = {1: {"vi": "một", "en": "one"}, 2: {"vi": "hai", "en": "two"}}
    subs = subtitle_entries(timeline, rows, {})
    assert subs[0][1] <= subs[1][0]
    assert subs[1][1] >= 3.2
