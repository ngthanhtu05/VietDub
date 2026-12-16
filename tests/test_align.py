from dub.align import classify, max_syllables, place

CFG = {"max_speed": 1.25, "hard_max_speed": 1.6, "max_drift": 1.0, "min_gap": 0.1}


def sents(*spans):
    return [{"id": i + 1, "start": s, "end": e} for i, (s, e) in enumerate(spans)]


def test_classify_order_of_rules():
    s = sents((0, 2), (3, 5), (5.5, 7), (8, 9), (20, 21))
    # câu 1: khung 2s, mở rộng 2.9s | câu 2: khung 2s, mở rộng 2.4s | câu 3: khung 1.5s, mở rộng 2.4s
    d = {1: 1.8, 2: 2.3, 3: 2.7, 4: 30.0, 5: 0.5}
    acts = [x["action"] for x in classify(s, d, total=25, cfg=CFG)]
    assert acts == ["fit", "spill", "speed", "shorten", "fit"]


def test_place_no_overlap_and_speed():
    s = sents((0, 2), (2.2, 4))
    p = place(s, {1: 2.5, 2: 1.0}, total=10, cfg=CFG)
    assert p[0]["start"] == 0
    assert p[0]["speed"] > 1.0
    assert p[0]["end"] <= s[1]["start"] - CFG["min_gap"] + 1e-6
    assert p[1]["start"] >= p[0]["end"] + CFG["min_gap"] - 1e-6
    assert p[1]["drift"] == 0


def test_place_pushes_next_but_limits_drift():
    s = sents((0, 1), (1.1, 2), (2.1, 3))
    p = place(s, {1: 3.0, 2: 1.0, 3: 0.5}, total=10, cfg=CFG)
    for a, b in zip(p, p[1:]):
        assert b["start"] >= a["end"] + CFG["min_gap"] - 1e-6  # không chồng nhau
    assert all(x["drift"] <= CFG["max_drift"] + 1e-6 for x in p)
    assert p[0]["speed"] <= CFG["hard_max_speed"] + 1e-6
    assert p[0]["notes"]  # có ghi log để xem lại


def test_last_sentence_not_past_video_end():
    s = sents((0, 2), (8, 9))
    p = place(s, {1: 1.0, 2: 2.5}, total=10, cfg=CFG)
    assert p[1]["end"] <= 10 + 1e-6


def test_max_syllables():
    assert max_syllables(window=4.0, rate=5.0, target_speed=1.1) == 22
    assert max_syllables(window=0.1, rate=5.0, target_speed=1.0) == 2


def test_place_min_atempo_and_measured_rate():
    from dub.align import measured_rate

    s = sents((0, 6.0), (6.5, 9.0))
    # Câu 1 dài 6s nhưng TTS chỉ đọc 3.0s -> khi bật min_atempo=0.88 sẽ giãn nhẹ xuống 0.88
    p = place(s, {1: 3.0, 2: 2.3}, total=12.0, cfg={**CFG, "min_atempo": 0.88})
    assert p[0]["speed"] == 0.88
    assert p[0]["end"] > 3.3
    assert p[1]["speed"] == 1.0  # câu 2 đã >= 78% khung 2.5s nên không làm chậm

    # measured_rate chuẩn hóa theo speed kể cả khi TTS dùng adaptive speed < 1.0
    idx = {
        "1": {"syllables": 20, "duration": 5.0, "speed": 0.8},   # 1.0x rate = 20 / 4.0 = 5.0
        "2": {"syllables": 18, "duration": 4.0, "speed": 0.9},   # 1.0x rate = 18 / 3.6 = 5.0
        "3": {"syllables": 15, "duration": 3.0, "speed": 1.0},   # 1.0x rate = 5.0
    }
    assert measured_rate(idx) == 5.0


def test_adaptive_duration_matching_all_bands():
    from dub.align import duration_ratio

    assert duration_ratio(3.0, 4.0) == 0.75
    cfg = {
        "expand_ratio": 0.75, "slow_ratio": 0.90, "min_expand_slot": 2.0,
        "max_speed": 1.15, "min_gap": 0.1,
    }
    s = sents((0, 4.0), (5.0, 9.0), (10.0, 13.0), (14.0, 17.0), (18.0, 21.0), (22.0, 25.0), (26.0, 27.5))
    # id 1: R=0.60 (<0.75, slot=4s) -> expand
    # id 2: R=0.82 (0.75..0.90, slot=4s) -> slow
    # id 3: R=0.90 (2.7/3.0, sát ngưỡng) -> fit
    # id 4: R=1.10 (3.3s, window=3.9s) -> spill
    # id 5: d=4.2s > window 3.9s nhưng <= 3.9*1.15=4.485 -> speed
    # id 6: d=5.2s > window 3.9s * 1.15 -> shorten
    # id 7: R=0.50 nhưng slot=1.5s < min_expand_slot -> fit
    d = {1: 2.4, 2: 3.3, 3: 2.7, 4: 3.3, 5: 4.2, 6: 5.2, 7: 0.75}
    res = classify(s, d, total=30.0, cfg=cfg)
    assert [x["action"] for x in res] == ["expand", "slow", "fit", "spill", "speed", "shorten", "fit"]
    assert res[0]["ratio"] == 0.6
    assert res[2]["ratio"] == 0.9


def test_smart_pause_preserves_sentence_and_topic_gaps():
    cfg = {
        "max_speed": 1.15, "hard_max_speed": 1.45, "min_atempo": 0.90,
        "max_drift": 1.0, "min_gap": 0.12, "smart_pause": True,
    }
    s = [
        {"id": 1, "start": 0.0, "end": 3.0, "vi": "Đây là câu kết thúc ý lớn."},
        {"id": 2, "start": 3.8, "end": 6.0, "vi": "Và tiếp theo là một cụm ngắn"},
        {"id": 3, "start": 6.3, "end": 8.0, "vi": "Xong rồi."},
    ]
    # Câu 1 hơi dài (3.4s) nên phải tăng tốc để chừa khoảng nghỉ chuyển ý (~0.5s) trước câu 2 (3.8s)
    p = place(s, {1: 3.4, 2: 2.1, 3: 1.6}, total=10.0, cfg=cfg)
    assert p[1]["start"] - p[0]["end"] >= 0.45
    assert p[2]["start"] - p[1]["end"] >= 0.10


def test_qc_evaluate_timeline_metrics_and_flags():
    from dub.qc import evaluate_timeline, format_qc_summary

    sentences = [
        {"id": 1, "start": 0.0, "end": 4.0, "vi": "Câu một đạt chuẩn hoàn toàn."},
        {"id": 2, "start": 7.5, "end": 10.0, "vi": "Câu hai có khoảng lặng gốc 3.5 giây phía trước."},
        {"id": 3, "start": 10.5, "end": 14.5, "vi": "Câu ba đọc quá nhanh xong sớm gây im lặng dư thừa."},
        {"id": 4, "start": 15.0, "end": 17.0, "vi": "Câu bốn bị chồng lấn và vượt tốc độ."},
        {"id": 5, "start": 17.2, "end": 19.0, "vi": "Câu năm bị trễ bắt đầu và lỗi CER."},
    ]
    timeline = [
        {"id": 1, "start": 0.0, "duration": 3.9, "speed": 1.0, "orig_start": 0.0, "orig_end": 4.0},
        {"id": 2, "start": 7.5, "duration": 2.4, "speed": 1.0, "orig_start": 7.5, "orig_end": 10.0},
        {"id": 3, "start": 10.5, "duration": 2.5, "speed": 0.90, "orig_start": 10.5, "orig_end": 14.5},
        {"id": 4, "start": 15.0, "duration": 2.5, "speed": 1.30, "orig_start": 15.0, "orig_end": 17.0},
        {"id": 5, "start": 17.45, "duration": 1.7, "speed": 1.0, "orig_start": 17.2, "orig_end": 19.0},
    ]
    tts_idx = {"5": {"duration": 1.7, "cer": 0.48, "max_gap": 0.2}}
    rep = evaluate_timeline(timeline, sentences, tts_index=tts_idx)
    by_id = {seg["id"]: seg for seg in rep["segments"]}

    # Câu 1 có khoảng nghỉ gốc 3.5s tới câu 2 -> KHÔNG bị phạt oan im lặng dư thừa
    assert by_id[1]["passed"] is True
    assert by_id[1]["excess_silence_ms"] <= 150
    assert by_id[2]["passed"] is True
    # Câu 3 xong ở 13.0 trong khi câu 4 ở 15.0 (gốc chỉ nghỉ 0.5s) -> dư 1.5s im lặng
    assert by_id[3]["manual_review"] is True
    assert any("im lặng dư thừa" in x for x in by_id[3]["issues"])
    # Câu 4 chồng lấn sang câu 5 (17.5 > 17.45) + vượt tốc độ 1.30x + lệch kết thúc +500ms
    assert by_id[4]["overlap_ms"] == 50
    assert rep["overlap_count"] == 1
    assert rep["speed_out_of_range"] == 1
    assert any("tốc độ" in x for x in by_id[4]["issues"])
    # Câu 5 trễ 250ms (>200ms) + CER 0.48 (>0.35)
    assert by_id[5]["start_offset_ms"] == 250
    assert any("lệch bắt đầu" in x for x in by_id[5]["issues"])
    assert any("CER" in x for x in by_id[5]["issues"])
    summary = format_qc_summary(rep, by_id={s["id"]: s for s in sentences})
    assert "QC tự động: đạt 2/5 câu" in summary


def test_qc_proportional_excess_silence_for_long_sentences():
    from dub.qc import evaluate_timeline

    sentences = [
        {"id": 1, "start": 0.0, "end": 4.0, "vi": "Câu ngắn bốn giây."},
        {"id": 2, "start": 4.5, "end": 14.5, "vi": "Câu thuyết trình dài mười giây có nhịp nghỉ lấy hơi ở cuối."},
        {"id": 3, "start": 15.0, "end": 25.0, "vi": "Câu thuyết trình dài mười giây nhưng bị đọc cụt quá nhiều."},
        {"id": 4, "start": 25.5, "end": 28.0, "vi": "Câu kết thúc."},
    ]
    # Câu 1 (4s): dư 580ms -> vượt ngưỡng 500ms -> FAIL
    # Câu 2 (10s): dư 720ms -> trong ngưỡng 8% (800ms) -> PASS
    # Câu 3 (10s): dư 950ms -> vượt 800ms -> FAIL
    timeline = [
        {"id": 1, "start": 0.0, "duration": 3.42, "speed": 0.90, "orig_start": 0.0, "orig_end": 4.0},
        {"id": 2, "start": 4.5, "duration": 9.28, "speed": 0.90, "orig_start": 4.5, "orig_end": 14.5},
        {"id": 3, "start": 15.0, "duration": 9.05, "speed": 0.90, "orig_start": 15.0, "orig_end": 25.0},
        {"id": 4, "start": 25.5, "duration": 2.4, "speed": 1.0, "orig_start": 25.5, "orig_end": 28.0},
    ]
    rep = evaluate_timeline(timeline, sentences)
    by_id = {seg["id"]: seg for seg in rep["segments"]}
    assert by_id[1]["passed"] is False and by_id[1]["excess_silence_ms"] == 580
    assert by_id[2]["passed"] is True and by_id[2]["excess_silence_ms"] == 720
    assert by_id[3]["passed"] is False and by_id[3]["excess_silence_ms"] == 950


def test_extend_internal_pauses_expands_quiet_valleys_only(tmp_path):
    import numpy as np

    from dub.align import extend_internal_pauses
    from dub.utils import read_wav, write_wav

    sr = 24000
    t = np.linspace(0, 4.0, 4 * sr, endpoint=False, dtype=np.float32)
    tone = 0.25 * np.sin(2 * np.pi * 220 * t)
    # 1. Waveform liên tục không có khoảng nghỉ -> không cắt ngang chữ (trả về 0.0)
    cont_wav = tmp_path / "cont.wav"
    write_wav(cont_wav, tone, sr)
    assert extend_internal_pauses(cont_wav, tmp_path / "cont_out.wav", target_add=0.6, text="Câu không dấu phẩy nào cả") == 0.0

    # 2. Waveform có 2 khoảng nghỉ phẩy rõ ràng (~90ms tại 1.2s và 2.6s) -> chèn thêm tự nhiên
    with_gaps = tone.copy()
    with_gaps[int(1.20 * sr): int(1.29 * sr)] = 0.0
    with_gaps[int(2.60 * sr): int(2.69 * sr)] = 0.0
    src_wav = tmp_path / "gaps.wav"
    dst_wav = tmp_path / "gaps_out.wav"
    write_wav(src_wav, with_gaps, sr)

    added = extend_internal_pauses(src_wav, dst_wav, target_add=0.70, text="Vế một, vế hai, vế ba.")
    assert 0.45 <= added <= 0.55  # 2 điểm * tối đa 0.26s = 0.52s
    out_wav, out_sr = read_wav(dst_wav)
    assert out_sr == sr
    assert abs((out_wav.size / sr) - (4.0 + added)) < 0.01


def test_syllable_ranges_floor_and_target_in_manual_prompt(tmp_path):
    import json
    from pathlib import Path

    from dub.translate import _syllable_ranges, _syllable_targets, export_manual_prompt

    sents_data = [
        {"id": 1, "start": 0.0, "end": 8.0,
         "text": "I had some technical difficulties during my talk this morning so I recorded it from home instead."},
    ]
    ranges = _syllable_ranges(sents_data, total=10.0, align_cfg={"syllables_per_second": 4.5})
    targets = _syllable_targets(sents_data, ranges, align_cfg={"syllables_per_second": 4.5})
    mn, mx = ranges[1]
    assert mn >= 23  # 16 từ * 1.45 = 23 (tăng rõ rệt so với mức cũ 16*1.25=20)
    assert mn <= targets[1] <= mx

    (tmp_path / "sentences.json").write_text(json.dumps(sents_data), encoding="utf-8")
    (tmp_path / "meta.json").write_text(json.dumps({"title": "Talk", "channel": "AI", "duration": 10.0}), encoding="utf-8")
    prompt_p, _ = export_manual_prompt(tmp_path, Path(__file__).resolve().parent.parent, align_cfg={"syllables_per_second": 4.5}, engine="vieneu")
    txt = prompt_p.read_text(encoding="utf-8")
    assert '"target_syllables":' in txt and 'ưu tiên nhắm sát "target_syllables"' in txt


def test_align_tts_fit_parallel_and_cache_reuses_unchanged(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    import numpy as np
    from dub import align, tts
    from dub.utils import read_json, write_wav

    work = tmp_path / "cache_vid"
    work.mkdir()
    (work / "meta.json").write_text(json.dumps({"duration": 6.5}), encoding="utf-8")
    rows = [
        {"id": 1, "start": 0.0, "end": 2.0, "en": "First sentence here.", "vi": "Câu một dài hơi nhanh."},
        {"id": 2, "start": 2.2, "end": 4.2, "en": "Second sentence here.", "vi": "Câu hai dài hơi nhanh."},
        {"id": 3, "start": 4.4, "end": 6.4, "en": "Third sentence here.", "vi": "Câu ba dài hơi nhanh."},
    ]
    (work / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tts_dir = work / "tts"
    tts_dir.mkdir()
    sr = 24000
    t = np.linspace(0, 2.25, int(2.25 * sr), endpoint=False, dtype=np.float32)
    tone = 0.2 * np.sin(2 * np.pi * 220 * t)
    for r in rows:
        write_wav(tts_dir / f"{r['id']:04d}.wav", tone, sr)

    class FakeSynth:
        def __init__(self, *a, **k):
            pass

        def normalize(self, text):
            return text

        def ensure(self, jobs):
            return {str(j["id"]): {"duration": 2.25, "syllables": 6, "speed": 1.0} for j in jobs}

    stretch_calls = []

    def fake_stretch(in_p, out_p, factor):
        stretch_calls.append(Path(in_p).name)
        write_wav(out_p, tone[: int(tone.size / factor)], sr)

    monkeypatch.setattr(tts, "Synth", FakeSynth)
    monkeypatch.setattr(align, "time_stretch", fake_stretch)

    cfg_align = {"max_speed": 1.25, "min_gap": 0.1, "smart_pause": False, "distribute_internal_pauses": False, "dsp_workers": 3}
    root = Path(__file__).resolve().parent.parent

    # Lần 1: chạy song song đủ 3 câu và lưu tts_fit/index.json
    align.run(work, cfg_align, {"engine": "vieneu", "qc": {}}, {"provider": "manual"}, root)
    assert sorted(stretch_calls) == ["0001.wav", "0002.wav", "0003.wav"]
    assert (work / "tts_fit" / "index.json").exists()

    # Lần 2: không đổi gì -> 100% cache hit, 0 lần gọi FFmpeg/time_stretch
    stretch_calls.clear()
    align.run(work, cfg_align, {"engine": "vieneu", "qc": {}}, {"provider": "manual"}, root)
    assert stretch_calls == []

    # Sửa đúng 1 file câu 2 (đổi kích thước file) -> chỉ xử lý lại đúng câu 2
    write_wav(tts_dir / "0002.wav", tone[:-100], sr)
    align.run(work, cfg_align, {"engine": "vieneu", "qc": {}}, {"provider": "manual"}, root)
    assert stretch_calls == ["0002.wav"]
    assert len(read_json(work / "timeline.json")) == 3
