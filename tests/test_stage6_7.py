import itertools

import numpy as np
import pytest

from dub import cli
from dub.mix import build_voice_track
from dub.prosody import (
    analyze_video_prosody,
    apply_energy_envelope,
    apply_prosody_dsp,
    fast_yin_stats,
    has_rubberband,
    transfer_energy_db,
)
from dub.qc import evaluate_timeline, format_qc_summary
from dub.textnorm import count_syllables_bilingual, normalize_bilingual
from dub.timeline import dynamic_place, find_anchors
from dub.tts import Synth
from dub.utils import read_json, read_wav, rms_db, write_json, write_wav


def _tone(freq_hz: float, dur: float, sr: int = 24000, amp: float = 0.2, end_freq_hz: float | None = None) -> np.ndarray:
    t = np.linspace(0.0, dur, int(dur * sr), endpoint=False, dtype=np.float64)
    if end_freq_hz is None:
        phase = 2.0 * np.pi * freq_hz * t
    else:
        freqs = np.linspace(freq_hz, end_freq_hz, t.size)
        phase = 2.0 * np.pi * np.cumsum(freqs) / sr
    # Thêm nhẹ hài bậc 2/3 giống phổ giọng nói
    sig = amp * (0.7 * np.sin(phase) + 0.2 * np.sin(2 * phase) + 0.1 * np.sin(3 * phase))
    return sig.astype(np.float32)


# ---------------------------------------------------------------- Giai đoạn 6: Dynamic Timeline Alignment

def test_find_anchors_scene_pause_and_speaker():
    sents = [
        {"id": 1, "start": 0.0, "end": 3.0, "text": "Intro.", "speaker": "A"},
        {"id": 2, "start": 3.2, "end": 6.0, "text": "Continue.", "speaker": "A"},
        {"id": 3, "start": 6.3, "end": 9.0, "text": "New slide here.", "speaker": "A"},  # cảnh đổi lúc 6.2s
        {"id": 4, "start": 10.8, "end": 13.0, "text": "After long pause.", "speaker": "A"},  # nghỉ 1.8s
        {"id": 5, "start": 13.3, "end": 16.0, "text": "Second speaker.", "speaker": "B"},  # đổi người nói
    ]
    anc = find_anchors(sents, scene_times=[6.2], cfg={"anchor_pause": 1.2})
    assert anc == {1, 3, 4, 5}
    assert 2 not in anc


def test_dynamic_place_forward_and_backward_borrowing_preserves_anchors():
    cfg = {
        "max_speed": 1.15, "hard_max_speed": 1.45, "min_atempo": 1.0,
        "max_drift": 1.0, "min_gap": 0.2, "smart_pause": False, "max_borrow_sec": 1.2,
    }
    # Khối 1 (mượn xuôi): câu 1 cần +1.0s, câu 2 dư +1.2s; mốc chuyển slide cố định ở câu 3 (10.5s)
    # Khối 2 (mượn ngược): câu 3 dư +1.4s, câu 4 dài thêm +0.8s sát mốc cuối 18.8s
    sents = [
        {"id": 1, "start": 0.0, "end": 4.0, "vi": "Câu một hơi dài."},
        {"id": 2, "start": 4.2, "end": 10.0, "vi": "Câu hai đang dư thời gian."},
        {"id": 3, "start": 10.5, "end": 15.5, "vi": "Mốc slide mới, câu ba ngắn gọn."},
        {"id": 4, "start": 15.7, "end": 18.5, "vi": "Câu bốn hơi dài cần mượn sớm."},
    ]
    durs = {1: 5.0, 2: 4.6, 3: 3.6, 4: 3.8}
    placed = dynamic_place(sents, durs, total=19.0, cfg=cfg, anchors={1, 3})

    # Không chồng lấn ở mọi cặp câu
    for a, b in itertools.pairwise(placed):
        assert b["start"] >= a["end"] + 0.19

    # Mốc anchor (câu 1 và câu 3) giữ cố định tuyệt đối
    assert placed[0]["is_anchor"] is True and placed[0]["start"] == 0.0
    assert placed[2]["is_anchor"] is True and placed[2]["start"] == 10.5

    # Khối 1: câu 1 và câu 2 đều giữ nguyên tốc độ tự nhiên 1.00x nhờ mượn xuôi (+1.0s)
    assert placed[0]["speed"] == 1.0 and placed[1]["speed"] == 1.0
    assert placed[1]["start"] == pytest.approx(5.2, abs=0.02)
    assert placed[1]["borrowed_sec"] == pytest.approx(1.0, abs=0.02)
    assert placed[1]["end"] <= 10.3 + 1e-3

    # Khối 2: câu 4 mượn sớm từ khoảng trống cuối câu 3 để vẫn giữ 1.00x và không vượt tổng 19.0s
    assert placed[3]["speed"] == 1.0
    assert placed[3]["borrowed_sec"] < -0.3
    assert placed[3]["end"] <= 19.0 + 1e-3


def test_borrow_uses_remaining_speed_margin_before_missing_deadline():
    rows = [{"id": i + 1, "start": i * 2, "end": i * 2 + 2} for i in range(4)]
    cfg = {"min_gap": 0, "min_atempo": 1, "max_borrow_sec": 1.2,
           "qc": {"max_borrow_offset_ms": 200, "max_speed": 1.15}}
    placed = dynamic_place(rows, {1: 2, 2: 2.7, 3: 1, 4: 2}, 8, cfg, anchors={1, 4})
    assert placed[0]["start"] == 0 and placed[3]["start"] == 6
    assert all(abs(p["borrowed_sec"]) <= .2 for p in placed)
    assert all(a["end"] <= b["start"] for a, b in itertools.pairwise(placed))
    assert 1 < placed[0]["speed"] <= 1.15 and placed[1]["speed"] == 1.15
    assert placed[2]["speed"] == placed[3]["speed"] == 1


def test_borrow_keeps_gaps_and_leaves_impossible_offset_for_qc():
    rows = [{"id": i + 1, "start": i * 2.2, "end": i * 2.2 + 2} for i in range(3)]
    cfg = {"min_gap": .2, "min_atempo": 1, "max_borrow_sec": .2, "max_speed": 1.15}
    for duration, feasible in [(2.7, True), (3.1, False)]:
        placed = dynamic_place(rows, {1: 2, 2: duration, 3: 1}, 6.4, cfg)
        assert all(a["end"] + .1999 <= b["start"] for a, b in itertools.pairwise(placed))
        assert max(p["speed"] for p in placed) <= 1.15
        assert (placed[-1]["borrowed_sec"] <= .2) == feasible
        if not feasible:
            assert placed[0]["speed"] == 1


def test_dynamic_place_overfull_block_distributes_speed():
    cfg = {
        "max_speed": 1.15, "hard_max_speed": 1.45, "min_atempo": 1.0,
        "max_drift": 1.0, "min_gap": 0.15, "smart_pause": False, "max_borrow_sec": 1.2,
    }
    sents = [
        {"id": 1, "start": 0.0, "end": 3.0, "vi": "Câu một dài."},
        {"id": 2, "start": 3.2, "end": 6.2, "vi": "Câu hai cũng hơi dài."},
    ]
    # Tổng thoại 6.6s + 0.15s gap = 6.75s vào khung 6.2s -> chia đều tăng tốc nhẹ <= 1.15x
    placed = dynamic_place(sents, {1: 3.3, 2: 3.3}, total=6.2, cfg=cfg, anchors={1})
    assert all(1.0 < p["speed"] <= 1.15 for p in placed)
    assert placed[1]["start"] >= placed[0]["end"] + 0.14
    assert placed[1]["end"] <= 6.21


def test_qc_dynamic_timeline_strict_at_anchors_flexible_inside_block():
    sents = [
        {"id": 1, "start": 0.0, "end": 4.0, "vi": "Anchor đầu."},
        {"id": 2, "start": 4.2, "end": 8.0, "vi": "Câu nội khối mượn thời gian."},
        {"id": 3, "start": 8.5, "end": 11.0, "vi": "Anchor chuyển slide bị trễ."},
    ]
    tl = [
        {"id": 1, "start": 0.0, "duration": 4.6, "speed": 1.0, "orig_start": 0.0, "orig_end": 4.0,
         "is_anchor": True, "block_end_anchor": False, "borrowed_sec": 0.0},
        {"id": 2, "start": 4.8, "duration": 3.1, "speed": 1.0, "orig_start": 4.2, "orig_end": 8.0,
         "is_anchor": False, "block_end_anchor": True, "borrowed_sec": 0.6},
        {"id": 3, "start": 8.85, "duration": 2.1, "speed": 1.0, "orig_start": 8.5, "orig_end": 11.0,
         "is_anchor": True, "block_end_anchor": True, "borrowed_sec": 0.35},
    ]
    rep = evaluate_timeline(tl, sents)
    by_id = {s["id"]: s for s in rep["segments"]}
    # Câu 1 (không phải cuối khối) và câu 2 (nội khối mượn +600ms <= 1200ms) đều ĐẠT QC
    assert by_id[1]["passed"] is True
    assert by_id[2]["passed"] is True
    # Câu 3 là mốc anchor nhưng bị trễ 350ms (> 200ms) -> BỊ GẮN CỜ
    assert by_id[3]["manual_review"] is True
    assert any("lệch bắt đầu" in x for x in by_id[3]["issues"])
    assert rep["borrowed_count"] == 1
    assert "mượn thời gian: 1 câu" in format_qc_summary(rep)


# ---------------------------------------------------------------- Giai đoạn 7: Prosody Transfer

def test_prosody_yin_f0_energy_and_analyze_video_prosody(tmp_path):
    sr = 24000
    # 3 câu: câu 1 trầm nhỏ (130 Hz), câu 2 trung bình (165 Hz), câu 3 hào hứng to & cao (220 Hz -> 250 Hz)
    c1 = _tone(130.0, 2.0, sr, amp=0.06)
    c2 = _tone(165.0, 2.0, sr, amp=0.18)
    c3 = _tone(220.0, 2.0, sr, amp=0.42, end_freq_hz=255.0)
    pad = np.zeros(int(0.5 * sr), dtype=np.float32)
    full = np.concatenate([c1, pad, c2, pad, c3])
    write_wav(tmp_path / "audio.wav", full, sr)

    f0_1, _, _ = fast_yin_stats(c1, sr)
    f0_3, _, slope_3 = fast_yin_stats(c3, sr)
    assert 125.0 <= f0_1 <= 135.0
    assert 220.0 <= f0_3 <= 255.0
    assert slope_3 > 0.5  # câu 3 lên giọng cuối câu

    sents = [
        {"id": 1, "start": 0.0, "end": 2.0, "en": "This is a quiet calm aside.", "vi": "Đoạn này nói nhỏ và trầm."},
        {"id": 2, "start": 2.5, "end": 4.5, "en": "Here is normal speech.", "vi": "Đoạn này nói bình thường."},
        {"id": 3, "start": 5.0, "end": 7.0, "en": "Three thousand pull requests!", "vi": "Ba nghìn pull request luôn!"},
    ]
    pdata = analyze_video_prosody(tmp_path, sents, cfg_prosody={"enabled": True}, base_temperature=0.68)
    assert pdata["enabled"] is True and (tmp_path / "prosody.json").exists()
    s1, s2, s3 = pdata["segments"]["1"], pdata["segments"]["2"], pdata["segments"]["3"]
    assert s1["style"] == "calm" and s3["style"] == "excited"
    assert s1["target_energy_db"] < 0 < s3["target_energy_db"]
    assert s1["target_pitch_st"] < 0 < s3["target_pitch_st"]
    assert s1["tts_temperature"] < s2["tts_temperature"] < s3["tts_temperature"]


def test_scene_and_topic_boundaries_reset_prosody_without_remeasuring(tmp_path, monkeypatch):
    from dub import prosody, timeline

    rows = [{"id": 3, "start": 0, "end": 1, "vi": "Nếu vậy,", "delivery": "continuation"},
            {"id": 7, "start": 1.1, "end": 2.1, "vi": "mình đi nhé."}]
    write_wav(tmp_path / "audio.wav", np.concatenate([_tone(130, 1.1), _tone(210, 1)]), 24000)
    linked = analyze_video_prosody(tmp_path, rows)["segments"]
    assert linked["3"]["linked_to_next"]
    monkeypatch.setattr(prosody, "read_wav", lambda *_: pytest.fail("Đã đo cùng âm thanh và mốc câu"))
    changed = [dict(rows[0], pause_type="topic_shift"), rows[1]]
    reset = analyze_video_prosody(tmp_path, changed)["segments"]
    assert not reset["3"].get("linked_to_next")
    assert reset["3"]["target_pitch_st"] < linked["3"]["target_pitch_st"]
    assert reset["3"]["tts_temperature"] == linked["3"]["tts_temperature"]

    monkeypatch.setattr(timeline, "detect_scene_changes", lambda *_: [1.05])
    prepared = timeline.prepare_timing_rows(tmp_path, rows, {"dynamic_timeline": True})
    assert read_json(tmp_path / "anchors.json")["anchor_ids"] == [3, 7]
    assert analyze_video_prosody(tmp_path, prepared)["segments"] == reset
    assert all("anchor" not in row for row in rows)
    assert analyze_video_prosody(tmp_path, rows)["segments"] == linked


def test_prosody_remeasures_changed_interval_and_audio_source(tmp_path):
    write_wav(tmp_path / "audio.wav", np.concatenate([_tone(130, 1), _tone(220, 1)]), 24000)
    write_wav(tmp_path / "stems/vocals.wav", _tone(180, 2), 24000)
    write_json(tmp_path / "vad.json", {"source": "audio.wav"})

    def pitch(start):
        rows = [{"id": 1, "start": start, "end": start + 1, "vi": "Xin chào."}]
        return analyze_video_prosody(tmp_path, rows)["segments"]["1"]["f0_hz"]

    assert pitch(0) == pytest.approx(130, abs=2)
    assert pitch(1) == pytest.approx(220, abs=2)
    write_json(tmp_path / "vad.json", {"source": "vocals.wav"})
    assert pitch(1) == pytest.approx(180, abs=2)
    write_wav(tmp_path / "stems/vocals.wav", _tone(155, 2.1), 24000)
    assert pitch(1) == pytest.approx(155, abs=2)


def test_prosody_dsp_rubberband_envelope_and_mix_dynamic_energy(tmp_path):
    sr = 24000
    (tmp_path / "tts").mkdir()
    wav = _tone(175.0, 1.5, sr, amp=0.25)
    src1 = tmp_path / "tts" / "0001.wav"
    src2 = tmp_path / "tts" / "0002.wav"
    write_wav(src1, wav, sr)
    write_wav(src2, wav, sr)

    # Kiểm thử trực tiếp apply_prosody_dsp (rubberband thực tế + đường bao 3 vùng + fade 8ms)
    dst1 = tmp_path / "tts" / "0001.prosody.wav"
    out = apply_prosody_dsp(
        src1, dst1, speed=1.08, pitch_st=0.9 if has_rubberband() else 0.0,
        energy_arc=[-2.0, 1.5, 2.5], cfg_prosody={"enabled": True},
    )
    assert out.exists()
    shaped, out_sr = read_wav(out)
    assert shaped.size > 0
    assert abs(shaped.size / out_sr - (1.5 / 1.08)) < 0.15

    # Đường bao năng lượng mượt: vùng cuối câu có năng lượng lớn hơn vùng đầu
    env_wav = apply_energy_envelope(wav, sr, [-3.0, 0.0, 3.0], strength=0.5, max_db=1.5)
    assert rms_db(env_wav[int(sr * 1.1):]) > rms_db(env_wav[:int(sr * 0.4)]) + 1.0

    # build_voice_track truyền dải động năng lượng: câu nhấn mạnh (+3 dB) to rõ hơn câu trầm (-3 dB)
    tl = [
        {"id": 1, "start": 0.0, "file": "tts/0001.wav", "duration": 1.5, "target_energy_db": -3.0},
        {"id": 2, "start": 2.0, "file": "tts/0002.wav", "duration": 1.5, "target_energy_db": 3.0},
    ]
    assert transfer_energy_db(-20.0, {"target_energy_db": 3.0}, {"enabled": True}) == -17.0
    track = build_voice_track(tmp_path, tl, total=4.0, sr=sr, clip_db=-20.0, cfg_prosody={"enabled": True})
    db1 = rms_db(track[int(0.1 * sr) : int(1.4 * sr)])
    db2 = rms_db(track[int(2.1 * sr) : int(3.4 * sr)])
    assert db2 - db1 == pytest.approx(6.0, abs=0.4)


def test_normalize_bilingual_emotion_tags_and_vieneu_per_job_temperature(tmp_path, monkeypatch):
    # Giữ nguyên thẻ cảm xúc gốc của VieNeu v3 Turbo và không tính sai số âm tiết
    txt = normalize_bilingual("Haha [cười] dùng API xong rồi [thở dài].")
    assert "[cười]" in txt and "[thở dài]" in txt
    assert count_syllables_bilingual("Dùng API [cười] ngay.") == count_syllables_bilingual("Dùng API ngay.")

    # VieNeuEngine.synth_many gom nhóm theo temperature và truyền đúng từng giá trị vào infer_batch/infer
    cfg = {
        "vieneu": {"voice": "Hải Đăng", "batch_size": 4, "temperature": 0.68},
        "qc": {"duration_check": False, "whisper": False},
    }
    synth = Synth(cfg, cli.ROOT, tmp_path)
    temps_seen = []

    class FakeTempVieNeu:
        sample_rate = 24000
        backend = "pytorch"

        def infer_batch(self, texts, batch_size=None, **kw):
            temps_seen.append((kw["temperature"], list(texts)))
            return [0.15 * np.ones(12000, dtype=np.float32) for _ in texts]

        def infer(self, text, **kw):
            temps_seen.append((kw["temperature"], [text]))
            return 0.15 * np.ones(12000, dtype=np.float32)

        def close(self):
            pass

    synth.engine.tts = FakeTempVieNeu()
    monkeypatch.setattr(synth.engine, "load", lambda: None)
    jobs = [
        {"id": 1, "text": "Câu trầm một.", "speed": 1.0, "temperature": 0.62},
        {"id": 2, "text": "Câu hào hứng một!", "speed": 1.0, "temperature": 0.78},
        {"id": 3, "text": "Câu hào hứng hai!", "speed": 1.0, "temperature": 0.78},
    ]
    idx = synth.ensure(jobs)
    assert len(idx) == 3
    by_temp = {t: texts for t, texts in temps_seen}
    assert by_temp[0.62] == ["Câu trầm một."]
    assert by_temp[0.78] == ["Câu hào hứng một!", "Câu hào hứng hai!"]


def test_prosody_cache_invalidates_when_punctuation_changes(tmp_path):
    sr = 24000
    write_wav(tmp_path / "audio.wav", _tone(165.0, 2.5, sr, amp=0.2), sr)
    s1 = [{"id": 1, "start": 0.0, "end": 2.0, "en": "Hello.", "vi": "Xin chào."}]
    p1 = analyze_video_prosody(tmp_path, s1, cfg_prosody={"enabled": True})
    assert p1["segments"]["1"]["style"] == "neutral"

    # Đổi dấu chấm sang dấu chấm than -> cache prosody.json phải tính lại sang excited
    s2 = [{"id": 1, "start": 0.0, "end": 2.0, "en": "Hello!", "vi": "Xin chào!"}]
    p2 = analyze_video_prosody(tmp_path, s2, cfg_prosody={"enabled": True})
    assert p2["segments"]["1"]["style"] == "excited"


def test_loudnorm_two_pass_measure_and_linear_filter(tmp_path):
    from dub.mix import build_mix_filter, measure_loudnorm
    from dub.utils import run_ffmpeg

    sr = 48000
    voice = np.concatenate([_tone(180.0, 2.0, sr, amp=0.12), _tone(210.0, 2.0, sr, amp=0.30)])
    bg = _tone(110.0, 4.0, sr, amp=0.08)
    v_p, b_p, out_p = tmp_path / "vi.wav", tmp_path / "bg.wav", tmp_path / "mix.wav"
    write_wav(v_p, voice, sr)
    write_wav(b_p, bg, sr)

    measured = measure_loudnorm(v_p, target_lufs=-16.0)
    assert measured is not None
    assert all(k in measured for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"))
    fc = build_mix_filter({"original_volume": 0.12, "voice_lufs": -16}, "thuyet_minh",
                          voice_idx=0, bg_idx=1, loudnorm_measured=measured)
    assert "linear=true" in fc and "measured_I=" in fc
    run_ffmpeg(["-i", v_p, "-i", b_p, "-filter_complex", fc, "-map", "[mix]", out_p], "test 2-pass loudnorm")
    mixed, out_sr = read_wav(out_p)
    assert out_sr == 48000 and mixed.size > 48000 * 3


def test_soft_limit_prevents_hard_clipping_in_voice_track_and_envelope(tmp_path):
    from dub.utils import soft_limit

    # Vùng dưới knee giữ nguyên bit-exact; đỉnh vượt 1.0 được nén mượt < ceiling
    x = np.array([0.0, 0.5, -0.84, 1.2, -2.5], dtype=np.float32)
    y = soft_limit(x, ceiling=0.95, knee=0.85)
    assert np.allclose(y[:3], x[:3])
    assert 0.85 < y[3] <= 0.95 and -0.95 <= y[4] < -0.85

    # Tạo 1 clip giống tiếng bật hơi (crest factor cực cao: RMS nhỏ nhưng có đỉnh nhọn) rồi tăng +3.5 dB
    sr = 48000
    (tmp_path / "tts").mkdir()
    sig = _tone(190.0, 1.0, sr, amp=0.05)
    sig[sr // 2 : sr // 2 + 20] = 0.85  # xung đỉnh rất lớn so với RMS
    write_wav(tmp_path / "tts" / "0001.wav", sig, sr)
    tl = [{"id": 1, "start": 0.0, "file": "tts/0001.wav", "duration": 1.0, "target_energy_db": 3.5}]
    track = build_voice_track(tmp_path, tl, total=1.2, sr=sr, cfg_prosody={"enabled": True})
    assert float(np.max(np.abs(track))) <= 0.951
    assert int(np.sum(np.abs(track) >= 0.999)) == 0

    # apply_energy_envelope không hard-clip ở ±1.0
    env = apply_energy_envelope(np.full(sr // 2, 0.92, dtype=np.float32), sr, [3.0, 3.0, 3.0], strength=0.5, max_db=1.5)
    assert float(np.max(np.abs(env))) <= 0.951


def test_adaptive_dark_slide_scene_selection():
    from dub.timeline import _select_adaptive_scenes

    # 1. Video slide nền tối (17 phút): 0 mốc >= 0.18, nhưng 18 slide đổi rõ ở 0.08–0.13 -> tự hạ ngưỡng
    dark_slides = [(i * 50.0 + 10.0, 0.085 + (i % 5) * 0.01) for i in range(18)]
    events, used = _select_adaptive_scenes(dark_slides, threshold=0.18, min_interval=1.5, duration=1000.0)
    assert used < 0.18 and len(events) >= 12
    assert any(abs(t - 110.0) < 0.1 for t in events)

    # 2. Video quay trực tiếp bình thường: đã có 12 mốc >= 0.18 -> giữ nguyên ngưỡng 0.18
    normal_cam = [(i * 75.0 + 5.0, 0.25) for i in range(12)] + [(i * 20.0, 0.07) for i in range(40)]
    events2, used2 = _select_adaptive_scenes(normal_cam, threshold=0.18, min_interval=1.5, duration=1000.0)
    assert used2 == 0.18 and len(events2) == 12
