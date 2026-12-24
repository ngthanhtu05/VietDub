"""Ngắt theo ý, nối ngữ điệu và rà giọng độc lập với QC."""
from copy import deepcopy

import numpy as np
import pytest

from dub import align, cli, prosody, rhythm, timeline, tts, vad, voice_review
from dub.utils import read_json, read_wav, write_json, write_wav


@pytest.mark.parametrize("text,mark", [
    ("Nếu bạn đã cài phiên bản mới thì chỉ cần mở lại ứng dụng để thử.", "mới, thì"),
    ("Hãy lưu bản này trên máy trước khi thoát bởi vì dữ liệu vẫn chưa đồng bộ.", "thoát, bởi vì"),
    ("Bạn có thể thay đổi từng câu chứ không phải dựng lại toàn bộ video.", "câu, chứ"),
    ("Cấu hình này không chỉ giúp giảm độ trễ mà còn giữ được chất lượng ban đầu.", "trễ, mà còn"),
    ("Điều quan trọng nhất là chúng ta phải giữ đúng mọi điều kiện trong hợp đồng.", "là, chúng"),
    ("Bạn có thể chạy lệnh này trên máy và bạn sẽ thấy kết quả sau vài giây.", "máy, và"),
])
def test_pauses_keep_words_and_punctuation(text, mark):
    out, notes = rhythm.phrasing(text, 7)
    assert mark in out and notes
    assert out.replace(",", "") == text
    assert rhythm.phrasing(out, 7)[0] == out


@pytest.mark.parametrize("text", [
    "Bạn có thể thử thay đổi cấu hình, nhưng nhớ kiểm tra cả hai thông số trước khi chạy.",
    "Chúng ta cần hiểu vì sao các câu tiếng Việt lại có thể được đọc như vậy.",
    "Bạn phải nhập đúng chuỗi “một hai ba bốn năm nhưng không được viết bằng số” vào đây.",
    "Phiên bản Node.js 20.1 hỗ trợ Docker Compose trên Windows 11 với 1,234 GB bộ nhớ.",
    "Câu ngắn nhưng đủ ý.",
    "Lệnh chạy trên máy có tên Nguyễn Văn An với 5–10% tài nguyên của hệ thống.",
    "Cần tìm hiểu xem lý do vì sao máy không hoạt động chính xác như mong muốn.",
])
def test_no_mechanical_pauses(text):
    assert rhythm.phrasing(text, 8) == (text, [])


@pytest.mark.parametrize("text", [
    "Lúc này mình muốn nhắc các bạn một điều quan trọng là luôn kiểm tra dữ liệu trước khi lưu.",
    "Mình muốn các bạn chú ý đến một điểm mấu chốt là tốc độ xử lý của máy.",
    "Chúng ta cần làm rõ ý nghĩa là gì trước khi dịch câu này sang tiếng Việt.",
    "Đây là một trong những lý do đó là lựa chọn tốt nhất cho người mới bắt đầu.",
    "Khi bắt đầu học tiếng Anh các bạn sẽ gặp thì hiện tại đơn trong rất nhiều ví dụ thực tế.",
    "Khi mình giải thích về cách dùng thì quá khứ đơn bạn nên xem ví dụ dưới đây.",
    "Từ vựng ở đây bao gồm cả từ nhưng và các liên từ thường gặp trong câu.",
    "Trong trường hợp này chúng ta phải làm việc với điều kiện là một đối tượng trong JavaScript.",
])
def test_protected_phrases(text):
    assert rhythm.phrasing(text, 8) == (text, [])


def test_valid_clause_after_protected_phrase():
    text = "Phải làm rõ ý nghĩa của từng từ nhưng bạn vẫn cần đọc cả câu để hiểu."
    assert rhythm.phrasing(text, 6)[0] == text.replace(" nhưng", ", nhưng")


def test_vad_uses_active_budget_without_moving_original_frames(tmp_path):
    row = {"id": 1, "start": 0., "end": 3.5, "vi": "Nếu bạn đang làm việc trên máy thì hãy lưu lại tất cả thay đổi."}
    cfg = {"natural_reading": True}
    assert "máy, thì" in tts.speech_input(row, {}, cfg)
    write_json(tmp_path / "vad.json", {"speech_segments": [{"start": 0., "end": 1.}, {"start": 2., "end": 3.5}]})
    prepared, = vad.with_pauses(tmp_path, [row])
    assert rhythm.reading_time(prepared) == 2.5
    assert tts.reading_plan(prepared, {}, cfg) == (row["vi"], [])
    assert "source_break_ms" not in row and row["end"] == 3.5


def test_tight_slot_and_shortened_text():
    vi = "Nếu có đủ thời gian để chuẩn bị thì mọi chuyện sẽ trở nên dễ dàng hơn."
    assert rhythm.phrasing(vi, 2.8) == (vi, [])
    row = {"id": 12, "vi": "Lời gốc.", "start": 0, "end": 6}
    short = {"12": {"src": tts.text_hash(row["vi"]), "vi": vi}}
    assert tts.speech_input(row, short) == vi
    assert "bị, thì" in tts.speech_input(row, short, {"natural_reading": True})
    assert tts.effective_text(row, short) == vi


def test_no_new_pause_with_multiple_breaks_or_long_numbers():
    already = "À, nếu bạn muốn xem ngay trọn bộ khóa học mà không bị quảng cáo làm gián đoạn, bạn hoàn toàn có thể."
    assert rhythm.phrasing(already, 5.1) == (already, [])
    dense = "Nếu bạn nhập mã 0000000000012345 vào đây thì có thể dùng công cụ này."
    assert rhythm.phrasing(dense, 4) == (dense, [])


def test_two_pauses_for_distinct_clauses():
    text = ("Nếu bạn muốn chạy nhiều ứng dụng khác nhau trên cùng một máy tính "
            "mà không gặp vấn đề về môi trường thì Docker là một giải pháp rất hữu ích.")
    out, notes = rhythm.phrasing(text, 8)
    assert "máy tính, mà không" in out and "môi trường, thì Docker" in out
    assert len(notes) == 2 and out.replace(",", "") == text


def _passage():
    rows = [{"id": i, "start": j*3, "end": j*3+2.8, "vi": "Đây là một ý,"} for j, i in enumerate([8, 2, 12])]
    segments = {str(i): {"tts_temperature": t, "delivery": "continuation", "target_pitch_st": 1., "target_energy_db": 1.}
                for i, t in [(8, .80), (2, .65), (12, .69)]}
    return rows, segments


def test_flow_is_bounded_ordered_and_not_recursive():
    rows, seg = _passage()
    other = deepcopy(seg)
    other["8"]["tts_temperature"] = .55
    rhythm.connect(rows, seg)
    rhythm.connect(rows, other)
    assert seg["8"]["flow_next"] == 2 and seg["2"]["flow_next"] == 12
    assert seg["8"]["tts_temperature"] == .77 and seg["2"]["tts_temperature"] == .68
    assert seg["12"] == other["12"]
    assert all(v["target_energy_db"] == v["target_pitch_st"] == 1 for v in seg.values())


def test_adjacent_explanations_without_link_do_not_change_temperature():
    rows, seg = _passage()
    for r in rows:
        r.update(vi="Một câu hoàn chỉnh.", pause_type="sentence")
        seg[str(r["id"])]["delivery"] = "explain"
    before = deepcopy(seg)
    rhythm.connect(rows, seg)
    assert seg == before


@pytest.mark.parametrize("base", [0, 5, 10, 100, 200, 1000])
def test_gap_rounds_to_ms_in_both_connectors(base):
    left = {"id": 1, "end": base, "vi": "Nếu vậy,"}
    right = {"id": 2, "start": base+.45, "vi": "mình đi nhé."}
    seg = {"1": {"delivery": "continuation", "tts_temperature": .8, "target_energy_db": 1., "target_pitch_st": 1.},
           "2": {"delivery": "neutral", "tts_temperature": .65, "target_energy_db": -1., "target_pitch_st": -1.}}
    for gap, expected in [(.449, True), (.45, True), (.451, False)]:
        right["start"] = base + gap
        data = deepcopy(seg)
        prosody._smooth_continuations([left,right], data, .25)
        rhythm.connect([left,right], data)
        assert ("flow_next" in data["1"]) == expected
        assert ("linked_to_next" in data["1"]) == expected


def test_no_badge_on_rounding_or_changes_caused_only_by_another_pair():
    rows, seg = _passage()
    seg["2"]["tts_temperature"] = .79
    rhythm.connect(rows, seg)
    assert "flow_next" not in seg["8"] and "flow_previous" not in seg["2"]
    assert seg["2"]["flow_next"] == 12
    for s in seg.values():
        s["tts_temperature"] = .68
    rhythm.connect(rows, seg)
    assert all("flow_next" not in s and "flow_previous" not in s for s in seg.values())


def test_voice_edges_break_flow_and_refresh_cached_features(tmp_path, monkeypatch):
    rows = [{"id": 1, "start": 0, "end": 4, "vi": "Nếu bạn muốn,"},
            {"id": 2, "start": 4.1, "end": 7, "vi": "mình sẽ thử lại."}]
    write_wav(tmp_path/"audio.wav", np.r_[np.ones(64000)*.6, np.ones(48000)*.02], 16000)
    initial = prosody.analyze_video_prosody(tmp_path, rows, natural_reading=True)
    assert initial["segments"]["1"]["flow_next"] == 2
    monkeypatch.setattr(prosody, "read_wav", lambda *a: pytest.fail("Đo lại sóng khi chỉ đổi VAD"))
    for end, start in [(2.8,4.1),(4,4.6),(3.8,4.3)]:
        write_json(tmp_path/"vad.json", {"speech_segments": [{"start":0,"end":end}, {"start":start,"end":7}]})
        measured = vad.with_pauses(tmp_path, rows)
        data = prosody.analyze_video_prosody(tmp_path, measured, natural_reading=True)
        assert not rhythm.same_passage(*measured)
        assert "flow_next" not in data["segments"]["1"]
        assert "linked_to_next" not in data["segments"]["1"]


@pytest.mark.parametrize("change", ["anchor", "speaker", "pause", "gap", "question", "delivery"])
def test_flow_stops_at_boundaries(change):
    rows, seg = _passage()
    if change == "anchor":
        rows[1]["anchor"] = True
    elif change == "speaker":
        rows[1]["speaker"] = "other"
    elif change == "pause":
        rows[0]["pause_type"] = "topic_shift"
    elif change == "gap":
        rows[0]["end"] = 1
    elif change == "question":
        rows[1]["vi"] = "Thật không?"
    else:
        seg["2"]["delivery"] = "emphatic"
    rhythm.connect(rows, seg)
    assert seg["8"]["tts_temperature"] == .8 and "flow_next" not in seg["8"]


def test_prosody_cache_and_prediction_share_flow(tmp_path, monkeypatch):
    rows, _ = _passage()
    write_wav(tmp_path / "audio.wav", np.concatenate([np.ones(48000*3)*v for v in (.5, .04, .15)]), 48000)
    pr = {"enabled": True}
    base = prosody.analyze_video_prosody(tmp_path, rows, pr)
    assert "flow_next" not in base["segments"]["8"]
    monkeypatch.setattr(prosody, "read_wav", lambda *a: pytest.fail("Không đo lại WAV"))
    predicted = tts.prosody_segments(tmp_path, rows, {}, {"natural_reading": True}, pr, save=False, cached_only=True)
    assert read_json(tmp_path / "prosody.json") == base
    result = prosody.analyze_video_prosody(tmp_path, rows, pr, natural_reading=True)
    assert result["segments"] == predicted and predicted["8"]["flow_next"] == 2
    assert predicted["8"]["tts_temperature"] != base["segments"]["8"]["tts_temperature"]
    assert prosody.analyze_video_prosody(tmp_path, rows, pr) == base


def test_voice_metrics_and_reference_pause(tmp_path):
    sr = 16000
    tone = .15 * np.sin(2*np.pi*180*np.arange(sr*2)/sr)
    audio = np.concatenate([tone, np.zeros(int(.85*sr)), tone])
    write_wav(tmp_path / "tts/0001.wav", audio, sr)
    tl = [{"id": 1, "start": 0, "file": "tts/0001.wav"}]
    rows = [{"id": 1, "start": 0, "end": 5}]
    data = voice_review.review(tmp_path, tl, rows, {"1":{"syllables": 20}})
    m = data["by_id"]["1"]
    assert data["ids"] == [1] and m["pitch_hz"] == pytest.approx(180, abs=1)
    assert any("Cao độ" in msg for msg in m["issues"])
    assert any("Nghỉ giữa" in msg for msg in m["issues"])
    assert any("Âm cuối" in msg for msg in m["issues"])
    rows[0].update(source_break_ms=800, source_breaks=[[2., 2.8]])
    data = voice_review.review(tmp_path, tl, rows, {})
    assert not any("Nghỉ giữa" in msg for msg in data["by_id"]["1"]["issues"])


def test_review_only_credits_actual_intersection_in_video_time():
    m = {"pauses":[{"start_ms": 1000,"end_ms": 1800,"breath": False},
                   {"start_ms": 3000,"end_ms": 4000,"breath": False}], "issues":[]}
    row = {"source_break_ms":700, "source_breaks":[(11.,11.7)]}
    item = {"start": 10, "orig_start": 9.4, "internal_pause_ms": 400, "inserted_ms": [[1300,1600],[3150,3250]]}
    voice_review._review_pauses(m,item,row)
    assert [(p["covered_ms"],p["excess_ms"]) for p in m["pauses"]] == [(700,100),(100,900)]
    assert len(m["issues"]) == 1 and "00:13.000" in m["issues"][0]


def test_vad_at_another_time_cannot_hide_hesitation(tmp_path):
    sr = 16000
    wave = np.sin(2*np.pi*150*np.arange(6*sr)/sr)*.1
    wave[3*sr:4*sr] = 0
    write_wav(tmp_path/"tts/0001.wav", wave, sr)
    for t, expect in [(1.,True), (3.,False)]:
        row = {"id": 1,"start": 0,"end": 6,"source_break_ms": 700,"source_breaks": [[t,t+.7]]}
        tl = [{"id": 1,"start": 0,"file": "tts/0001.wav"}]
        review = voice_review.review(tmp_path,tl,[row],{})
        assert any("Nghỉ giữa" in s for s in review["by_id"]["1"]["issues"]) == expect


def test_exact_inserted_pause_positions_include_earlier_padding(tmp_path):
    sr = 16000
    tone = np.sin(2*np.pi*180*np.arange(sr)/sr)*.1
    wav = np.r_[tone,np.zeros(2500),tone,np.zeros(2200),tone]
    src, dst = tmp_path/"raw.wav", tmp_path/"fit.wav"
    write_wav(src, wav, sr)
    pads = []
    added = align.extend_internal_pauses(src,dst,.44,text="Một, hai, ba.",inserted_ms=pads)
    fitted, _ = read_wav(dst)
    assert len(pads) == 2 and sum(b-a for a,b in pads) == pytest.approx(added*1000, abs=2)
    assert pads[1][0] > 2156 + (pads[0][1]-pads[0][0]) - 1
    assert all(np.max(abs(fitted[(a+1)*16:(b-1)*16])) == 0 for a,b in pads)


def test_soft_breath_and_double_stop_distinguished_from_short_fricatives():
    sr = 16000
    rng = np.random.default_rng(412)
    vowel = .2*np.sin(2*np.pi*170*np.arange(sr)/sr)
    breath = rng.normal(0,.003,2400)
    for insert, expected in [(breath,True), (breath[:480],False), (np.zeros(2400),False),
                             (vowel[:2400]*.04,False)]:
        wave = np.r_[vowel,np.zeros(3200),insert,np.zeros(3200),vowel]
        m = voice_review.measure(wave,sr,{}, {}, {})
        voice_review._review_pauses(m,{"start":0},{})
        assert any("lấy hơi" in i for i in m["issues"]) == expected
    m = voice_review.measure(np.r_[vowel,np.zeros(6400),vowel[:2500],np.zeros(6400),vowel], sr,{}, {}, {})
    voice_review._review_pauses(m,{"start":0},{})
    assert any("ngập ngừng" in msg for msg in m["issues"])


def test_quiet_breath_after_a_word_needs_a_clear_trailing_drop():
    # Nền nhẹ ở đuôi chữ, tiếng gió 160 ms, sau đó có hoặc không có khoảng yên.
    db = np.r_[np.full(16, -61.), np.full(16, -55.), np.full(18, -72.)]
    air = db > -59
    crossings = air * 4600
    assert voice_review._possible_breath(db, air, db <= -32, crossings)
    assert not voice_review._possible_breath(db, air, db <= -32, air * 1850)
    db[32:] = -60.
    assert not voice_review._possible_breath(db, air, db <= -32, crossings)


def test_short_voice_edges_and_multiple_small_gaps(tmp_path):
    write_json(tmp_path / "vad.json", {"speech_segments": [
        {"start": 0, "end": .7}, {"start": 1.2, "end": 1.9},
        {"start": 2, "end": 3}, {"start": 3.2, "end": 4}, {"start": 4.2, "end": 5}]})
    left, right, longer = vad.with_pauses(tmp_path, [
        {"id": 1, "start": 0, "end": 1}, {"id": 2, "start": 1.1, "end": 1.9}, {"id": 3, "start": 2, "end": 5}])
    assert not rhythm.same_passage(left, right)
    assert rhythm.reading_time(longer) == 2.6
    assert vad.speech_slot(longer) == 3


def test_voice_jump_does_not_cross_scene(tmp_path):
    rows, _ = _passage()
    tl = []
    for j, row in enumerate(rows):
        name = f"tts/{row['id']:04d}.wav"
        tone = np.sin(2*np.pi*(190 if j == 1 else 130)*np.arange(48000)/16000)*.1
        tone[-1200:] = 0
        write_wav(tmp_path / name, tone, 16000)
        tl.append({"id": row["id"], "start": row["start"], "file": name, "is_anchor": j==2})
    data = voice_review.review(tmp_path, tl, rows, {"8":{"syllables": 9}, "2":{"syllables": 18}})
    assert data["ids"] == [2]
    assert len(data["by_id"]["2"]["issues"]) == 2


def test_old_config_and_explicit_false_reuse_stamps(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("tts: {}", encoding="utf8")
    old = cli.load_config(path, None)
    path.write_text("tts: {natural_reading: false}", encoding="utf8")
    cfg = cli.load_config(path, None)
    assert old == cfg
    cli.apply_project_config(cfg, tmp_path, overrides={"natural_reading": True}, persist=False)
    assert cli._tts_fingerprint(old) != cli._tts_fingerprint(cfg)
    assert not (tmp_path / "project.json").exists()
    cli.apply_project_config(cfg, tmp_path, overrides={"natural_reading": False}, persist=False)
    assert cli._tts_fingerprint(old) == cli._tts_fingerprint(cfg)


@pytest.mark.parametrize("change", [{"delivery": "question"}, {"delivery": "emphatic"},
                                    {"vi": "Đúng không?"}, {"emphasis": "phần này"}])
def test_preserve_question_or_manual_focus(change):
    left = {"id": 1, "end": 2., "vi": "Mở ứng dụng,"}
    right = {"id": 2, "start": 2.1, "vi": "rồi xem phần này."} | change
    segments = {"1": {"delivery": "continuation", "target_pitch_st": -1., "target_energy_db": -2.},
                "2": {"delivery": right.get("delivery", "neutral"), "target_pitch_st": 1., "target_energy_db": 2.}}
    before = deepcopy(segments)
    prosody._smooth_continuations([left, right], segments, .25)
    assert segments == before


def test_balance_after_dsp_keeps_fixed_starts_and_source_pause():
    rows = [{"id": i, "start": i*4., "end": i*4.+3.8, "vi": "Một câu."} for i in range(3)]
    cfg = {"dynamic_timeline": True, "smart_pause": True}
    tl = [{"id": i, "start": r["start"], "orig_start": r["start"], "orig_end": r["end"], "file": "v.wav",
           "duration": d, "borrowed_sec": 0., "is_anchor": i != 1, "notes": []}
          for i, (r, d) in enumerate(zip(rows, (3.7, 3., 3.7)))]
    rows[1].update(pause_type="topic_shift", pause_after=.68)
    rows[2]["source_head_ms"] = 480
    for patch, scenes in [({"smart_pause": False}, []), ({"dynamic_timeline": False}, []),
                          ({"max_borrow_sec": 0.}, []), ({}, [4.1])]:
        copy = deepcopy(tl)
        timeline.balance_pauses(copy, rows, cfg | patch, scenes)
        assert copy == tl
    timeline.balance_pauses(tl, rows, cfg, [])
    assert [t["start"] for t in tl] == [0., 4.16, 8.]
    assert tl[1]["borrowed_sec"] == tl[1]["drift"] == .16
    assert tl[2]["start"] - tl[1]["start"] - tl[1]["duration"] >= .68


def test_balance_break_before_next_sentence():
    rows = [{"id": 1, "start": 0., "end": 4.8, "vi": "Đầu đoạn.", "source_break_ms": 624},
            {"id": 2, "start": 4.96, "end": 10.5, "vi": "Câu sau."},
            {"id": 3, "start": 10.92, "end": 14., "vi": "Cuối đoạn."}]
    cfg = {"dynamic_timeline": True, "smart_pause": True, "max_borrow_sec": .2}
    placed = timeline.dynamic_place(rows, {1: 3.56, 2: 5.66, 3: 3.}, 14., cfg)
    assert placed[0]["speed"] == .9
    tl = [dict(t, orig_start=r["start"], orig_end=r["end"], duration=t["end"]-t["start"], file="v.wav")
          for r, t in zip(rows, placed)]
    timeline.balance_pauses(tl, rows, cfg, [])
    assert tl[0]["start"] == 0
    assert -.2 <= tl[1]["borrowed_sec"] < -.1
    assert tl[1]["start"] > tl[0]["duration"]
    assert tl[2]["start"] - tl[1]["start"] - tl[1]["duration"] <= .60
