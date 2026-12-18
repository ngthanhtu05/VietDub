import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from dub import asr, cli, download
from dub.segment import build_sentences
from dub.subtitles import cues_to_asr, parse_vtt
from dub.tts import Synth
from dub.utils import WorkLockError, read_json, work_lock, write_json


# ---------------------------------------------------------------- cli & lock

@pytest.mark.parametrize("provider", ["gemini", "ollama"])
def test_build_stages_all_providers(tmp_path, provider):
    cfg = {
        "mode": "thuyet_minh",
        "download": {},
        "asr": {},
        "segment": {},
        "translate": {"provider": provider, provider: {"model": "test-model"}},
        "tts": {"engine": "vieneu"},
        "align": {},
        "separate": {},
        "mix": {},
    }
    stages = cli.build_stages("https://youtu.be/dQw4w9WgXcQ", tmp_path, cfg)
    names = [s.name for s in stages]
    assert "translate" in names and "profile" in names
    prof = next(s for s in stages if s.name == "profile")
    assert prof.enabled


_VID = "dQw4w9WgXcQ"
_DL_CFG = {
    "mode": "thuyet_minh", "download": {}, "asr": {}, "segment": {},
    "translate": {"provider": "manual"}, "tts": {"engine": "vieneu"},
    "align": {}, "prosody": {}, "separate": {}, "mix": {},
}


@pytest.fixture
def fake_download(monkeypatch):
    calls = []

    def fake_run(source, work, cfg):
        calls.append(source)
        for name in ("video.mp4", "audio.wav", "meta.json"):
            (work / name).write_text("x", encoding="utf-8")

    monkeypatch.setattr(download, "run", fake_run)
    return calls


def _run_until_download(work_root: Path, source: str) -> int:
    from dub.utils import log

    args = SimpleNamespace(source=source, verbose=False, redo=None, redo_from=None, until="download")
    try:
        return cli._run_pipeline_locked(args, _DL_CFG, work_root, work_root / _VID)
    finally:
        for h in list(log.handlers):
            h.close()
        log.handlers.clear()


def test_rerun_with_video_id_after_url_does_not_redownload(tmp_path, fake_download):
    # Web UI gửi mã video, CLI hay dùng link: cùng một video thì không được tải/tách nhạc/nhận dạng lại
    (tmp_path / _VID).mkdir()
    assert _run_until_download(tmp_path, f"https://www.youtube.com/watch?v={_VID}") == 0
    assert _run_until_download(tmp_path, _VID) == 0
    assert _run_until_download(tmp_path, f"https://youtu.be/{_VID}?t=42") == 0
    assert fake_download == [f"https://www.youtube.com/watch?v={_VID}"]


def _write_legacy_download_stamp(work_root: Path, src: str, fmt=None) -> None:
    # Định dạng cũ: dấu vân tay khâu tải chứa nguyên chuỗi nguồn người dùng gõ
    work = work_root / _VID
    work.mkdir(exist_ok=True)
    (work / "video.mp4").write_text("x", encoding="utf-8")
    (work / "audio.wav").write_text("x", encoding="utf-8")
    (work / "meta.json").write_text(json.dumps({"id": _VID, "url": f"https://www.youtube.com/watch?v={_VID}"}),
                                    encoding="utf-8")
    old = cli.Stage("download", [], [], {"src": src, "fmt": fmt, "subs": None}, lambda: None)
    write_json(work / "stages.json", {"download": cli._stamp(old, work_root)})


def test_legacy_download_stamp_from_url_is_kept_when_rerun_with_video_id(tmp_path, fake_download):
    _write_legacy_download_stamp(tmp_path, f"https://www.youtube.com/watch?v={_VID}")
    assert _run_until_download(tmp_path, _VID) == 0
    assert fake_download == []


def test_legacy_download_stamp_with_other_format_still_redownloads(tmp_path, fake_download):
    _write_legacy_download_stamp(tmp_path, f"https://www.youtube.com/watch?v={_VID}", fmt="bv*+ba/b")
    assert _run_until_download(tmp_path, _VID) == 0
    assert fake_download == [_VID]


def test_cmd_check_google_api_key_message(tmp_path, monkeypatch, capsys):
    from dub.utils import log

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("translate:\n  provider: gemini\ntts:\n  engine: vieneu\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-key")
    args = SimpleNamespace(config=str(cfg_file), mode=None, engine="vieneu", provider="gemini")
    try:
        cli.cmd_check(args)
        out = capsys.readouterr().out
    finally:
        log.handlers.clear()
    assert "[OK] API key Gemini: biến môi trường GOOGLE_API_KEY đã đặt" in out


def test_work_lock_blocks_second_process_and_releases(tmp_path):
    probe = (
        "import sys\n"
        "from pathlib import Path\n"
        "from dub.utils import WorkLockError, work_lock\n"
        "try:\n"
        "    with work_lock(Path(sys.argv[1])):\n"
        "        print('ACQUIRED')\n"
        "except WorkLockError as e:\n"
        "    print('LOCKED:', e)\n"
        "    sys.exit(2)\n"
    )
    # Thông báo khóa có tiếng Việt: ép tiến trình con in UTF-8 (console Windows mặc định cp1252)
    run_kw = {"capture_output": True, "text": True, "encoding": "utf-8",
              "env": {**os.environ, "PYTHONIOENCODING": "utf-8"}}
    with work_lock(tmp_path):
        res = subprocess.run([sys.executable, "-c", probe, str(tmp_path)], **run_kw)
        assert res.returncode == 2, res.stderr
        assert "LOCKED:" in res.stdout
        assert "pid=" in res.stdout

    res2 = subprocess.run([sys.executable, "-c", probe, str(tmp_path)], **run_kw)
    assert res2.returncode == 0
    assert "ACQUIRED" in res2.stdout
    assert not (tmp_path / ".lock").exists()


# ---------------------------------------------------------------- VTT & ASR

def test_parse_vtt_and_cues_to_asr_and_segment(tmp_path):
    vtt = tmp_path / "subs_en.vtt"
    vtt.write_text(
        "WEBVTT\nKind: captions\nLanguage: en\n\n"
        "00:00:01.200 --> 00:00:03.360 align:start\n"
        "<i>All right</i>, so here we are, &amp; in front of the\nelephants.\n\n"
        "00:00:05.300 --> 00:00:08.500\n"
        "[Music]\n\n"
        "00:00:08.000 --> 00:00:11.000\n"
        ">> They have really...\n\n"
        "00:00:10.900 --> 00:00:13.000\n"
        "really long trunks.\n\n"
        "00:00:13.500 --> 00:00:14.800\n"
        "(baaaaaaaaaaahhh!!)\n",
        encoding="utf-8",
    )
    cues = parse_vtt(vtt)
    assert len(cues) == 3
    assert cues[0]["text"] == "All right, so here we are, & in front of the elephants."
    assert cues[1]["text"] == "They have really..."
    assert cues[1]["end"] <= cues[2]["start"]

    data = cues_to_asr(cues, duration=19.0)
    assert data["model"] == "human_subtitles"
    words = [w for seg in data["segments"] for w in seg["words"]]
    sents = build_sentences(words)
    assert [s["text"] for s in sents] == [
        "All right, so here we are, & in front of the elephants.",
        "They have really... really long trunks.",
    ]


def test_asr_run_uses_human_subtitles_without_whisper(tmp_path, monkeypatch):
    (tmp_path / "meta.json").write_text('{"duration": 19.0, "title": "Zoo"}', encoding="utf-8")
    (tmp_path / "subs_en.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello world from human subtitles.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(asr, "load_whisper", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not load")))
    asr.run(tmp_path, {"use_human_subtitles": True, "language": "en"})
    out = read_json(tmp_path / "asr.json")
    assert out["model"] == "human_subtitles"
    assert len(out["segments"]) == 1


def test_build_initial_prompt_combines_only_title_and_custom_hint():
    prompt = asr.build_initial_prompt(
        {"initial_prompt": "Hello, world.", "hint_from_meta": True},
        meta={"title": "Docker Tutorial"},
    )
    assert "Docker Tutorial." in prompt
    assert "Terms:" not in prompt
    assert "Hello, world." in prompt
    assert len(prompt) <= 350


# ---------------------------------------------------------------- pre_shorten trước TTS

def test_pre_shorten_runs_before_tts(tmp_path):
    import json
    from dub.align import pre_shorten
    from dub.textnorm import normalize

    (tmp_path / "meta.json").write_text(json.dumps({"duration": 20.0}), encoding="utf-8")
    (tmp_path / "profile.json").write_text(json.dumps({"tone": "thân mật"}), encoding="utf-8")
    rows = [
        {"id": 1, "start": 0.0, "end": 1.0, "en": "Hi.", "vi": "Xin chào."},
        {"id": 2, "start": 1.1, "end": 2.1, "en": "Very long sentence.",
         "vi": "Đây là một câu tiếng Việt cực kỳ dài vượt xa khung thời gian một giây của câu gốc rất nhiều luôn."},
        {"id": 3, "start": 2.2, "end": 10.0, "en": "Next.", "vi": "Câu tiếp theo."},
    ]

    class DummySynth:
        def normalize(self, text):
            return normalize(text)

    calls = []

    class FakeLLM:
        name = "fake-llm"

        def generate(self, prompt: str) -> str:
            calls.append(prompt)
            return json.dumps([{"id": 2, "vi": "Câu rút gọn."}])

    align_cfg = {"pre_shorten": True, "syllables_per_second": 5.0, "max_speed": 1.25, "shorten_target_speed": 1.1}

    # Chỉ rút gọn câu 2 (câu vượt khung) và lưu shortened.json
    out = pre_shorten(tmp_path, rows, DummySynth(), align_cfg, {"provider": "gemini"}, cli.ROOT, {}, client=FakeLLM())
    assert "2" in out and "1" not in out and "3" not in out
    assert out["2"]["vi"] == "Câu rút gọn."
    assert (tmp_path / "shortened.json").exists()
    assert len(calls) == 1

    # Gọi lại lần 2: đã có trong shortened.json với đúng hash -> không gọi LLM nữa
    out2 = pre_shorten(tmp_path, rows, DummySynth(), align_cfg, {"provider": "gemini"}, cli.ROOT, out, client=FakeLLM())
    assert out2["2"]["vi"] == "Câu rút gọn."
    assert len(calls) == 1


# ---------------------------------------------------------------- tách & giữ nhạc nền (long_tieng + ducking)

def test_keep_music_cli_flags_and_mix_outputs(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("mode: thuyet_minh\nmix:\n  export_background: true\n", encoding="utf-8")
    c_keep = cli.load_config(cfg_file, SimpleNamespace(mode=None, keep_music=True, engine=None, provider=None))
    assert c_keep["mode"] == "long_tieng"
    c_no = cli.load_config(cfg_file, SimpleNamespace(mode=None, keep_music=False, engine=None, provider=None))
    assert c_no["mode"] == "thuyet_minh"

    stages = cli.build_stages("https://youtu.be/dQw4w9WgXcQ", tmp_path, c_keep)
    sep = next(s for s in stages if s.name == "separate")
    mix_s = next(s for s in stages if s.name == "mix")
    assert sep.enabled is True
    assert tmp_path / "out" / "nhac_nen.m4a" in mix_s.outputs


def test_build_mix_filter_and_real_ffmpeg_ducking(tmp_path):
    from dub.mix import build_mix_filter
    from dub.utils import read_wav, run_ffmpeg, write_wav

    fc_duck = build_mix_filter({"background_volume": 1.0, "duck_background": True}, "long_tieng")
    assert "sidechaincompress" in fc_duck and "channel_layouts=stereo" in fc_duck
    fc_noduck = build_mix_filter({"background_volume": 1.0, "duck_background": False}, "long_tieng")
    assert "sidechaincompress" not in fc_noduck and "volume=1.0" in fc_noduck
    fc_tm = build_mix_filter({"original_volume": 0.12}, "thuyet_minh")
    assert "sidechaincompress" not in fc_tm and "volume=0.12" in fc_tm

    # Kiểm thử thật bằng ffmpeg: nhạc nền stereo liên tục 2s + giọng mono chỉ nói ở giây [1.0..2.0]
    sr = 24000
    t = np.linspace(0, 2.0, 2 * sr, endpoint=False, dtype=np.float32)
    music = np.stack([0.3 * np.sin(2 * np.pi * 220 * t), 0.3 * np.sin(2 * np.pi * 330 * t)], axis=1)
    voice = np.zeros(2 * sr, dtype=np.float32)
    voice[sr:] = 0.25 * np.sin(2 * np.pi * 500 * t[sr:])

    dummy_in = tmp_path / "in0.wav"
    voice_p = tmp_path / "vi.wav"
    bg_p = tmp_path / "bg.wav"
    out_p = tmp_path / "mixed.wav"
    write_wav(dummy_in, voice, sr)
    write_wav(voice_p, voice, sr)
    write_wav(bg_p, music, sr)

    run_ffmpeg(["-i", dummy_in, "-i", voice_p, "-i", bg_p, "-filter_complex", fc_duck, "-map", "[mix]", out_p], "test duck")
    mixed, out_sr = read_wav(out_p)
    assert out_sr == 48000
    assert mixed.size > 48000  # chạy mượt, không lỗi bộ lọc stereo/sidechaincompress


# ---------------------------------------------------------------- từ điển phát âm, lookahead, QC & mix

def test_pronunciation_case_safety_and_priority(tmp_path):
    from dub.textnorm import normalize
    from dub.translate import load_tts_readings

    # Kiểm tra trực tiếp pronunciation.csv của dự án
    readings = load_tts_readings(cli.ROOT)
    out = normalize("không ai biết AI dùng Docker container và cache", readings)
    assert "không ai biết ây ai" in out
    assert "đóc cơ cơn tây nơ" in out
    assert "két" in out

    # Chỉ cách đọc riêng theo video được ưu tiên hơn pronunciation.csv.
    (tmp_path / "glossaries").mkdir()
    (tmp_path / "glossary.csv").write_text("en,vi,doc_la\nDocker,Docker,đốc cơ riêng\n", encoding="utf-8")
    (tmp_path / "glossaries" / "tech.csv").write_text("en,vi,doc_la\nDocker,Docker,đóc cơ tech\ncache,cache,két tech\n", encoding="utf-8")
    (tmp_path / "pronunciation.csv").write_text("term,doc_la\ncache,két chung\nLinux,li nắc\n", encoding="utf-8")

    (tmp_path / "readings.json").write_text('{"cache":"két riêng"}', encoding="utf-8")
    tts_r = load_tts_readings(tmp_path, work=tmp_path)
    assert normalize("Docker cache Linux", tts_r) == "Docker két riêng li nắc"
    assert normalize("cache", load_tts_readings(tmp_path)) == "két chung"


def test_old_translation_files_do_not_invalidate_stages(tmp_path):
    from types import SimpleNamespace

    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace(provider="gemini"))
    cfg["topic"] = "tech"
    stages = cli.build_stages("dQw4w9WgXcQ", tmp_path, cfg)
    for stage in stages:
        assert "topic" not in stage.fingerprint
        assert not any(p.name == "glossary.csv" or p.parent.name == "glossaries" for p in stage.inputs)
    assert "phonemes_en.csv" in {p.name for s in stages if s.name == "tts" for p in s.inputs}


def test_translate_lookahead_included_in_prompt(tmp_path):
    from dub.translate import translate_all
    from tests.test_translate import FakeLLM

    sentences = [{"id": i, "start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"Sentence {i}."} for i in range(1, 7)]
    llm = FakeLLM(drop_first=False)
    cfg = {"block_size": 3, "context_sentences": 2, "lookahead_sentences": 2, "edit_pass": False, "provider": "fake"}
    translate_all(llm, sentences, {"summary": "test"}, cfg, tmp_path / "c.json")
    assert "EN: Sentence 4." in llm.calls[0]
    assert "EN: Sentence 5." in llm.calls[0]
    assert "(đây là cuối video)" in llm.calls[1]


def test_max_internal_silence_and_qc_flag(tmp_path):
    from dub.utils import max_internal_silence

    sr = 1000
    with_gap = np.concatenate([0.4 * np.ones(500), np.zeros(1500), 0.4 * np.ones(500)]).astype(np.float32)
    continuous = (0.4 * np.ones(2000)).astype(np.float32)
    assert max_internal_silence(with_gap, sr) == pytest.approx(1.5, abs=0.05)
    assert max_internal_silence(continuous, sr) == 0.0

    cfg = {"engine": "vieneu", "qc": {"duration_check": True, "max_internal_silence": 1.2, "whisper": False}}
    synth = Synth(cfg, tmp_path, tmp_path, [])
    assert synth._is_bad({"syllables": 8, "duration": 2.0, "max_gap": 1.45}, rate=4.5) is True
    assert synth._is_bad({"syllables": 8, "duration": 2.0, "max_gap": 0.4}, rate=4.5) is False
    assert synth._score({"max_gap": 1.6}, None) > synth._score({"max_gap": 0.3}, None)


def test_auto_bg_gain_and_commit_mp4_fallback(tmp_path, monkeypatch):
    import os
    from dub.mix import _commit_mp4, auto_bg_gain

    assert auto_bg_gain(-55.0) == 1.0  # không khuếch đại nhiễu phòng im lặng
    assert auto_bg_gain(-38.7) == 1.0  # không khuếch đại nền phòng thuyết trình yếu (< -34 dBFS)
    assert 0.35 <= auto_bg_gain(-10.0) < 0.5  # hạ nhạc quá to
    assert 1.0 < auto_bg_gain(-30.0) <= 1.5   # nâng nhẹ nhạc nhỏ

    tmp_mp4 = tmp_path / "dubbed.tmp.mp4"
    final_mp4 = tmp_path / "dubbed.mp4"
    tmp_mp4.write_bytes(b"NEW_MP4")
    final_mp4.write_bytes(b"LOCKED_OLD")

    real_replace = os.replace

    def fake_replace(src, dst):
        if Path(dst) == final_mp4:
            raise PermissionError("file locked by VLC")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fake_replace)
    saved = _commit_mp4(tmp_mp4, final_mp4)
    assert saved == tmp_path / "dubbed_new.mp4"
    assert saved.read_bytes() == b"NEW_MP4"


def test_background_level_weak_room_default_matches_web_slider(tmp_path):
    from dub.mix import background_level
    from dub.utils import write_wav

    sr = 24000
    t = np.linspace(0, 2.0, 2 * sr, endpoint=False, dtype=np.float32)
    quiet = tmp_path / "quiet.wav"  # biên độ 0,01 -> RMS ~ -43 dBFS: chỉ là nền phòng
    write_wav(quiet, 0.01 * np.sin(2 * np.pi * 220 * t), sr)
    loud = tmp_path / "loud.wav"    # biên độ 0,178 -> RMS ~ -18 dBFS: nhạc nền rõ
    write_wav(loud, 0.178 * np.sin(2 * np.pi * 220 * t), sr)

    # config.yaml thiếu khóa weak_background_volume: xuất MP4 phải dùng đúng mức 45% mà thanh trượt Web hiển thị
    vol, eff = background_level(quiet, {"background_volume": 1.0, "duck_background": True})
    assert vol == pytest.approx(0.45, abs=1e-6)
    assert eff["duck_background"] is False

    # Nhạc rõ: hạ về -24 dBFS (-6 dB ~ 0,50 lần), vẫn giữ ducking
    vol, eff = background_level(loud, {"background_volume": 1.0, "duck_background": True})
    assert vol == pytest.approx(0.50, abs=0.01)
    assert eff["duck_background"] is True

    assert background_level(quiet, {"normalize_background": False}) == (None, {"normalize_background": False})


# ---------------------------------------------------------------- dịch thủ công (manual / export / import)

def test_parse_manual_replies_multi_block_and_override():
    from dub.translate import parse_manual_replies

    raw = (
        'Đây là phần 1:\n```json\n[{"id": 1, "vi": "Câu một cũ"}, {"id": 2, "vi": "Câu hai"}]\n```\n'
        'Tiếp phần 2:\n[{"id": 3, "vi": "Câu ba"}]\n'
        'Sửa lại câu 1:\n{"id": 1, "vi": "Câu một mới"}\n'
    )
    got = parse_manual_replies(raw)
    assert got == {1: "Câu một mới", 2: "Câu hai", 3: "Câu ba"}


def test_export_and_import_manual_workflow_with_missing_recovery(tmp_path):
    import json
    from dub.translate import export_manual_prompt, import_manual_reply

    (tmp_path / "meta.json").write_text(json.dumps({"title": "Docker 101", "channel": "Dev", "duration": 12.0}),
                                        encoding="utf-8")
    sents = [
        {"id": 1, "start": 0.0, "end": 2.0, "text": "Hi developer."},
        {"id": 2, "start": 2.5, "end": 4.0, "text": "This is Docker."},
        {"id": 3, "start": 4.5, "end": 6.0, "text": "Let's go."},
    ]
    (tmp_path / "sentences.json").write_text(json.dumps(sents), encoding="utf-8")

    prompt_p, reply_p = export_manual_prompt(tmp_path, cli.ROOT)
    prompt_txt = prompt_p.read_text(encoding="utf-8")
    assert "Docker 101" in prompt_txt and "max_syllables" in prompt_txt and "Hi developer." in prompt_txt
    assert reply_p.exists() and reply_p.read_text(encoding="utf-8") == ""

    # ChatGPT trả thiếu câu 2 -> báo thiếu + tạo missing.txt, chưa ghi translated.json
    reply_p.write_text('```json\n[{"id": 1, "vi": "Chào lập trình viên."}, {"id": 3, "vi": "Bắt đầu thôi."}]\n```',
                       encoding="utf-8")
    res1 = import_manual_reply(tmp_path, cli.ROOT)
    assert res1["ok"] is False
    assert res1["missing"] == [2]
    assert res1["missing_file"].exists()
    miss_txt = res1["missing_file"].read_text(encoding="utf-8")
    miss_body = miss_txt.split("DANH SÁCH CÂU CẦN DỊCH:", 1)[1]
    assert '"id": 2' in miss_body and '"id": 1' not in miss_body and '"id": 3' not in miss_body
    assert not (tmp_path / "translated.json").exists()

    # Dán nối câu 2 xuống cuối reply.txt -> import thành công, giữ đúng start/end/en
    with open(reply_p, "a", encoding="utf-8") as f:
        f.write('\n[{"id": 2, "vi": "Đây là Docker."}]\n')
    res2 = import_manual_reply(tmp_path, cli.ROOT)
    assert res2["ok"] is True and res2["total"] == 3
    rows = read_json(tmp_path / "translated.json")
    assert [(r["id"], r["start"], r["end"], r["vi"]) for r in rows] == [
        (1, 0.0, 2.0, "Chào lập trình viên."),
        (2, 2.5, 4.0, "Đây là Docker."),
        (3, 4.5, 6.0, "Bắt đầu thôi."),
    ]
    assert (tmp_path / "out" / "vi_nhap.srt").exists()


def test_manual_provider_stages_pre_shorten_and_check(tmp_path, monkeypatch, capsys):
    from dub.align import pre_shorten
    from dub.utils import log

    cfg = {
        "mode": "long_tieng", "download": {}, "asr": {}, "segment": {},
        "translate": {"provider": "manual"}, "tts": {"engine": "vieneu"},
        "align": {"pre_shorten": True}, "separate": {}, "mix": {},
    }
    stages = cli.build_stages("https://youtu.be/dQw4w9WgXcQ", tmp_path, cfg)
    prof = next(s for s in stages if s.name == "profile")
    tr = next(s for s in stages if s.name == "translate")
    assert prof.enabled is False
    assert tr.sticky is True

    # pre_shorten không gọi LLM ở chế độ manual
    class BoomLLM:
        name = "boom"

        def generate(self, _p):
            raise AssertionError("manual mode must not call LLM")

    out = pre_shorten(tmp_path, [{"id": 1, "start": 0, "end": 1, "en": "x", "vi": "rất dài " * 20}],
                      SimpleNamespace(normalize=lambda x: x), {"pre_shorten": True}, {"provider": "manual"},
                      cli.ROOT, {}, client=BoomLLM())
    assert out == {}

    # dub check với --provider manual không cần GEMINI_API_KEY
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("translate:\n  provider: manual\ntts:\n  engine: vieneu\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    try:
        cli.cmd_check(SimpleNamespace(config=str(cfg_file), mode=None, keep_music=None,
                                      engine="vieneu", provider="manual"))
        printed = capsys.readouterr().out
    finally:
        log.handlers.clear()
    assert "[OK] Dịch thuật: thủ công" in printed


# ---------------------------------------------------------------- per-video readings & VieNeuEngine

def test_manual_readings_json_and_syllable_ranges(tmp_path):
    import json
    from dub.textnorm import normalize
    from dub.translate import export_manual_prompt, import_manual_reply, load_tts_readings

    (tmp_path / "meta.json").write_text(json.dumps({"title": "AI Talk", "channel": "Dev", "duration": 15.0}),
                                        encoding="utf-8")
    sents = [
        {"id": 1, "start": 0.0, "end": 5.0,
         "text": "And the analogy that I like to use is that your codebase is kind of like a garden."},
        {"id": 2, "start": 5.5, "end": 10.5, "text": "Thank you!"},
    ]
    (tmp_path / "sentences.json").write_text(json.dumps(sents), encoding="utf-8")

    prompt_p, reply_p = export_manual_prompt(tmp_path, cli.ROOT)
    txt = prompt_p.read_text(encoding="utf-8")
    assert '"min_syllables"' in txt and '"readings"' in txt
    body_lines = [json.loads(line) for line in txt.split("DANH SÁCH CÂU CẦN DỊCH:", 1)[1].strip().splitlines()]
    # Câu 1 (5s, 18 từ EN) phải yêu cầu min_syllables >= 14; câu 2 (5s, chỉ 2 từ EN) không bắt kéo dài vô lý
    assert body_lines[0]["min_syllables"] >= 14
    assert body_lines[1]["min_syllables"] <= 4

    reply_payload = {
        "readings": {"GrokBot": "gờ róc bót riêng", "useEffect": "diu i phếch"},
        "sentences": [
            {"id": 1, "vi": "Ví dụ dùng GrokBot và useEffect trong codebase."},
            {"id": 2, "vi": "Cảm ơn các bạn rất nhiều!"},
        ],
    }
    reply_p.write_text("```json\n" + json.dumps(reply_payload, ensure_ascii=False) + "\n```", encoding="utf-8")
    res = import_manual_reply(tmp_path, cli.ROOT)
    assert res["ok"] is True and res["readings_count"] == 2
    assert (tmp_path / "readings.json").exists()

    # readings.json riêng của video được ưu tiên cao nhất
    readings = load_tts_readings(cli.ROOT, work=tmp_path)
    norm = normalize("GrokBot và useEffect", readings, lowercase=True)
    assert norm == "gờ róc bót riêng và diu i phếch"


def test_vieneu_engine_mocked(tmp_path, monkeypatch):
    from dub.tts import VieNeuEngine, list_vieneu_voices

    # Danh sách giọng preset VieNeu đọc được trực tiếp không cần tải model
    voices = list_vieneu_voices("v3turbo")
    assert len(voices) >= 10
    assert any(name == "Trúc Ly" for name, _ in voices)

    # Kiểm thử VieNeuEngine: resample 48k -> 24k, batch + OOM tự chia đôi, giữ nguyên tiếng Anh + tách camelCase
    cfg = {
        "engine": "vieneu",
        "vieneu": {"mode": "v3turbo", "voice": "Trúc Ly", "batch_size": 4, "use_pronunciation_dict": False},
        "qc": {"duration_check": False, "whisper": False},
    }
    synth = Synth(cfg, tmp_path, tmp_path, [{"term": "React", "doc_la": "ri ắc"}])
    assert isinstance(synth.engine, VieNeuEngine)
    assert synth.engine.bilingual is True
    assert synth.normalize("Dùng useEffect trong React với 3.000 pull request") == (
        "Dùng use Effect trong React với ba nghìn pull request"
    )

    batches_seen = []
    oom_once = {"done": False}

    class FakeVieNeu:
        sample_rate = 48000
        backend = "pytorch"

        def infer_batch(self, texts, batch_size=None, **kw):
            batches_seen.append(list(texts))
            if len(texts) == 4 and not oom_once["done"]:
                oom_once["done"] = True
                raise RuntimeError("CUDA out of memory")
            return [0.2 * np.ones(48000 // 2, dtype=np.float32) for _ in texts]

        def infer(self, text, **kw):
            batches_seen.append([text])
            return 0.2 * np.ones(48000 // 2, dtype=np.float32)

        def close(self):
            pass

    synth.engine.tts = FakeVieNeu()
    monkeypatch.setattr(synth.engine, "load", lambda: None)
    jobs = [{"id": i, "text": f"Câu {i} về React", "speed": 1.0} for i in range(1, 5)]
    idx = synth.ensure(jobs)
    assert len(idx) == 4
    assert len(batches_seen[0]) == 4 and len(batches_seen[1]) == 2 and len(batches_seen[2]) == 2
    assert idx["1"]["duration"] == pytest.approx(0.5, abs=0.05)  # 48kHz 0.5s -> resampled 24kHz 0.5s

    # Kiểm tra CLI --engine vieneu --voice
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("tts:\n  engine: vieneu\n", encoding="utf-8")
    loaded = cli.load_config(cfg_file, SimpleNamespace(mode=None, keep_music=None, engine="vieneu",
                                                       voice="Trúc Ly", provider=None))
    assert loaded["tts"]["engine"] == "vieneu"
    assert loaded["tts"]["vieneu"]["voice"] == "Trúc Ly"


def test_ipa_phoneme_dict_loaded_and_passed_to_vieneu(tmp_path, monkeypatch):
    import json
    from dub.translate import load_ipa_phonemes
    from dub.tts import VieNeuEngine

    base_ipa = load_ipa_phonemes(cli.ROOT)
    assert base_ipa.get("py torch") == "pˈaɪ tˈɔːɹtʃ"
    assert base_ipa.get("giây ét") == "dʒˈeɪ ˈɛs"

    (tmp_path / "phonemes.json").write_text(json.dumps({"grokbot": "ɡɹˈɑːk bˈɑːt"}), encoding="utf-8")
    merged_ipa = load_ipa_phonemes(cli.ROOT, work=tmp_path)
    assert merged_ipa["grokbot"] == "ɡɹˈɑːk bˈɑːt"

    eng = VieNeuEngine({"vieneu": {"mode": "v3turbo", "voice": "Trúc Ly", "use_ipa_dict": True}}, cli.ROOT, tmp_path)
    assert eng.phoneme_dict.get("grokbot") == "ɡɹˈɑːk bˈɑːt"
    seen_kw = {}

    class DummyV3:
        sample_rate = 24000
        backend = "pytorch"

        def infer(self, text, **kw):
            seen_kw.update(kw)
            return 0.1 * np.ones(2400, dtype=np.float32)

        def close(self):
            pass

    eng.tts = DummyV3()
    monkeypatch.setattr(eng, "load", lambda: None)
    eng.synth("Dùng PyTorch ở xAI.")
    assert "phoneme_dict" in seen_kw and seen_kw["phoneme_dict"].get("py torch") == "pˈaɪ tˈɔːɹtʃ"


def test_manual_phonemes_ipa_expand_keys_and_audit_terms(tmp_path):
    import json
    from dub.translate import export_manual_prompt, import_manual_reply
    from dub.tts import audit_terms, expand_phoneme_keys

    (tmp_path / "meta.json").write_text(json.dumps({"title": "Python 100s", "channel": "Dev", "duration": 10.0}),
                                        encoding="utf-8")
    sents = [
        {"id": 1, "start": 0.0, "end": 4.0, "text": "Watch YouTube and install TensorFlow with pip."},
        {"id": 2, "start": 4.5, "end": 8.0, "text": "Check the URL for API docs."},
    ]
    (tmp_path / "sentences.json").write_text(json.dumps(sents), encoding="utf-8")

    # Khi engine=vieneu, export_manual_prompt yêu cầu khóa "phonemes" (IPA)
    prompt_p, reply_p = export_manual_prompt(tmp_path, cli.ROOT, engine="vieneu")
    ptxt = prompt_p.read_text(encoding="utf-8")
    assert '"phonemes"' in ptxt and "IPA" in ptxt

    # ChatGPT trả IPA kiểu từ điển Oxford có dấu /.../ và . -> import tự làm sạch & lưu phonemes.json
    payload = {
        "phonemes": {
            "YouTube": "/juː.ˈtuːb/",
            "TensorFlow": "/ˈtɛnsər.floʊ/",
            "pip": "[pˈɪp]",
            "URL": "jˌuːˌɑːɹˈɛl",
        },
        "sentences": [
            {"id": 1, "vi": "Xem YouTube và cài TensorFlow bằng gói pip."},
            {"id": 2, "vi": "Kiểm tra URL tài liệu API nhé."},
        ],
    }
    reply_p.write_text("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```", encoding="utf-8")
    res = import_manual_reply(tmp_path, cli.ROOT, engine="vieneu")
    assert res["ok"] is True and res["phonemes_count"] == 4
    saved = read_json(tmp_path / "phonemes.json")
    assert saved["YouTube"] == "juːˈtuːb"
    assert saved["TensorFlow"] == "ˈtɛnsɚfloʊ"
    assert saved["pip"] == "pˈɪp"

    # expand_phoneme_keys tự mở rộng khóa sea-g2p (YouTube -> you tube, TensorFlow -> tensor flow, URL -> u rờ lờ)
    expanded = expand_phoneme_keys(saved)
    assert expanded.get("you tube") == "juːˈtuːb"
    assert expanded.get("tensor flow") == "ˈtɛnsɚfloʊ"
    assert expanded.get("u rờ lờ") == "jˌuːˌɑːɹˈɛl"

    # audit_terms chạy nhanh không cần nạp model TTS và ghi terms_audit.json
    rep = audit_terms(tmp_path, cli.ROOT, {"engine": "vieneu", "vieneu": {"mode": "v3turbo"}}, preview=False)
    assert rep["total_terms"] >= 4
    assert (tmp_path / "terms_audit.json").exists()
    by_term = {it["term"].lower(): it for it in rep["items"]}
    assert "pip" in by_term and by_term["pip"]["ipas"] == ["pˈɪp"]
    assert "url" in by_term and "bị Việt hóa" not in by_term["url"]["flags"]


def test_load_ipa_phonemes_filters_redundant_oxford_but_keeps_real_fixes(tmp_path):
    import json
    from dub.translate import load_ipa_phonemes
    from dub.tts import expand_phoneme_keys
    from vieneu_utils.phonemize_text import phonemize_text_with_emotions

    # Mô phỏng phonemes.json sinh từ ChatGPT kiểu Oxford (như ở video RabbitMQ)
    (tmp_path / "phonemes.json").write_text(json.dumps({
        "CLI": "ˌsiː ɛl ˈaɪ",         # Oxford trùng âm với phonemes_en.csv -> phải giữ sˈiː ˈɛl ˈaɪ của CSV
        "file": "faɪl",               # Oxford thiếu trọng âm -> nhường sea-g2p gốc (fˈaɪl)
        "server": "ˈsɝvɚ",            # Oxford có ɝ OOV + sai vị trí ˈ -> nhường sea-g2p gốc (sˈɜːvɚ)
        "terminal": "ˈtɝmɪnəl",       # Oxford có ɝ OOV -> nhường sea-g2p gốc (tˈɜːmɪnəl)
        "Docker": "ˈdɑkɚ",            # Oxford -> nhường sea-g2p gốc (dˈɑːkɚ)
        "consume": "kənˈsuːm",        # Oxford -> nhường sea-g2p gốc (kənsˈuːm)
        "RabbitMQ": "ˈɹæbɪt ɛm kjuː", # Oxford trùng âm với phonemes_en.csv -> phải giữ ɹˈæbɪt ˈɛm kjˈuː của CSV
        "ActiveMQ": "ˈæktɪv ɛm kjuː", # Chưa có trong CSV & sea-g2p Việt hóa MQ -> PHẢI giữ lại!
        "CustomV": "ˈviːt",           # Khác hẳn âm gốc -> PHẢI giữ lại!
    }, ensure_ascii=False), encoding="utf-8")

    merged = load_ipa_phonemes(cli.ROOT, work=tmp_path)
    assert merged["cli"] == "sˈiː ˈɛl ˈaɪ"
    assert merged["rabbitmq"] == "ɹˈæbɪt ˈɛm kjˈuː"
    for redundant in ("file", "server", "terminal", "Docker", "consume"):
        assert redundant not in merged and redundant.lower() not in merged
    assert merged["ActiveMQ"] == "ˈæktɪv ɛm kjuː"
    assert merged["CustomV"] == "ˈviːt"

    # Kiểm chứng chuỗi IPA cuối cùng đưa vào VieNeu sạch hoàn toàn, không còn ɝ và CLI giữ chuẩn espeak
    pdict = expand_phoneme_keys(merged)
    ipa = phonemize_text_with_emotions(
        "RabbitMQ dùng CLI để đọc file trên server, terminal và Docker.",
        phoneme_dict=pdict,
    )
    assert "ɝ" not in ipa
    assert "sˈiː ˈɛl ˈaɪ" in ipa
    assert "fˈaɪl" in ipa
    assert "sˈɜːvɚ" in ipa
    assert "tˈɜːmɪnəl" in ipa
    assert "dˈɑːkɚ" in ipa


# ---------------------------------------------------------------- Giai đoạn 1-5: VAD, Smart Pause, Expand, Align 2-chiều & QC

def test_vad_snap_monotonic_classify_pause_and_smart_gap():
    from dub.vad import classify_pause, smart_min_gap, snap_segments_to_vad

    segs = [
        {"start": 1.00, "end": 3.00, "text": "Hello world.",
         "words": [{"start": 1.00, "end": 2.00, "word": " Hello"}, {"start": 2.05, "end": 3.00, "word": " world."}]},
        {"start": 3.08, "end": 5.00, "text": "Next part.",
         "words": [{"start": 3.08, "end": 4.00, "word": " Next"}, {"start": 4.05, "end": 5.00, "word": " part."}]},
    ]
    # Mép VAD đầu đoạn 1 sát 1.12 (dịch được), mép cuối đoạn 1 ở 3.15 (vượt next_start=3.08 -> không được dịch gây chồng lấn)
    vad_spans = [{"start": 1.12, "end": 3.15}, {"start": 3.16, "end": 4.90}]
    snapped = snap_segments_to_vad(segs, vad_spans, max_shift=0.25)
    assert snapped[0]["start"] == 1.12
    assert snapped[0]["end"] == 3.00  # bảo toàn đơn điệu, không vượt quá đoạn 2
    assert snapped[1]["start"] == 3.16
    assert snapped[1]["end"] == 4.90

    # Phân loại 4 bậc khoảng nghỉ
    assert classify_pause(0.10, "một cụm từ")[0] == "clause"
    assert classify_pause(0.22, "tuy nhiên,")[0] == "comma"
    assert classify_pause(0.40, "Xong câu này.")[0] == "sentence"
    assert classify_pause(0.95, "Hết ý này.")[0] == "topic_shift"

    # smart_min_gap tắt -> giữ nguyên min_gap; bật -> thích ứng theo dấu câu
    assert smart_min_gap("Hết ý.", 1.0, {"min_gap": 0.12, "smart_pause": False}) == 0.12
    assert smart_min_gap("Hết ý.", 1.0, {"min_gap": 0.12, "smart_pause": True}) >= 0.45
    assert smart_min_gap("cụm từ", 0.25, {"min_gap": 0.12, "smart_pause": True}) <= 0.15


def test_translate_expand_and_manual_duration_retranslate(tmp_path):
    import json
    from dub.translate import expand, export_duration_retranslate

    calls = []

    class FakeExpandLLM:
        name = "fake-expand"

        def generate(self, prompt: str) -> str:
            calls.append(prompt)
            return json.dumps([{"id": 1, "vi": "API cung cấp một cơ chế để các ứng dụng phần mềm giao tiếp với nhau."}])

    items = [{
        "id": 1, "en": "An API provides a mechanism for software applications to communicate with each other.",
        "vi": "API giúp ứng dụng giao tiếp.",
        "actual_sec": 2.0, "target_sec": 5.0, "min_syllables": 16, "max_syllables": 24,
    }]
    out = expand(FakeExpandLLM(), items, {"tone": "giải thích"}, cli.ROOT / "prompts")
    assert out[1].startswith("API cung cấp")
    assert "actual_sec" in calls[0] and "target_sec" in calls[0] and "TUYỆT ĐỐI KHÔNG bịa thêm" in calls[0]

    re_path = export_duration_retranslate(tmp_path, [{**items[0], "action": "expand", "ratio": 0.40}])
    assert re_path.exists()
    txt = re_path.read_text(encoding="utf-8")
    assert 'action="expand" (quá ngắn)' in txt and '"target_sec": 5.0' in txt


def test_align_run_two_way_llm_qc_report_and_cli(tmp_path, monkeypatch, capsys):
    import json
    from dub import align, llm, tts
    from dub.utils import log, write_wav

    work = tmp_path / "dQw4w9WgXcQ"
    work.mkdir()
    (work / "meta.json").write_text(json.dumps({"duration": 20.0}), encoding="utf-8")
    (work / "profile.json").write_text(json.dumps({"tone": "kỹ thuật"}), encoding="utf-8")
    rows = [
        # Câu 1: slot 6s, 10 từ EN nhưng bản dịch ban đầu quá ngắn -> kích hoạt expand
        {"id": 1, "start": 0.0, "end": 6.0,
         "en": "An application programming interface allows two software components to communicate cleanly.",
         "vi": "API giúp kết nối."},
        # Câu 2: slot 2s, bản dịch ban đầu quá dài -> kích hoạt shorten
        {"id": 2, "start": 6.4, "end": 8.4,
         "en": "Requests carry headers and body.",
         "vi": "Mỗi yêu cầu gửi đi đều mang theo rất nhiều thông tin tiêu đề và phần nội dung dữ liệu rất chi tiết phức tạp."},
    ]
    (work / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    # Mock Synth: tạo wav thật có thời lượng tỷ lệ theo số từ (0.35s/từ)
    class FakeSynth:
        def __init__(self, cfg_tts, root, work, readings):
            self.work = work

        def normalize(self, text):
            return text

        def ensure(self, jobs):
            tts_dir = self.work / "tts"
            tts_dir.mkdir(exist_ok=True)
            idx = {}
            for j in jobs:
                n_words = max(1, len(j["text"].split()))
                dur = round(n_words * 0.35, 3)
                wav = np.zeros(int(dur * 24000), dtype=np.float32)
                write_wav(tts_dir / f"{j['id']:04d}.wav", wav, 24000)
                idx[str(j["id"])] = {"duration": dur, "syllables": n_words, "speed": 1.0, "cer": 0.02, "max_gap": 0.1}
            (tts_dir / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            return idx

    seen_modes = []
    short_calls = {"n": 0}

    class FakeTwoWayLLM:
        name = "fake-two-way"

        def generate(self, prompt: str) -> str:
            if "VIẾT ĐẦY ĐỦ HƠN" in prompt:
                seen_modes.append("expand")
                return json.dumps([{"id": 1, "vi": "Giao diện lập trình ứng dụng cho phép hai thành phần phần mềm giao tiếp mượt mà với nhau."}])
            seen_modes.append("shorten")
            short_calls["n"] += 1
            if short_calls["n"] == 1:
                # Vòng 1 vẫn hơi dài -> kiểm chứng cơ chế tự thử lại vòng 2
                return json.dumps([{"id": 2, "vi": "Yêu cầu chứa tiêu đề và dữ liệu chi tiết."}])
            return json.dumps([{"id": 2, "vi": "Yêu cầu gồm tiêu đề."}])

    monkeypatch.setattr(tts, "Synth", FakeSynth)
    monkeypatch.setattr(llm, "make_client", lambda _cfg: FakeTwoWayLLM())

    cfg_align = {
        "syllables_per_second": 4.5, "expand_ratio": 0.75, "slow_ratio": 0.90,
        "min_atempo": 0.90, "max_speed": 1.15, "hard_max_speed": 1.45,
        "max_spill": 0.30, "smart_pause": True, "min_gap": 0.18, "qc_retries": 3,
    }
    align.run(work, cfg_align, {"engine": "vieneu", "qc": {}}, {"provider": "gemini"}, cli.ROOT)

    assert "expand" in seen_modes and seen_modes.count("shorten") == 2
    assert (work / "qc_report.json").exists()
    qc = read_json(work / "qc_report.json")
    assert qc["total"] == 2
    assert qc["overlap_count"] == 0
    assert qc["passed"] == 2

    # Kiểm thử lệnh CLI qc-report (đọc báo cáo đã lưu và --recompute)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(f"work_dir: {tmp_path.as_posix()}\ntranslate:\n  provider: manual\ntts:\n  engine: vieneu\n",
                        encoding="utf-8")
    try:
        rc = cli.cmd_qc_report(SimpleNamespace(
            config=str(cfg_file), verbose=False, mode=None, keep_music=None,
            engine=None, voice=None, provider=None, source="dQw4w9WgXcQ", all=False, recompute=True,
        ))
        out = capsys.readouterr().out
    finally:
        log.handlers.clear()
    assert rc == 0
    assert "QC tự động: đạt 2/2 câu" in out


def test_whisper_qc_fast_beam_and_skips_ultra_short_utterances(tmp_path):
    from dub.tts import Listener, Synth

    seen_calls = []

    class FakeWhisperModel:
        def transcribe(self, path, **kw):
            seen_calls.append((Path(path).name, kw))
            return [SimpleNamespace(text="Xin chào các bạn hôm nay")], None

    # Listener mặc định dùng beam_size=1 và without_timestamps=True
    lst = Listener("large-v3-turbo")
    lst.model = FakeWhisperModel()
    out_txt = lst.transcribe(tmp_path / "sample.wav")
    assert "Xin chào" in out_txt
    assert seen_calls[-1][1]["beam_size"] == 1
    assert seen_calls[-1][1]["without_timestamps"] is True

    # Synth._listen bỏ qua câu < 3 âm tiết (vd "Vậy...") để tránh lặp retry CER vô ích
    seen_calls.clear()
    cfg = {"engine": "vieneu", "qc": {"duration_check": False, "whisper": True, "min_whisper_syllables": 3}}
    synth = Synth(cfg, cli.ROOT, tmp_path, [])
    synth.listener.model = FakeWhisperModel()
    synth.listener.unload = lambda: None
    synth.engine.unload = lambda: None
    p1, p2 = tmp_path / "0001.wav", tmp_path / "0002.wav"
    p1.write_bytes(b"RIFF")
    p2.write_bytes(b"RIFF")
    idx = {
        "1": {"text": "Vậy...", "syllables": 1, "duration": 0.3},
        "2": {"text": "Xin chào các bạn hôm nay", "syllables": 6, "duration": 1.3},
    }
    synth._listen([{"id": 1}, {"id": 2}], idx, {1: p1, 2: p2})
    assert [c[0] for c in seen_calls] == ["0002.wav"]
    assert "cer" not in idx["1"] and "cer" in idx["2"]


def test_export_qc_fix_prompt_apply_partial_and_cli_fix_qc(tmp_path):
    from dub.translate import apply_partial_reply, export_qc_fix_prompt
    from dub.tts import text_hash
    from dub.utils import log

    work = tmp_path / "dQw4w9WgXcQ"
    (work / "tts").mkdir(parents=True)
    (work / "meta.json").write_text(json.dumps({"title": "Demo Talk", "duration": 20.0}), encoding="utf-8")
    rows = [
        {"id": 1, "start": 0.0, "end": 6.0, "en": "Long explanation about APIs.", "vi": "Câu một quá ngắn.",
         "pause_type": "sentence"},
        {"id": 2, "start": 6.2, "end": 8.0, "en": "Quick note.", "vi": "Câu hai quá dài vượt tốc độ."},
        {"id": 3, "start": 8.5, "end": 11.0, "en": "Use PyTorch now.", "vi": "Dùng PyTorch ngay nhé."},
        {"id": 4, "start": 11.5, "end": 14.0, "en": "All good.", "vi": "Câu bốn đạt chuẩn."},
    ]
    write_json(work / "translated.json", rows)
    write_json(work / "shortened.json", {"2": {"src": text_hash("Câu hai quá dài vượt tốc độ."), "vi": "Câu hai rút gọn cũ."}})
    write_json(work / "phonemes.json", {"API": "ˌeɪpˌiːˈaɪ"})
    write_json(work / "tts" / "index.json", {
        "1": {"duration": 2.5, "syllables": 12, "speed": 1.0},
        "2": {"duration": 2.6, "syllables": 12, "speed": 1.0},
        "3": {"duration": 2.1, "syllables": 10, "speed": 1.0, "cer": 0.55, "heard": "Dùng bay tót ngay nhé"},
        "4": {"duration": 2.3, "syllables": 10, "speed": 1.0},
    })
    write_json(work / "qc_report.json", {
        "total": 4, "passed": 1, "failed": 3, "pass_rate": 25.0,
        "segments": [
            {"id": 1, "ratio": 0.42, "manual_review": True, "issues": ["im lặng dư thừa 1800ms > 500ms"]},
            {"id": 2, "ratio": 1.44, "manual_review": True, "issues": ["tốc độ x1.35 ngoài [0.90, 1.15]"]},
            {"id": 3, "ratio": 0.84, "manual_review": True, "issues": ["CER 0.55 > 0.35"]},
            {"id": 4, "ratio": 0.92, "manual_review": False, "issues": []},
        ],
    })

    # 1. Export prompt chỉ chứa đúng 3 câu trượt QC với đúng action và tts_heard
    exp = export_qc_fix_prompt(work, cli.ROOT, align_cfg={"syllables_per_second": 4.5})
    assert exp["count"] == 3 and exp["flagged_ids"] == [1, 2, 3]
    txt = exp["prompt_text"]
    assert '"action": "expand"' in txt
    assert '"action": "shorten"' in txt
    assert '"action": "rewrite_pronounce"' in txt
    assert "Dùng bay tót ngay nhé" in txt
    assert '"id": 4' not in txt

    # 2. Apply partial JSON: chỉ cập nhật 3 câu, giữ nguyên câu 4 + pause_type câu 1, gộp thêm IPA mới, xóa shortened cũ câu 2
    partial = json.dumps({
        "phonemes": {"PyTorch": "/ˈpaɪ.tɔːrtʃ/"},
        "sentences": [
            {"id": 1, "vi": "Câu một đã được diễn đạt đầy đủ hơn nhiều cho vừa khung."},
            {"id": 2, "vi": "Câu hai gọn gàng."},
            {"id": 999, "vi": "ID lạ phải bị bỏ qua."},
        ],
    }, ensure_ascii=False)
    res = apply_partial_reply(work, cli.ROOT, partial)
    assert res["updated"] == 2 and res["updated_ids"] == [1, 2]
    assert res["ignored_ids"] == [999]
    assert res["phonemes_added"] == 1
    new_rows = {r["id"]: r for r in read_json(work / "translated.json")}
    assert new_rows[1]["vi"].startswith("Câu một đã được diễn đạt") and new_rows[1]["pause_type"] == "sentence"
    assert new_rows[2]["vi"] == "Câu hai gọn gàng."
    assert new_rows[4]["vi"] == "Câu bốn đạt chuẩn."
    assert "2" not in read_json(work / "shortened.json")
    ph = read_json(work / "phonemes.json")
    assert ph["API"] == "ˌeɪpˌiːˈaɪ" and "PyTorch" in ph

    # 3. Kiểm thử lệnh CLI fix-qc (xuất prompt & --apply)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(f"work_dir: {tmp_path.as_posix()}\ntranslate:\n  provider: manual\ntts:\n  engine: vieneu\n",
                        encoding="utf-8")
    try:
        rc1 = cli.cmd_fix_qc(SimpleNamespace(
            config=str(cfg_file), verbose=False, mode=None, keep_music=None,
            engine=None, voice=None, provider=None, source="dQw4w9WgXcQ", reply=None,
            clip=False, apply=False, run=False,
        ))
        assert rc1 == 0 and (work / "manual" / "qc_fix_prompt.txt").exists()
        (work / "manual" / "qc_fix_reply.txt").write_text('[{"id": 3, "vi": "Dùng PyTorch ngay bây giờ nhé."}]', encoding="utf-8")
        rc2 = cli.cmd_fix_qc(SimpleNamespace(
            config=str(cfg_file), verbose=False, mode=None, keep_music=None,
            engine=None, voice=None, provider=None, source="dQw4w9WgXcQ", reply=None,
            clip=False, apply=True, run=False,
        ))
        assert rc2 == 0
    finally:
        for h in list(log.handlers):
            h.close()
        log.handlers.clear()
    assert {r["id"]: r["vi"] for r in read_json(work / "translated.json")}[3] == "Dùng PyTorch ngay bây giờ nhé."
