import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from dub import asr, cli
from dub.publish import extract_chapters, extract_tags, generate_youtube_meta, run_publish_pack
from dub.utils import read_json, write_wav
from dub.web import create_app, list_projects, render_mix_preview


# ---------------------------------------------------------------- Phần A.1: separate trước asr + vocals.wav

def test_separate_runs_before_asr_and_asr_prefers_vocals(tmp_path, monkeypatch):
    # Thứ tự khâu chuẩn: separate phải đứng trước asr (và ngay sau download)
    assert cli.STAGE_NAMES.index("download") < cli.STAGE_NAMES.index("separate") < cli.STAGE_NAMES.index("asr")

    (tmp_path / "stems").mkdir()
    (tmp_path / "stems" / "vocals.wav").write_bytes(b"RIFF")
    cfg = {
        "mode": "long_tieng", "download": {}, "asr": {"use_vocals": True}, "segment": {},
        "translate": {"provider": "manual"}, "tts": {"engine": "vieneu"},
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


# ---------------------------------------------------------------- Phần B.1: publish-pack (metadata YouTube)

def test_publish_pack_chapters_tags_and_meta_without_shorts(tmp_path):
    rows = [
        {"id": i + 1, "start": i * 10.0, "end": i * 10.0 + 9.2,
         "en": f"Sentence {i + 1} about AI coding.",
         "vi": f"Câu số {i + 1}: bí quyết ship 3.000 PR với AI coding mà không ra code rác!"}
        for i in range(14)
    ]
    tl = [{"id": r["id"], "start": r["start"], "duration": 9.0, "speed": 1.0, "is_anchor": (r["id"] in (1, 5, 10))}
          for r in rows]
    meta = {
        "title": "All Code Is Slop", "channel": "AI Engineer",
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "duration": 140.0,
    }
    (tmp_path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (tmp_path / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
    (tmp_path / "anchors.json").write_text(json.dumps({"scene_times": [40.0, 90.0], "anchor_ids": [1, 5, 10]}), encoding="utf-8")
    (tmp_path / "phonemes.json").write_text(json.dumps({"AI": "ˌeɪˈaɪ", "GrokBot": "ɡɹˈɑːk bˈɑːt"}), encoding="utf-8")

    chaps = extract_chapters(tl, rows, anchors={"anchor_ids": [1, 5, 10]}, meta=meta, max_chapters=6)
    assert chaps[0]["timestamp"] == "00:00"
    assert len(chaps) >= 3
    assert all(b["time"] - a["time"] >= 10.0 for a, b in zip(chaps, chaps[1:]))

    tags = extract_tags(meta, rows, phonemes={"GrokBot": "x"})
    assert len(", ".join(tags)) <= 460
    assert any("GrokBot" == t for t in tags)

    pack = generate_youtube_meta(tmp_path, max_chapters=6)
    assert (tmp_path / "out" / "youtube_meta.txt").exists()
    assert (tmp_path / "out" / "youtube_meta.json").exists()
    assert "00:00" in pack["description"] and "AI Engineer" in pack["description"]

    # Đã bỏ tính năng cắt YouTube Shorts: có sẵn dubbed.mp4 cũng chỉ xuất metadata
    (tmp_path / "out" / "dubbed.mp4").write_bytes(b"x")
    res = run_publish_pack(tmp_path, max_chapters=6)
    assert set(res) == {"meta"}
    assert not (tmp_path / "out" / "shorts").exists()
    with pytest.raises(SystemExit):
        cli.main(["publish-pack", str(tmp_path), "--shorts", "2"])


# ---------------------------------------------------------------- Phần B.3: Local Web UI (FastAPI + preview-mix)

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
        f"work_dir: work\nmode: thuyet_minh\ntts:\n  engine: vieneu\n  vieneu:\n    voice: Hải Đăng\nmix:\n  original_volume: 0.25\n",
        encoding="utf-8",
    )

    assert len(list_projects(work_root)) == 1
    app = create_app(config_path=cfg_file, root=tmp_path)
    client = TestClient(app)

    # Trang chủ HTML
    r_idx = client.get("/")
    assert r_idx.status_code == 200 and "VietDub Studio" in r_idx.text

    # Bootstrap & danh sách dự án
    r_boot = client.get("/api/bootstrap")
    assert r_boot.status_code == 200
    boot = r_boot.json()
    assert boot["projects"][0]["id"] == vid and len(boot["voices"]) >= 10

    # Chi tiết dự án & bảo vệ path traversal
    assert client.get(f"/api/project/{vid}").status_code == 200
    assert client.get("/api/project/..bad..").status_code == 404

    # Sửa câu dịch inline & sao lưu translated.prev.json
    r_save = client.post(f"/api/project/{vid}/sentences", json={"updates": {"1": "Xin chào API nhé."}})
    assert r_save.status_code == 200 and r_save.json()["changed"] == 1
    assert read_json(w / "translated.json")[0]["vi"] == "Xin chào API nhé."
    assert (w / "translated.prev.json").exists()

    # Nghe thử nhanh 15 giây (preview-mix thật bằng FFmpeg)
    r_prev = client.post(f"/api/project/{vid}/preview-mix", json={"start": 0, "duration": 3, "mode": "thuyet_minh", "original_volume": 0.4})
    assert r_prev.status_code == 200 and r_prev.json()["ok"] is True
    assert (w / "out" / "preview_mix.mp3").exists()

    # Tạo metadata publish-pack qua API (chạy ngay, không còn cắt Shorts ở nền)
    r_pub = client.post(f"/api/project/{vid}/publish-pack", json={"max_chapters": 5})
    assert r_pub.status_code == 200 and (w / "out" / "youtube_meta.txt").exists()
    assert "shorts" not in r_pub.json() and "async" not in r_pub.json()
    assert "shorts" not in client.get(f"/api/project/{vid}").json()
    assert "shorts_count" not in list_projects(work_root)[0]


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
    from fastapi.testclient import TestClient
    import sys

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
         "import sys, time; from pathlib import Path; from dub.utils import work_lock\n"
         "with work_lock(Path(sys.argv[1])):\n"
         "    print('LOCKED', flush=True); time.sleep(10)",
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

    r_pr = client.get(f"/api/project/{vid}/qc-fix-prompt")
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


def test_publish_llm_prompt_apply_api_and_web(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from dub import llm
    from dub.publish import export_publish_prompt, parse_publish_llm_payload

    work_root = tmp_path / "work"
    vid = "pub_llm01"
    w = work_root / vid
    (w / "out").mkdir(parents=True)
    (w / "meta.json").write_text(json.dumps({
        "title": "All Code Is Slop", "channel": "AI Engineer", "duration": 200.0,
        "description": "00:00 Intro\n01:00 Pyramid\n02:00 Architecture\n",
    }), encoding="utf-8")
    rows = [
        {"id": 1, "start": 0.0, "end": 5.0, "en": "Intro talk.", "vi": "Chào các bạn, hôm nay bàn về AI coding."},
        {"id": 2, "start": 60.0, "end": 68.0, "en": "Trust pyramid.", "vi": "Đây là mô hình kim tự tháp niềm tin."},
        {"id": 3, "start": 120.0, "end": 128.0, "en": "Architecture.", "vi": "Kiến trúc kiểm chứng tự động giúp code sạch."},
    ]
    (w / "translated.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (w / "timeline.json").write_text(json.dumps([{"id": r["id"], "start": r["start"], "duration": 4.5} for r in rows]),
                                     encoding="utf-8")

    # 1. export_publish_prompt tạo manual/publish_prompt.txt kèm transcript & Chapters gốc
    exp = export_publish_prompt(w, root=cli.ROOT, max_chapters=5)
    assert exp["prompt_path"].exists()
    assert "All Code Is Slop" in exp["prompt_text"] and "kim tự tháp niềm tin" in exp["prompt_text"]

    # 2. parse_publish_llm_payload chấp nhận cả số giây lẫn MM:SS, ép 00:00 ở mốc đầu
    llm_reply = json.dumps({
        "titles": ["Đừng để AI biến codebase thành rác!", "3 quy tắc giữ code sạch khi dùng AI"],
        "summary": "Video phân tích cách đội ngũ SpaceX giữ chất lượng mã nguồn khi dùng hàng trăm AI agent.",
        "chapters": [
            {"time": "00:02", "title": "Mở đầu — Thực trạng code AI"},
            {"time": "01:00", "title": "Kim tự tháp niềm tin trong codebase"},
            {"time": 120, "title": "Kiến trúc tự động kiểm chứng"},
        ],
        "tags": ["việt hóa", "AI coding", "codebase", "AI Engineer"],
        "pinned_comment": "Đội của bạn đang kiểm soát chất lượng code do AI viết bằng cách nào?",
    }, ensure_ascii=False)
    parsed = parse_publish_llm_payload(llm_reply, total_dur=200.0, max_chapters=5)
    assert parsed["chapters"][0]["timestamp"] == "00:00"
    assert len(parsed["chapters"]) == 3 and parsed["chapters"][1]["time"] == 60.0

    # 3. Web UI endpoints: /publish-prompt và /apply-publish
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nmode: long_tieng\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))
    r_pr = client.get(f"/api/project/{vid}/publish-prompt?max_chapters=5")
    assert r_pr.status_code == 200 and "kim tự tháp niềm tin" in r_pr.json()["prompt_text"]

    r_ap = client.post(f"/api/project/{vid}/apply-publish", json={"reply_text": llm_reply, "max_chapters": 5})
    assert r_ap.status_code == 200
    meta = r_ap.json()["meta"]
    assert meta["source"] == "llm"
    assert meta["titles"][0] == "Đừng để AI biến codebase thành rác!"
    txt = (w / "out" / "youtube_meta.txt").read_text(encoding="utf-8")
    assert "Kim tự tháp niềm tin trong codebase" in txt

    # 4. API mode: run_publish_pack(..., use_llm=True) gọi LLM client
    (w / "out" / "publish_llm.json").unlink()

    class FakePubLLM:
        name = "fake-pub-llm"

        def generate(self, prompt: str) -> str:
            return llm_reply

    monkeypatch.setattr(llm, "make_client", lambda _cfg: FakePubLLM())
    res_api = run_publish_pack(w, max_chapters=5, cfg_translate={"provider": "gemini"}, root=cli.ROOT, use_llm=True)
    assert res_api["meta"]["source"] == "llm" and (w / "out" / "publish_llm.json").exists()


def test_per_project_config_cli_web_and_speaker_gender_detection(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from dub.prosody import infer_speaker_gender
    from dub.tts import voice_gender

    # 1. Suy luận giới tính diễn giả bảo thủ & tra cứu giới tính giọng VieNeu
    assert infer_speaker_gender(215.1) == "female"
    assert infer_speaker_gender(118.0) == "male"
    assert infer_speaker_gender(155.0) is None
    assert voice_gender("Hải Đăng") == "male"
    assert voice_gender("Trúc Ly") == "female"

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
    cfg_base = {"mode": "thuyet_minh", "tts": {"vieneu": {"voice": "Hải Đăng", "use_ref_audio": False}}, "mix": {}}
    cli.apply_project_config(cfg_base, w, SimpleNamespace(mode=None, keep_music=None, voice=None))
    assert cfg_base["mode"] == "long_tieng"
    assert cfg_base["tts"]["vieneu"]["voice"] == "Trúc Ly"
    assert cfg_base["mix"]["weak_background_volume"] == 0.35

    # Cờ CLI --voice ghi đè và tự lưu vào project.json
    cfg_cli = {"mode": "thuyet_minh", "tts": {"vieneu": {"voice": "Ngọc Huyền", "use_ref_audio": False}}, "mix": {}}
    cli.apply_project_config(cfg_cli, w, SimpleNamespace(mode=None, keep_music=None, voice="Ngọc Huyền"))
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
         "import sys, time; from pathlib import Path; from dub.utils import work_lock\n"
         "with work_lock(Path(sys.argv[1])):\n"
         "    print('LOCKED', flush=True); time.sleep(10)",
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
