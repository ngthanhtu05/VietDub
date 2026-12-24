from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dub import cli, tts, web
from dub.utils import read_json, write_json


def test_old_voice_settings_use_turbo_preset_and_ipa(tmp_path):
    cfg = {"vieneu": {"mode": "v3nano", "voice": "Trúc Ly", "use_ref_audio": True},
           "ref_audio": str(tmp_path / "retired.wav")}
    (tmp_path / "retired.wav").write_bytes(b"obsolete")
    synth = tts.Synth(cfg, cli.ROOT, tmp_path)
    params = synth.engine._infer_kwargs()
    assert params.get("voice") == "Trúc Ly" and "ref_audio" not in params
    assert "py torch" in params["phoneme_dict"]
    assert synth.normalize("GPU và API") == "GPU và API"


def test_old_provider_cannot_replace_manual_translation(tmp_path):
    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace())
    cfg["translate"]["provider"] = "gemini"
    rows = [{"id": 1, "start": 0.0, "end": 2.0, "en": "Hello.", "vi": "Chào bạn."}]
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0.0, "end": 2.0, "text": "Hello."}])
    write_json(tmp_path / "translated.json", rows)
    stages = cli.build_stages("example", tmp_path, cfg)
    assert "profile" not in [stage.name for stage in stages]
    stage = next(s for s in stages if s.name == "translate")
    assert stage.inputs == [tmp_path / "sentences.json"]
    assert read_json(tmp_path / "translated.json") == rows


def test_manual_commands_and_help(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--help"])
    assert done.value.code == 0
    help_text = "".join(capsys.readouterr().out.split())
    assert "export-translate" in help_text and "import-translate" in help_text
    assert "--provider" not in help_text and "publish-pack" not in help_text
    assert "--untilprofile" not in help_text


def test_web_only_exposes_dubbing_and_manual_translation(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\n", encoding="utf-8")
    work = tmp_path / "work" / "testvideo01"
    (work / "out").mkdir(parents=True)
    write_json(work / "meta.json", {"title": "Test", "duration": 2})
    write_json(work / "out/youtube_meta.json", {"titles": ["Legacy"]})
    with TestClient(web.create_app(config_path=cfg, root=tmp_path)) as client:
        page = client.get("/").text
        assert 'data-tab="manual"' in page and 'data-tab="publish"' not in page
        assert "provider" not in client.get("/api/bootstrap").json()["config"]
        assert client.get("/api/project/testvideo01/publish-prompt").status_code == 404
        for endpoint in ("publish-pack", "apply-publish"):
            assert client.post("/api/project/testvideo01/" + endpoint, json={}).status_code == 404
        res = client.get("/api/project/testvideo01")
        assert res.status_code == 200 and "youtube_meta" not in res.text
        assert read_json(work / "out/youtube_meta.json") == {"titles": ["Legacy"]}
