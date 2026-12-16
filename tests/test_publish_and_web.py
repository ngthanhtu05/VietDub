import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from dub import asr, cli
from dub.publish import (extract_chapters, extract_tags, generate_youtube_meta,
                         pick_short_highlights, render_short_clip, write_short_ass)
from dub.utils import ffmpeg_exe, read_json, write_wav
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


# ---------------------------------------------------------------- Phần B.1: publish-pack & Shorts 9:16

def test_publish_pack_chapters_tags_highlights_and_real_short_render(tmp_path):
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
    prosody = {"segments": {str(r["id"]): {"style": "excited" if r["id"] in (1, 2, 10, 11) else "neutral",
                                           "rel_energy_db": 2.5 if r["id"] in (1, 10) else 0.0, "f0_std_st": 3.0}
                            for r in rows}}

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

    clips = pick_short_highlights(tl, rows, prosody=prosody, anchors={"anchor_ids": [1, 5, 10]}, count=2)
    assert len(clips) == 2
    assert all(35.0 <= c["duration"] <= 60.0 for c in clips)
    # 2 clip không chồng lấn
    assert clips[0]["end"] < clips[1]["start"]

    # Tạo 1 video mẫu ngắn 4s bằng FFmpeg rồi kiểm thử render_short_clip thật ra 1080x1920 kèm burn-in ASS
    out_dir = tmp_path / "out"
    out_dir.mkdir(exist_ok=True)
    src_mp4 = out_dir / "dubbed.mp4"
    subprocess.run([
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=navy:s=640x360:d=4",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src_mp4),
    ], check=True)
    short_clip = {"index": 1, "start": 0.0, "end": 3.0, "duration": 3.0, "sentence_ids": [1], "hook": "Bí quyết AI code!"}
    short_out = out_dir / "shorts" / "short_01.mp4"
    render_short_clip(tmp_path, short_clip, short_out, {r["id"]: r for r in rows}, tl)
    assert short_out.exists() and short_out.stat().st_size > 10000
    assert short_out.with_suffix(".ass").exists()
    ass_txt = short_out.with_suffix(".ass").read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_txt and "PlayResY: 1920" in ass_txt and "VIỆT HÓA" in ass_txt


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

    # Tạo metadata publish-pack qua API
    r_pub = client.post(f"/api/project/{vid}/publish-pack", json={"shorts": 1, "render_shorts": False, "max_chapters": 5})
    assert r_pub.status_code == 200 and (w / "out" / "youtube_meta.txt").exists()
