import json
from pathlib import Path

import numpy as np
import pytest

from dub import cli
from dub.mix import build_voice_track
from dub.prosody import (analyze_video_prosody, apply_energy_envelope, apply_prosody_dsp,
                         fast_yin_stats, has_rubberband, transfer_energy_db)
from dub.qc import evaluate_timeline, format_qc_summary
from dub.textnorm import count_syllables_bilingual, normalize_bilingual
from dub.timeline import dynamic_place, find_anchors
from dub.tts import Synth
from dub.utils import read_wav, rms_db, write_wav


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
    for a, b in zip(placed, placed[1:]):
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
        "engine": "vieneu",
        "vieneu": {"mode": "v3turbo", "voice": "Hải Đăng", "batch_size": 4, "temperature": 0.68},
        "qc": {"duration_check": False, "whisper": False},
    }
    synth = Synth(cfg, cli.ROOT, tmp_path, [])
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
