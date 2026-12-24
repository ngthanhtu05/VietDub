import json
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from dub import asr, cli
from dub.utils import read_json, write_wav
from dub.web import JobManager, create_app, list_projects

# ---------------------------------------------------------------- Phần A.1: separate trước asr + vocals.wav

def test_separate_runs_before_asr_and_asr_prefers_vocals(tmp_path, monkeypatch):
    # Thứ tự khâu chuẩn: separate phải đứng trước asr (và ngay sau download)
    assert cli.STAGE_NAMES.index("download") < cli.STAGE_NAMES.index("separate") < cli.STAGE_NAMES.index("asr")

    (tmp_path / "stems").mkdir()
    (tmp_path / "stems" / "vocals.wav").write_bytes(b"RIFF")
    cfg = {
        "mode": "long_tieng", "download": {}, "asr": {"use_vocals": True}, "segment": {},
        "translate": {}, "tts": {},
        "align": {}, "prosody": {}, "separate": {}, "mix": {},
    }
    stages = cli.build_stages("https://youtu.be/dQw4w9WgXcQ", tmp_path, cfg)
    names = [s.name for s in stages]
    assert names.index("separate") < names.index("asr")
    asr_stage = next(s for s in stages if s.name == "asr")
    assert (tmp_path / "stems" / "vocals.wav") in asr_stage.inputs

    # Kiểm chứng asr.run() nạp Whisper trên stems/vocals.wav khi file này tồn tại
    (tmp_path / "meta.json").write_text(json.dumps({"duration": 5.0, "title": "Demo"}), encoding="utf-8")
    write_wav(tmp_path / "audio.wav", np.zeros(16000, dtype=np.float32), 16000)
    write_wav(tmp_path / "stems" / "vocals.wav", np.zeros(16000, dtype=np.float32), 16000)
    seen_audio = []

    def fake_transcribe(model, audio, cfg_asr, initial_prompt=None):
        seen_audio.append(audio.name)
        return {"language": "en", "duration": 5.0, "segments": []}

    monkeypatch.setattr(asr, "load_whisper", lambda *a, **k: object())
    monkeypatch.setattr(asr, "_transcribe", fake_transcribe)
    asr.run(tmp_path, {"use_human_subtitles": False, "use_vocals": True, "vad": {"enabled": False}})
    assert seen_audio == ["vocals.wav"]
    saved = read_json(tmp_path / "asr.json")
    assert saved["audio_source"] == "vocals.wav"


def test_web_ui_endpoints_and_preview_mix(tmp_path):
    from fastapi.testclient import TestClient

    work_root = tmp_path / "work"
    vid = "dQw4w9WgXcQ"
    w = work_root / vid
    (w / "out").mkdir(parents=True)
    (w / "meta.json").write_text(json.dumps({"title": "Demo Talk", "channel": "Dev", "duration": 10.0}), encoding="utf-8")
    rows = [{"id": 1, "start": 0.0, "end": 3.0, "en": "Hello API.", "vi": "Chào API."}]
    (w / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (w / "timeline.json").write_text(json.dumps([{"id": 1, "start": 0.0, "duration": 2.8, "speed": 1.0}]), encoding="utf-8")
    sr = 24000
    t = np.linspace(0, 4.0, 4 * sr, endpoint=False, dtype=np.float32)
    write_wav(w / "vi_voice.wav", 0.25 * np.sin(2 * np.pi * 440 * t), sr)
    write_wav(w / "audio.wav", 0.15 * np.sin(2 * np.pi * 220 * t), sr)

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "work_dir: work\nmode: thuyet_minh\ntts:\n  vieneu:\n    voice: Hải Đăng\nmix:\n  original_volume: 0.25\n",
        encoding="utf-8",
    )

    assert len(list_projects(work_root)) == 1
    app = create_app(config_path=cfg_file, root=tmp_path)
    client = TestClient(app)

    # Trang chủ HTML
    r_idx = client.get("/")
    assert r_idx.status_code == 200 and "VietDub Studio" in r_idx.text
    # Hai lối vào biên tập luôn có trong Studio, kể cả khi chưa có báo cáo QC.
    assert r_idx.text.count('aria-controls="tab-sentences"') == 2
    assert 'aria-controls="qcFixPanel"' in r_idx.text and "Sửa bằng AI" in r_idx.text

    # Bootstrap & danh sách dự án
    r_boot = client.get("/api/bootstrap")
    assert r_boot.status_code == 200
    boot = r_boot.json()
    assert boot["projects"][0]["id"] == vid and len(boot["voices"]) >= 10

    # Chi tiết dự án & bảo vệ path traversal
    assert client.get(f"/api/project/{vid}").status_code == 200
    assert client.get("/api/project/..bad..").status_code == 404

    # Nghe thử nhanh 15 giây (preview-mix thật bằng FFmpeg) trước khi đổi lời.
    preview = {"start": 0, "duration": 3, "mode": "thuyet_minh", "original_volume": 0.4}
    r_prev = client.post(f"/api/project/{vid}/preview-mix", json=preview)
    assert r_prev.status_code == 200 and r_prev.json()["ok"] is True
    assert r_prev.json()["full_track_measured"] is True
    mp3 = w / "out/preview_mix.mp3"
    before = mp3.stat().st_mtime_ns

    # Sửa câu dịch inline & sao lưu translated.prev.json
    r_save = client.post(f"/api/project/{vid}/sentences", json={"updates": {"1": "Xin chào API nhé."}})
    assert r_save.status_code == 200 and r_save.json()["changed"] == 1
    assert read_json(w / "translated.json")[0]["vi"] == "Xin chào API nhé."
    assert (w / "translated.prev.json").exists()

    assert client.post(f"/api/project/{vid}/preview-mix", json=preview).status_code == 400
    assert mp3.stat().st_mtime_ns == before


@pytest.mark.parametrize("path", ["/api/config", "/api/project/demo/config"])
def test_invalid_audio_settings_leave_defaults_and_project_untouched(tmp_path, path):
    from fastapi.testclient import TestClient

    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\nmix:\n  original_volume: 0.12\n", encoding="utf8")
    project = tmp_path / "work/demo/project.json"
    project.parent.mkdir(parents=True)
    project.write_text('{"natural_reading": false}', encoding="utf8")
    before = cfg.read_bytes(), project.read_bytes()
    with TestClient(create_app(cfg, tmp_path)) as client:
        for key, value in (("natural_reading", "false"), ("dynamic_timeline", 1), ("prosody_enabled", []),
                           ("original_volume", "NaN"), ("background_volume", "lỗi"),
                           ("weak_background_volume", True), ("original_volume", "-Infinity")):
            res = client.post(path, json={"mode": "thuyet_minh", key: value})
            assert res.status_code == 400 and key in res.json()["detail"]
            assert (cfg.read_bytes(), project.read_bytes()) == before


def test_configuration_version_and_scope_protect_saved_values(tmp_path):
    from fastapi.testclient import TestClient
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\nmix:\n  original_volume: 0.12\n", encoding="utf8")
    w = tmp_path / "work/demo"
    w.mkdir(parents=True)
    url = "/api/project/demo"
    with TestClient(create_app(cfg, tmp_path)) as client:
        data = client.get(url).json()
        guard = {"revision": data["config_revision"], "draft_scope": data["draft_scope"]}
        res = client.post(url + "/config", json={**guard, "natural_reading": True})
        assert res.is_success and res.json()["revision"] != guard["revision"]
        assert client.post(url + "/config", json={**guard, "original_volume": .2}).status_code == 409
        assert client.post(url + "/config", json={"draft_scope": "foreign", "original_volume": .2}).status_code == 409
        assert read_json(w / "project.json") == {"natural_reading": True}
        before = client.get(url).json()["config_revision"]
        defaults = client.get("/api/bootstrap").json()["config_revision"]
        client.post("/api/config", json={"original_volume": .36}).raise_for_status()
        assert client.post("/api/config", json={"revision": defaults, "original_volume": .1}).status_code == 409
        assert client.get("/api/bootstrap").json()["config"]["original_volume"] == .36
        assert client.post(url + "/config", json={"revision": before, "original_volume": .2}).status_code == 409


def test_short_mix_validates_decoded_audio_before_replacement(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from dub import web
    from dub.utils import write_json
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\nmode: thuyet_minh\n", encoding="utf8")
    w = tmp_path / "work/demo"
    write_json(w / "meta.json", {"duration": 4})
    for name in ("audio.wav", "vi_voice.wav"):
        write_wav(w / name, .1 * np.sin(.13 * np.arange(16000 * 4)), 16000)
    with TestClient(create_app(cfg, tmp_path)) as client:
        url = "/api/project/demo/preview-mix"
        for start, length in [(0, 4), (3, 1)]:
            res = client.post(url, json={"start": start, "duration": 15})
            assert res.is_success and res.json()["duration"] == pytest.approx(length, abs=.02)
        clip = w / "out/preview_mix.mp3"
        saved = clip.read_bytes(), clip.stat().st_mtime_ns
        for start in (-1, 4, 15, "NaN"):
            assert client.post(url, json={"start": start}).status_code == 400
        monkeypatch.setattr(web, "decode_audio", lambda *a: np.empty(0))
        assert client.post(url, json={"start": 1}).status_code == 400
        assert saved == (clip.read_bytes(), clip.stat().st_mtime_ns)


def test_web_save_config_keeps_comments(tmp_path):
    from fastapi.testclient import TestClient

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "# Cấu hình chính\n"
        "work_dir: work\n"
        "# Chế độ trộn\n"
        "mode: long_tieng  # long_tieng | thuyet_minh\n"
        "tts:\n"
        "  vieneu:\n"
        "    voice: \"Hải Đăng\"       # giọng mặc định\n"
        "mix:\n"
        "  original_volume: 0.65   # âm gốc\n"
        "  sample_rate: 48000\n"
        "align:\n"
        "  dynamic_timeline: true  # GĐ 6\n",
        encoding="utf-8",
    )
    (tmp_path / "work").mkdir()
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))
    r = client.post("/api/config", json={
        "mode": "thuyet_minh", "voice": "Trúc Ly", "original_volume": 0.3, "background_volume": 0.9,
        "dynamic_timeline": False, "prosody_enabled": False,
    })
    assert r.status_code == 200

    text = cfg_file.read_text(encoding="utf-8")
    for comment in ("# Cấu hình chính", "# Chế độ trộn", "# long_tieng | thuyet_minh", "# giọng mặc định",
                    "# âm gốc", "# GĐ 6"):
        assert comment in text
    data = yaml.safe_load(text)
    assert data["mode"] == "thuyet_minh"
    assert data["tts"]["vieneu"]["voice"] == "Trúc Ly"
    assert data["mix"] == {"original_volume": 0.3, "sample_rate": 48000, "background_volume": 0.9}
    assert data["align"]["dynamic_timeline"] is False
    assert data["prosody"]["enabled"] is False


def test_update_yaml_text_only_touches_key_at_the_right_level():
    from dub.web import update_yaml_text

    text = "align:\n  qc:\n    max_speed: 1.15  # QC\n  max_speed: 1.15  # căn thời gian\n"
    out = update_yaml_text(text, [(("align", "max_speed"), 1.2)])
    assert yaml.safe_load(out) == {"align": {"qc": {"max_speed": 1.15}, "max_speed": 1.2}}
    assert "# QC" in out and "# căn thời gian" in out


def test_web_security_media_lock_flag_injection_play_file_and_favicon(tmp_path):
    import sys

    from fastapi.testclient import TestClient

    work_root = tmp_path / "work"
    vid = "proj_abc"
    w = work_root / vid
    sibling = work_root / (vid + "_secret")
    (w / "out").mkdir(parents=True)
    (w / "tts").mkdir()
    (w / "tts_fit").mkdir()
    (sibling / "out").mkdir(parents=True)
    (sibling / "out" / "leak.txt").write_text("SECRET", encoding="utf-8")
    (w / "meta.json").write_text(json.dumps({"title": "Sec Test", "duration": 5.0}), encoding="utf-8")
    (w / "run.log").write_text("internal log", encoding="utf-8")
    (w / "translated.json").write_text(json.dumps([{"id": 1, "start": 0.0, "end": 2.0, "en": "Hi", "vi": "Chào"}]),
                                       encoding="utf-8")
    (w / "timeline.json").write_text(json.dumps([{"id": 1, "start": 0.0, "duration": 1.8, "file": "tts_fit/0001.prosody.wav"}]),
                                     encoding="utf-8")
    (w / "tts" / "0001.wav").write_bytes(b"RIFF")
    (w / "tts_fit" / "0001.prosody.wav").write_bytes(b"RIFF")
    (w / "out" / "ok.txt").write_text("ok", encoding="utf-8")

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nmode: long_tieng\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))

    # 1. Favicon tồn tại
    assert client.get("/favicon.ico").status_code == 200

    # 2. Chặn prefix path traversal (%2e%2e) sang thư mục anh em cùng tiền tố và chặn file ngoài thư mục media
    assert client.get(f"/api/media/{vid}/out/%2e%2e/%2e%2e/{vid}_secret/out/leak.txt").status_code == 404
    assert client.get(f"/api/media/{vid}/meta.json").status_code == 403
    assert client.get(f"/api/media/{vid}/run.log").status_code == 403
    assert client.get(f"/api/media/{vid}/out/ok.txt").status_code == 200
    assert client.get(f"/api/media/{vid}/tts_fit/0001.prosody.wav").status_code == 200

    # 3. Chặn source bắt đầu bằng '-' (flag injection)
    assert client.post("/api/jobs/run", json={"action": "run", "source": "--config"}).status_code == 400

    # 4. play_file ưu tiên file đã xử lý trong timeline (tts_fit/*.wav) thay vì tts thô
    proj = client.get(f"/api/project/{vid}").json()
    assert proj["rows"][0]["play_file"] == "tts_fit/0001.prosody.wav"

    # 5. work_lock chặn ghi translated.json khi có tiến trình khác đang giữ khóa -> trả 409
    holder = subprocess.Popen(
        [sys.executable, "-c",
         ("import sys, time; from pathlib import Path; from dub.utils import work_lock\n"
         "with work_lock(Path(sys.argv[1])):\n"
         "    print('LOCKED', flush=True); time.sleep(10)"),
         str(w)],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "LOCKED"
        r_lock = client.post(f"/api/project/{vid}/sentences", json={"updates": {"1": "Sửa lúc đang khóa"}})
        assert r_lock.status_code == 409
    finally:
        holder.terminate()
        holder.wait(timeout=5)


def test_web_qc_fix_prompt_and_apply_partial_endpoints(tmp_path):
    from fastapi.testclient import TestClient

    work_root = tmp_path / "work"
    vid = "qc_vid01"
    w = work_root / vid
    (w / "out").mkdir(parents=True)
    (w / "meta.json").write_text(json.dumps({"title": "QC Talk", "duration": 12.0}), encoding="utf-8")
    rows = [
        {"id": 1, "start": 0.0, "end": 5.0, "en": "Sentence one needs more detail.", "vi": "Câu một ngắn."},
        {"id": 2, "start": 5.2, "end": 8.0, "en": "Sentence two ok.", "vi": "Câu hai đạt chuẩn."},
    ]
    (w / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (w / "qc_report.json").write_text(json.dumps({
        "total": 2, "passed": 1, "failed": 1, "pass_rate": 50.0,
        "segments": [
            {"id": 1, "ratio": 0.5, "manual_review": True, "issues": ["im lặng dư thừa 1200ms > 500ms"]},
            {"id": 2, "ratio": 0.95, "manual_review": False, "issues": []},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nmode: long_tieng\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))

    # Tạo MP4 không xóa cảnh báo và việc chỉ mở bảng không tạo lại yêu cầu sửa lời.
    for exported in (False, True):
        if exported:
            (w / "out/dubbed.mp4").write_bytes(b"mp4")
        project = client.get(f"/api/project/{vid}").json()
        assert project["flags"]["has_dubbed"] is exported
        assert [r["passed"] for r in project["rows"]] == [False, True]
        assert [r["id"] for r in project["rows"] if r["manual_review"]] == [1]
        assert client.get("/api/bootstrap").json()["projects"][0]["qc_failed"] == 1
    assert client.get(f"/api/project/{vid}/qc-fix-prompt").status_code == 405
    assert not (w / "manual/qc_request.json").exists()
    r_pr = client.post(f"/api/project/{vid}/qc-fix-prompt", json={})
    assert r_pr.status_code == 200
    pr = r_pr.json()
    assert pr["count"] == 1 and pr["flagged_ids"] == [1]
    assert '"action": "expand"' in pr["prompt_text"]

    r_ap = client.post(f"/api/project/{vid}/apply-partial", json={
        "reply_text": '{"phonemes": {"Claude": "klˈɔːd"}, "sentences": [{"id": 1, "vi": "Câu một đã bổ sung đầy đủ ý cho khớp khung thời gian."}]}'
    })
    assert r_ap.status_code == 200
    ap = r_ap.json()
    assert ap["ok"] is True and ap["updated"] == 1 and ap["phonemes_added"] == 1
    saved = read_json(w / "translated.json")
    assert saved[0]["vi"].startswith("Câu một đã bổ sung")
    assert saved[1]["vi"] == "Câu hai đạt chuẩn."
    assert read_json(w / "phonemes.json")["Claude"] == "klˈɔːd"


def test_per_project_config_cli_web_and_speaker_gender_detection(tmp_path):
    from fastapi.testclient import TestClient

    from dub.prosody import infer_speaker_gender
    from dub.tts import list_vieneu_voices_meta

    # 1. Suy luận giới tính diễn giả bảo thủ & tra cứu giới tính giọng VieNeu
    assert infer_speaker_gender(215.1) == "female"
    assert infer_speaker_gender(118.0) == "male"
    assert infer_speaker_gender(155.0) is None
    voices = {v["name"]: v["gender"] for v in list_vieneu_voices_meta()}
    assert voices["Hải Đăng"] == "male"
    assert voices["Trúc Ly"] == "female"

    # 2. Thứ tự ưu tiên cấu hình theo từng video: CLI > project.json > config.yaml
    work_root = tmp_path / "work"
    vid = "proj_cfg01"
    w = work_root / vid
    (w / "out").mkdir(parents=True)
    (w / "meta.json").write_text(json.dumps({"title": "Female Speaker Talk", "duration": 60.0}), encoding="utf-8")
    (w / "prosody.json").write_text(json.dumps({
        "enabled": True,
        "baseline": {"median_f0_hz": 212.0, "median_energy_db": -28.0, "median_wps": 3.5},
        "style_counts": {"neutral": 1},
        "segments": {},
    }), encoding="utf-8")

    cli.save_project_config(w, {"voice": "Trúc Ly", "mode": "long_tieng", "weak_background_volume": 0.35})
    cfg_base = {"mode": "thuyet_minh", "tts": {"vieneu": {"voice": "Hải Đăng"}}, "mix": {}}
    cli.apply_project_config(cfg_base, w, SimpleNamespace(mode=None, voice=None))
    assert cfg_base["mode"] == "long_tieng"
    assert cfg_base["tts"]["vieneu"]["voice"] == "Trúc Ly"
    assert cfg_base["mix"]["weak_background_volume"] == 0.35

    # Cờ CLI --voice ghi đè và tự lưu vào project.json
    cfg_cli = {"mode": "thuyet_minh", "tts": {"vieneu": {"voice": "Ngọc Huyền"}}, "mix": {}}
    cli.apply_project_config(cfg_cli, w, SimpleNamespace(mode=None, voice="Ngọc Huyền"))
    assert cli.load_project_config(w)["voice"] == "Ngọc Huyền"

    # 3. Web UI /api/project/{vid} trả về speaker_gender + project_config và /api/project/{vid}/config lưu riêng
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nmode: long_tieng\ntts:\n  vieneu:\n    voice: Hải Đăng\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))

    r_boot = client.get("/api/bootstrap").json()
    assert any(v["name"] == "Trúc Ly" and v["gender"] == "female" for v in r_boot["voices"])

    r_proj = client.get(f"/api/project/{vid}").json()
    assert r_proj["speaker_gender"] == "female"
    assert r_proj["project_config"]["voice"] == "Ngọc Huyền"
    assert r_proj["project_config"]["has_override"] is True

    r_save = client.post(f"/api/project/{vid}/config", json={"voice": "Trúc Ly", "mode": "long_tieng"})
    assert r_save.status_code == 200 and r_save.json()["project_config"]["voice"] == "Trúc Ly"
    assert client.get(f"/api/project/{vid}").json()["project_config"]["voice"] == "Trúc Ly"


def test_delete_project_clean_isolated_lock_safe_cli_and_web(tmp_path, monkeypatch):
    import stat
    import sys

    from fastapi.testclient import TestClient

    from dub.utils import WorkLockError, delete_project

    work_root = tmp_path / "work"
    vid_del = "vid_alpha01"
    vid_prefix = "vid_alpha01_keep"
    vid_other = "vid_beta02"
    rate_dir = work_root / "_rate"
    external_src = tmp_path / "external_source.mp4"
    external_src.write_bytes(b"ORIGINAL_LOCAL_VIDEO_DO_NOT_TOUCH")

    for name in (vid_del, vid_prefix, vid_other):
        d = work_root / name
        (d / "out").mkdir(parents=True)
        (d / "stems").mkdir()
        (d / "tts").mkdir()
        (d / "video.mp4").write_bytes(b"V" * 4096)
        (d / "audio.wav").write_bytes(b"A" * 2048)
        (d / "stems" / "no_vocals.wav").write_bytes(b"N" * 1024)
        (d / "tts" / "0001.wav").write_bytes(b"T" * 512)
        (d / "out" / "dubbed.mp4").write_bytes(b"O" * 8192)
        (d / "out" / "vi.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nXin chào\n", encoding="utf-8")
        (d / "meta.json").write_text(json.dumps({"title": f"Title {name}", "duration": 10.0}), encoding="utf-8")
    rate_dir.mkdir(parents=True)
    (rate_dir / "rate.json").write_text('{"syllables_per_second": 4.7}', encoding="utf-8")

    # Đặt một file read-only bên trong dự án sẽ xóa để kiểm tra xóa sạch trên Windows
    ro_file = work_root / vid_del / "readonly_note.txt"
    ro_file.write_text("readonly", encoding="utf-8")
    ro_file.chmod(stat.S_IREAD)

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nmode: long_tieng\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))

    # 1. Chặn xóa thư mục nội bộ '_rate' và traversal
    with pytest.raises(ValueError):
        delete_project(work_root, "_rate")
    with pytest.raises(ValueError):
        delete_project(work_root, "../work")
    assert client.delete("/api/project/_rate").status_code == 400
    assert client.delete("/api/project/nonexistent_99").status_code == 404

    # 2. Khi tiến trình khác đang giữ work_lock trên vid_del -> trả 409, KHÔNG xóa bất kỳ file nào
    holder = subprocess.Popen(
        [sys.executable, "-c",
         ("import sys, time; from pathlib import Path; from dub.utils import work_lock\n"
         "with work_lock(Path(sys.argv[1])):\n"
         "    print('LOCKED', flush=True); time.sleep(10)"),
         str(work_root / vid_del)],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "LOCKED"
        assert client.delete(f"/api/project/{vid_del}").status_code == 409
        with pytest.raises(WorkLockError):
            delete_project(work_root, vid_del)
        assert (work_root / vid_del / "video.mp4").exists()
        assert (work_root / vid_del / "out" / "dubbed.mp4").exists()
    finally:
        holder.terminate()
        holder.wait(timeout=5)

    # 3. API GET trả về disk_bytes; DELETE xóa sạch hoàn toàn vid_del và không để lại rác _deleting_*
    info = client.get(f"/api/project/{vid_del}").json()
    assert info["disk_bytes"] >= 4096 + 8192
    r_del = client.delete(f"/api/project/{vid_del}")
    assert r_del.status_code == 200
    body = r_del.json()
    assert body["ok"] is True and body["id"] == vid_del and body["removed_files"] >= 7
    assert not (work_root / vid_del).exists()
    assert not list(work_root.glob("_deleting_*"))

    # 4. Dự án trùng tiền tố, dự án khác, _rate và file ngoài work/ còn nguyên vẹn 100%
    assert (work_root / vid_prefix / "video.mp4").read_bytes() == b"V" * 4096
    assert (work_root / vid_prefix / "out" / "dubbed.mp4").read_bytes() == b"O" * 8192
    assert (work_root / vid_other / "out" / "dubbed.mp4").read_bytes() == b"O" * 8192
    assert (rate_dir / "rate.json").exists()
    assert external_src.read_bytes() == b"ORIGINAL_LOCAL_VIDEO_DO_NOT_TOUCH"

    # 5. CLI delete: hủy khi người dùng gõ 'n', xóa sạch khi có '--yes', vẫn không đụng vid_prefix
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    assert cli.main(["delete", vid_other, "--config", str(cfg_file)]) == 0
    assert (work_root / vid_other).exists()

    assert cli.main(["delete", vid_other, "--yes", "--config", str(cfg_file)]) == 0
    assert not (work_root / vid_other).exists()
    assert (work_root / vid_prefix / "out" / "dubbed.mp4").exists()
    assert external_src.exists()


def test_bootstrap_reads_defaults_once_and_isolates_each_video(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from dub import sync
    from dub.utils import write_json

    path = tmp_path / "config.yaml"
    write_json(tmp_path / "work/first/project.json", {"voice": "Trúc Ly", "background_volume": 0})
    write_json(tmp_path / "work/second/project.json", {})
    reads, settings = [], {}
    read_config = cli.read_config

    def read_defaults(path):
        reads.append(path)
        return read_config(path)

    def capture(work, *, cfg, mismatch):
        settings[work.name] = cfg
        return {"stale": False}

    monkeypatch.setattr(cli, "read_config", read_defaults)
    monkeypatch.setattr(sync, "render_state", capture)
    with TestClient(create_app(path, tmp_path)) as client:
        for volume in (0.8, 1.2):
            path.write_text(f"tts:\n  vieneu:\n    voice: An\nmix:\n  background_volume: {volume}\n", encoding="utf8")
            reads.clear()
            settings.clear()
            data = client.get("/api/bootstrap").json()
            assert reads == [path]
            assert data["config"]["background_volume"] == volume
            assert data["config_revision"] == sync.digest(data["config"])
            assert settings["first"]["tts"]["vieneu"]["voice"] == "Trúc Ly"
            assert settings["first"]["mix"]["background_volume"] == 0
            assert settings["second"]["tts"]["vieneu"]["voice"] == "An"
            assert settings["second"]["mix"]["background_volume"] == volume


def test_text_edits_remain_available_with_incomplete_settings(tmp_path):
    from fastapi.testclient import TestClient

    from dub import sync
    from dub.utils import write_json

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {tmp_path.as_posix()}/work\ntranslate:\n", encoding="utf8")
    work = tmp_path / "work/demo"
    rows = [{"id": 1, "start": 0, "end": 2, "en": "Hello.", "vi": "Xin chào."}]
    write_json(work / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "Hello."}])
    write_json(work / "translated.json", rows)
    with TestClient(create_app(cfg, cli.ROOT)) as client:
        assert client.post("/api/project/demo/regenerate-prompt", json={}).json()["style"] == "auto"
        write_json(work / "project.json", {"original_volume": "lỗi"})
        body = {"updates": {"1": "Chào bạn."}, "revision": sync.digest(rows)}
        assert client.post("/api/project/demo/sentences", json=body).json()["changed"] == 1
        assert read_json(work / "project.json") == {"original_volume": "lỗi"}


def test_project_audio_toggles_are_independent_of_defaults(tmp_path):
    from fastapi.testclient import TestClient

    cfg = tmp_path / "config.yaml"
    default = "work_dir: work\nalign:\n  dynamic_timeline: true\nprosody:\n  enabled: true\n"
    cfg.write_text(default, encoding="utf8")
    for name in ("first", "second"):
        (tmp_path / "work" / name).mkdir(parents=True)
    client = TestClient(create_app(cfg, tmp_path))
    updates = {"voice": "Trúc Ly", "dynamic_timeline": False, "prosody_enabled": False, "original_volume": 0}
    assert client.post("/api/project/first/config", json=updates).status_code == 200
    first = client.get("/api/project/first").json()["project_config"]
    second = client.get("/api/project/second").json()["project_config"]
    assert all(first[k] == v for k, v in updates.items())
    assert second["dynamic_timeline"] and second["prosody_enabled"] and second["voice"] != first["voice"]
    assert cfg.read_text("utf8") == default
    effective = cli.apply_project_config(cli.load_config(cfg, None), tmp_path / "work/first")
    assert not effective["align"]["dynamic_timeline"] and not effective["prosody"]["enabled"]
    page = client.get("/").text
    assert "ratio-bar" not in page and "ratioMeta" not in page and "voiceGenderWarn" not in page
    assert "Chi tiết kỹ thuật" in page and "Gợi ý giọng" in page


@pytest.mark.parametrize("paused,rc,expected", [(True, 0, True), (False, 0, False), (True, 1, False)])
def test_studio_distinguishes_qc_pause_from_success_and_error(paused, rc, expected):
    jobs = JobManager()
    lines = ["Đang căn giờ\n"]
    if paused:
        lines.append(cli.QC_PAUSE_MARKER + "\n")
    jobs.proc = SimpleNamespace(stdout=lines, wait=lambda: rc)
    jobs._reader()
    status = jobs.status()
    assert status["waiting_qc"] is expected
    assert status["returncode"] == rc
    assert status["logs"][0] == "Đang căn giờ"
    assert cli.QC_PAUSE_MARKER not in status["logs"]


def test_studio_local_video_protects_existing_projects(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\n", encoding="utf-8")
    project = tmp_path / "work" / "Demo"
    project.mkdir(parents=True)
    saved = project / "translated.json"
    saved.write_bytes(b"[]")
    source = tmp_path / "Demo.mp4"
    source.write_bytes(b"video")
    client = TestClient(create_app(config_path=cfg, root=tmp_path), client=("127.0.0.1", 50000))
    monkeypatch.setattr(JobManager, "start", lambda *a: pytest.fail("Không được mở tác vụ trùng tên"))
    for action in ("review-source", "export-translate"):
        response = client.post("/api/jobs/run", json={"source": str(source), "action": action})
        assert response.status_code == 409
    assert saved.read_bytes() == b"[]"

    calls = []
    def choose(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=str(source) + "\n")

    monkeypatch.setattr(subprocess, "run", choose)
    assert client.post("/api/pick-video", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert not calls
    picked = client.post("/api/pick-video", headers={"sec-fetch-site": "same-origin"})
    assert picked.json() == {"path": str(source)}
    assert len(calls) == 1
    picker_code = calls[0][0][-1]
    assert "root.withdraw()" in picker_code and "-topmost" in picker_code


def test_regenerate_prompt_rolls_back_on_write_failure(tmp_path, monkeypatch):
    from pathlib import Path as _Path

    from fastapi.testclient import TestClient

    from dub.utils import write_json

    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\nmode: thuyet_minh\n", encoding="utf-8")
    w = tmp_path / "work" / "Demo"
    (w / "manual").mkdir(parents=True)
    write_json(w / "meta.json", {"id": "Demo", "title": "Demo", "duration": 5.0})
    write_json(w / "sentences.json", [{"id": 1, "start": 0.0, "end": 2.0, "text": "Hello."}])
    write_json(w / "project.json", {"style": "auto"})
    write_json(w / "manual/source.json", {"source": "old"})
    (w / "manual/prompt.txt").write_text("PROMPT CU", encoding="utf-8")

    real_write = _Path.write_text

    def fail_prompt(self, *args, **kwargs):
        if self == w / "manual/prompt.txt":
            raise PermissionError("Khóa prompt.txt")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(_Path, "write_text", fail_prompt)
    client = TestClient(create_app(config_path=cfg, root=tmp_path))
    resp = client.post("/api/project/Demo/regenerate-prompt", json={"style": "tutorial"})
    assert resp.status_code == 400
    assert read_json(w / "project.json") == {"style": "auto"}
    assert read_json(w / "manual/source.json") == {"source": "old"}
    assert (w / "manual/prompt.txt").read_text(encoding="utf-8") == "PROMPT CU"
