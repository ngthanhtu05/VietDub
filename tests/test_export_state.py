"""Đối chiếu CLI, API và bộ tệp xuất trong thư mục thử riêng."""
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dub import cli, exports, mix, subtitles, sync, translate, tts, web
from dub.utils import log, read_json, run_ffmpeg, write_json, write_wav


def tone(duration):
    return .1 * np.sin(2 * np.pi * 330 * np.arange(round(48000 * duration)) / 48000)


def bundle(folder, data=b"new"):
    folder.mkdir(parents=True, exist_ok=True)
    for name in (exports.VIDEO, exports.MUSIC, exports.VOICE, *exports.SRT):
        (folder / name).write_bytes(data)


def lock(monkeypatch, *targets):
    real = os.replace

    def replace(src, dst):
        if Path(dst) in targets:
            raise PermissionError("Đang phát")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", replace)


def snapshot(work):
    return {p.relative_to(work): (p.stat().st_mtime_ns, p.read_bytes())
            for p in work.rglob("*") if p.is_file() and p.name != "run.log"}


def test_preview_uses_export_measurement_and_rechecks_voice(tmp_path, monkeypatch):
    incoming = tmp_path / "incoming"
    bundle(incoming)
    values = {"input_i": -21., "input_tp": -10., "input_lra": 2., "input_thresh": -31., "target_offset": 0.}
    saved = {"settings": mix._loudnorm_settings({}), "values": values}
    exports.publish(tmp_path, incoming, True, loudnorm=saved)
    calls = []
    monkeypatch.setattr(mix, "measure_loudnorm", lambda path, target: calls.append(target) or values)
    assert mix.preview_loudnorm(tmp_path, {}) == values
    assert mix.preview_loudnorm(tmp_path, {"loudnorm_two_pass": False}) is None
    assert not calls
    for volume in (.3, .7):
        assert mix.preview_loudnorm(tmp_path, {"voice_lufs": -18., "background_volume": volume}) == values
    assert calls == [-18.]
    (tmp_path / exports.VOICE).write_bytes(b"new voice")
    mix.preview_loudnorm(tmp_path, {})
    assert calls == [-18., -16.]


def test_preview_matches_decoded_full_mix_with_quiet_and_loud_sections(tmp_path):
    sr = 48000
    voice = tmp_path / "vi_voice.wav"
    write_wav(voice, np.concatenate([tone(6)*k for k in (.6, 1.5, .85)]), sr)
    write_wav(tmp_path / "audio.wav", np.zeros(18*sr), sr)
    measured = mix.measure_loudnorm(voice)
    ref = tmp_path / "reference.m4a"
    fc = mix.build_mix_filter({}, "thuyet_minh", voice_idx=0, bg_idx=1, loudnorm_measured=measured)
    run_ffmpeg(["-i", voice, "-i", tmp_path / "audio.wav", "-filter_complex", fc, "-map", "[mix]",
                "-ar", str(sr), "-c:a", "aac", "-b:a", "192k", ref])
    track = mix.decode_audio(ref, sr)
    for start in (0, 6, 12):
        info = {}
        mp3 = web.render_mix_preview(tmp_path, {}, "thuyet_minh", start, 6, status=info)
        assert info["full_track_measured"]
        delta = mix.rms_db(mix.decode_audio(mp3, sr)) - mix.rms_db(track[start*sr:(start+6)*sr])
        assert abs(delta) < .5
    info = {}
    web.render_mix_preview(tmp_path, {"loudnorm_two_pass": False}, "thuyet_minh", status=info)
    assert not info["full_track_measured"]


@pytest.fixture
def project(tmp_path, monkeypatch):
    w = tmp_path / "work/demo"
    w.mkdir(parents=True)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {w.parent.as_posix()}\nmode: thuyet_minh\n"
                   "tts:\n  vieneu: {batch_size: 1}\n  qc: {whisper: false, duration_check: false}\n"
                   "prosody: {enabled: false}\nalign: {scene_detect: false}\n"
                   "mix: {loudnorm_two_pass: false}\n", encoding="utf-8")
    run_ffmpeg(["-f", "lavfi", "-i", "color=c=green:s=160x90:d=4",
                "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264", "-c:a", "aac", w / "video.mp4"])
    write_wav(w / "audio.wav", tone(4), 48000)
    write_json(w / "meta.json", {"duration": 4, "title": "Demo"})
    rows = [{"id": 1, "start": 0, "end": 1.4, "en": "Hello Carbon.", "vi": "Chào Carbon."},
            {"id": 2, "start": 2, "end": 3.4, "en": "Thank you.", "vi": "Cảm ơn bạn."}]
    write_json(w / "asr.json", {})
    write_json(w / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]} for r in rows])
    write_json(w / "translated.json", rows)
    stages = cli.build_stages(w.name, w, cli.load_config(cfg, None))
    write_json(w / "stages.json", {s.name: cli._stamp(s, w.parent) for s in stages[:4] if s.enabled})
    calls = []

    def generate(self, text, seed, out, temperature=None):
        calls.append(out.name)
        write_wav(out, tone(1.4), 48000)
        return 1.4, 0

    monkeypatch.setattr(tts.Synth, "_gen", generate)

    def run(*options):
        return cli.main([w.name, "--config", str(cfg), *options])

    assert run() == 0
    assert calls == ["0001.wav", "0002.wav"]
    calls.clear()
    with TestClient(web.create_app(cfg)) as client:
        yield w, cfg, run, calls, client
    for h in list(log.handlers):
        h.close()
        log.removeHandler(h)


def info(client):
    project = client.get("/api/project/demo").json()
    item = client.get("/api/bootstrap").json()["projects"][0]
    for key in ("has_dubbed", "needs_export", "next_stage", "video_file", "reason"):
        assert item[key] == project["flags"][key]
    return project


@pytest.mark.parametrize("dynamic", [False, True])
def test_overflow_keeps_qc_visible_and_blocks_mix(project, monkeypatch, dynamic):
    w, _cfg, run, _, client = project
    url = "/api/project/demo"
    before = (w / "out/dubbed.mp4").read_bytes()

    def long_line(self, text, seed, out, temperature=None):
        write_wav(out, tone(5), 48000)
        return 5, 0

    client.post(url + "/config", json={"dynamic_timeline": dynamic}).raise_for_status()
    client.post(url + "/sentences", json={"updates": {"2": "Câu cuối quá dài."}}).raise_for_status()
    with monkeypatch.context() as patch:
        patch.setattr(tts.Synth, "_gen", long_line)
        assert run("--review-qc") == 0
    p = info(client)
    assert p["flags"]["export_blocked"] and not p["flags"]["stale"]
    assert not p["flags"]["has_dubbed"] and not p["flags"]["has_voice_track"]
    assert p["qc"]["failed"] >= 1 and p["rows"][1]["manual_review"] and p["rows"][1]["has_wav"]
    assert 2 in client.post(url + "/qc-fix-prompt", json={}).json()["flagged_ids"]
    assert run("--redo", "mix") == 1
    assert (w / "out/dubbed.mp4").read_bytes() == before
    req = read_json(w / "manual/qc_request.json")
    reply = {"request_id": req["request_id"], "sentences": [{"id": 2, "vi": "Cảm ơn."}]}
    client.post(url + "/apply-partial", json={"reply_text": json.dumps(reply)}).raise_for_status()
    assert run() == 0 and info(client)["flags"]["has_dubbed"]


@pytest.mark.parametrize("change", ["voice", "text", "wav", "ipa", "timing"])
def test_stale_qc_rejected_before_writing(project, change):
    w, cfg, _, _, client = project
    url = "/api/project/demo"
    client.post(url + "/qc-fix-prompt", json={"natural": [1]}).raise_for_status()
    req = read_json(w / "manual/qc_request.json")
    raw = json.dumps({"request_id": req["request_id"], "sentences": [{"id": 1, "vi": "Lời từ QC cũ."}]})
    (w / "manual/qc_fix_reply.txt").write_text(raw, encoding="utf8")
    if change == "wav":
        write_wav(w / "tts/0001.wav", -tone(1.4), 48000)
    else:
        endpoint, data = {
            "voice": ("config", {"voice": "Trúc Ly"}),
            "text": ("sentences", {"updates": {"2": "Lời mới."}}),
            "ipa": ("phonemes", {"phonemes": {"Carbon": "kˈɑːbən"}}),
            "timing": ("config", {"dynamic_timeline": True}),
        }[change]
        client.post(url + "/" + endpoint, json=data).raise_for_status()
    before = snapshot(w)
    assert client.post(url + "/apply-partial", json={"reply_text": raw}).status_code == 400
    assert client.post(url + "/qc-fix-prompt", json={}).status_code == 400
    for cmd, options in [("fix-qc", ["--apply"]), ("fix-qc", []), ("qc-report", []), ("qc-report", ["--recompute"])]:
        assert cli.main([cmd, w.name, "--config", str(cfg), *options]) == 1
    assert snapshot(w) == before


def test_mix_change_and_missing_report_allow_recompute(project):
    w, cfg, _, _, client = project
    client.post("/api/project/demo/config", json={"original_volume": .23}).raise_for_status()
    (w / "qc_report.json").unlink()
    assert cli.main(["qc-report", w.name, "--config", str(cfg), "--recompute"]) == 0
    assert info(client)["qc"]["total"] == 2


def test_rhythm_switch_and_advisory_scan_do_not_force_unrelated_audio(project):
    w, cfg, run, calls, client = project
    assert "voice_review" in read_json(w / "qc_report.json")
    url = "/api/project/demo"
    client.post(url + "/qc-fix-prompt", json={"natural": [1]}).raise_for_status()
    req = read_json(w / "manual/qc_request.json")
    body = {"revision": info(client)["translation_revision"]}
    client.post(url + "/voice-review", json=body).raise_for_status()
    assert req["revision"] == translate._qc_revision(w)
    assert info(client)["flags"]["has_dubbed"]
    client.post(url + "/config", json={"natural_reading": True}).raise_for_status()
    assert info(client)["flags"]["next_stage"] == "tts"
    assert run() == 0 and not calls
    assert info(client)["flags"]["has_dubbed"]
    assert cli.main(["qc-report", w.name, "--config", str(cfg), "--recompute"]) == 0
    assert "voice_review" in read_json(w / "qc_report.json")


def test_backend_change_invalidates_export_and_rebuilds_once(project):
    w, cfg, run, calls, client = project
    for backend, precision in [("pytorch", "fp32"), ("onnx", "fp32"), ("onnx", "int8")]:
        settings = cli.load_config(cfg, None)
        settings["tts"]["vieneu"].update(backend=backend, precision=precision, seed=42)
        write_json(cfg, settings)
        before = snapshot(w)
        flags = info(client)["flags"]
        assert flags["next_stage"] == "tts" and flags["dirty_ids"] == [1, 2]
        assert flags["stale"] and not flags["has_dubbed"] and flags["needs_export"]
        assert snapshot(w) == before
        assert run() == 0 and calls == ["0001.wav", "0002.wav"]
        assert info(client)["flags"]["has_dubbed"]
        calls.clear()
        assert run() == 0 and not calls


def test_old_numeric_audio_only_invalidates_affected_sentence(project):
    w, _, run, calls, client = project
    client.post("/api/project/demo/sentences", json={"updates": {"1": "Chờ 60s."}}).raise_for_status()
    assert run() == 0
    path = w / "tts/index.json"
    idx = read_json(path)
    assert idx["1"]["text"] == "Chờ sáu mươi giây."
    idx["1"].update(text="Chờ sáu mươi.", key="old")
    write_json(path, idx)
    assert info(client)["flags"]["dirty_ids"] == [1]
    calls.clear()
    assert run() == 0 and calls == ["0001.wav"]


def test_previous_index_checks_audio_replaced_after_qc(project):
    w, _, run, calls, client = project
    path = w / "tts/index.json"
    idx = read_json(path)
    for item in idx.values():
        item.pop("wav_stamp")
    write_json(path, idx)
    assert run() == 0 and not calls
    path = w / "tts/0002.wav"
    original = path.stat().st_mtime_ns
    write_wav(path, -tone(1.4), 48000)
    assert path.stat().st_mtime_ns > original
    assert info(client)["flags"]["dirty_ids"] == [2]
    assert run() == 0 and calls == ["0002.wav"]


def test_old_timing_dependencies_reuse_verified_audio_only(project):
    w, _cfg, run, calls, client = project
    path = w / "stages.json"
    stamps = read_json(path)
    for name in ("sentences.json", "meta.json"):
        del stamps["align"]["inputs"][str(Path(w.name) / name)]
    write_json(path, stamps)
    before = snapshot(w)
    assert info(client)["flags"]["has_dubbed"]
    assert run() == 0 and not calls
    assert snapshot(w) == before
    (w / "meta.json").touch()
    assert info(client)["flags"]["next_stage"] == "align"


def test_legacy_tts_keys_and_new_dependencies_still_checked(project, monkeypatch):
    w, cfg, *_ = project
    settings = cli.load_config(cfg, None)
    settings["prosody"]["enabled"] = True
    stage = next(s for s in cli.build_stages(w.name, w, settings) if s.name == "tts")
    previous = cli._stamp(stage, w.parent)
    for name in ("sentences.json", "audio.wav"):
        del previous["inputs"][str(Path(w.name) / name)]

    def problem():
        return cli.stage_problem(stage, w, settings, previous, cli._stamp(stage, w.parent))

    assert problem() == ("", set())
    with monkeypatch.context() as m:
        m.setattr(tts.Synth, "_key", lambda *a: "new_key")
        assert problem()[1] == {1, 2}
    (w / "audio.wav").touch()
    assert problem()[0]
    index = read_json(w / "tts/index.json")
    index["1"]["qc_key"] = "previous"
    write_json(w / "tts/index.json", index)
    assert problem()[1] == {1}


def test_real_mix_locked_video_reopen_and_cache(project, monkeypatch):
    w, cfg, run, calls, client = project
    out = w / "out"
    old = out / "dubbed.mp4"
    previous = old.read_bytes()
    with monkeypatch.context() as m:
        lock(m, old)
        assert run("--redo", "mix") == 0
    assert old.read_bytes() == previous
    result = info(client)
    assert result["flags"]["video_file"] == "dubbed_new.mp4"
    assert result["flags"]["has_dubbed"]
    assert result["flags"]["next_stage"] is None
    assert exports.video_path(w) in cli.build_stages(w.name, w, cli.load_config(cfg, None))[-1].outputs
    with TestClient(web.create_app(cfg)) as reopened:
        name = info(reopened)["flags"]["video_file"]
        assert reopened.get("/api/media/demo/out/" + name).content == (out / "dubbed_new.mp4").read_bytes()
    before = snapshot(w)
    assert run() == 0
    assert snapshot(w) == before
    assert run("--redo", "mix") == 0
    assert info(client)["flags"]["video_file"] == "dubbed.mp4"
    assert not calls


def test_save_config_volume_style_voice_and_missing_wav(project, monkeypatch):
    w, _, run, calls, client = project
    url = "/api/project/demo/config"
    assert client.post(url, json={"style": "tutorial"}).is_success
    assert info(client)["flags"]["has_dubbed"]
    before = snapshot(w / "tts")
    assert client.post(url, json={"original_volume": .3}).is_success
    p = info(client)
    assert p["flags"]["next_stage"] == "mix" and p["flags"]["needs_export"]
    assert p["flags"]["has_voice_track"] and p["qc"]
    assert all(r["has_wav"] for r in p["rows"])
    assert run() == 0 and not calls
    assert snapshot(w / "tts") == before
    assert info(client)["flags"]["has_dubbed"]
    with monkeypatch.context() as m:
        m.setattr(subtitles, "LAYOUT_VERSION", 99)
        assert info(client)["flags"]["next_stage"] == "mix"
    assert client.post(url, json={"voice": "Trúc Ly"}).is_success
    p = info(client)
    assert p["flags"]["next_stage"] == "tts" and p["qc"] is None
    assert not p["flags"]["has_voice_track"] and not any(r["has_wav"] for r in p["rows"])
    assert run() == 0 and len(calls) == 2
    calls.clear()
    (w / "tts/0002.wav").write_bytes(b"partial")
    assert info(client)["flags"]["dirty_ids"] == [2]
    assert run() == 0 and calls == ["0002.wav"]


def test_subtitle_upgrade_remixes_without_touching_speech_or_qc(project, monkeypatch):
    w, _, run, calls, client = project
    before = info(client)
    voice = snapshot(w / "tts")
    fixed = snapshot(w / "tts_fit")
    timing = {name: (w / name).read_bytes() for name in ("timeline.json", "qc_report.json")}
    monkeypatch.setattr(subtitles, "LAYOUT_VERSION", subtitles.LAYOUT_VERSION + 1)
    pending = info(client)
    assert pending["flags"]["next_stage"] == "mix" and pending["qc"] == before["qc"]
    assert run("--review-qc") == 0 and not calls
    assert snapshot(w / "tts") == voice and snapshot(w / "tts_fit") == fixed
    assert {name: (w / name).read_bytes() for name in timing} == timing
    assert exports.current(w, exports.outputs(w, False))
    assert not info(client)["flags"]["needs_export"]
    assert all((w / "out" / name).is_file() for name in exports.SRT)


def test_render_plan_estimates_saved_work_without_changing_the_export(project):
    w, _, run, calls, client = project
    url = "/api/project/demo"

    def check(tts_count, align_count, mix_only=False):
        before = snapshot(w)
        assert info(client)["render_plan"] == {"total": 2, "tts_count": tts_count, "align_count": align_count,
                                               "mix_only": mix_only}
        assert snapshot(w) == before and not calls

    check(0, 0)
    client.post(url + "/config", json={"original_volume": .23}).raise_for_status()
    check(0, 0, True)
    assert run() == 0 and not calls
    client.post(url + "/config", json={"dynamic_timeline": True}).raise_for_status()
    check(0, 2)
    assert run() == 0 and not calls
    client.post(url + "/sentences", json={"updates": {"1": "Xin chào mọi người."}}).raise_for_status()
    check(1, 2)
    assert run() == 0 and calls == ["0001.wav"]
    calls.clear()
    client.post(url + "/config", json={"voice": "Trúc Ly"}).raise_for_status()
    check(2, 2)


def test_single_line_and_spoken_variant_only_regenerate_affected(project):
    w, _, run, calls, client = project
    p = info(client)
    assert client.post("/api/project/demo/sentences", json={
        "updates": {"1": "Chào cả nhà."}, "revision": p["translation_revision"]}).is_success
    assert info(client)["flags"]["dirty_ids"] == [1]
    assert run() == 0 and calls == ["0001.wav"]
    calls.clear()
    write_json(w / "shortened.json", {"2": {"vi": "Cảm ơn.", "src": tts.text_hash("Cảm ơn bạn.")}})
    assert info(client)["flags"]["dirty_ids"] == [2]
    assert run() == 0 and calls == ["0002.wav"]
    assert info(client)["flags"]["has_dubbed"]


def test_ipa_direct_or_unused(project):
    _w, _, run, calls, client = project
    url = "/api/project/demo/phonemes"
    assert client.post(url, json={"phonemes": {"Other": "ˈʌðɚ"}}).json()["affected_ids"] == []
    assert info(client)["flags"]["has_dubbed"]
    assert run() == 0 and not calls
    assert client.post(url, json={"phonemes": {"Carbon": "kˈɑːbən"}}).json()["affected_ids"] == [1]
    assert info(client)["flags"]["dirty_ids"] == [1]
    assert run() == 0 and calls == ["0001.wav"]


def test_real_ffmpeg_failure_and_manual_srt_backup(project, monkeypatch):
    w, _, run, calls, client = project
    srt = w / "out/vi.srt"
    srt.write_text("Tôi đã sửa phụ đề", encoding="utf-8")
    before = snapshot(w)
    with monkeypatch.context() as m:
        m.setattr(mix, "run_ffmpeg", lambda *a: (_ for _ in ()).throw(RuntimeError("Lỗi trộn")))
        assert run("--redo", "mix") == 1
    assert snapshot(w) == before
    assert run("--redo", "mix") == 0 and not calls
    copied, = (w / "backups").glob("subtitles-*/vi.srt")
    assert copied.read_text(encoding="utf8") == "Tôi đã sửa phụ đề"
    assert info(client)["flags"]["has_dubbed"]


def test_publish_audio_fallback_and_rollback(tmp_path, monkeypatch):
    w = tmp_path / "work"
    w.mkdir()
    incoming = tmp_path / "incoming"
    bundle(incoming, b"old")
    exports.publish(w, incoming, True)
    out = w / "out"
    with monkeypatch.context() as m:
        lock(m, out / "dubbed.mp4", out / "nhac_nen.m4a")
        bundle(incoming)
        result = exports.publish(w, incoming, True)
    assert result["nhac_nen.m4a"].name == "nhac_nen_new.m4a"
    assert exports.current(w, exports.outputs(w, True))
    before = snapshot(w)
    bundle(incoming, b"later")
    lock(monkeypatch, out / "dubbed.mp4", out / "dubbed_new.mp4")
    with pytest.raises(PermissionError):
        exports.publish(w, incoming, True)
    assert snapshot(w) == before


def test_legacy_and_invalid_manifest_never_follow_arbitrary_file(tmp_path):
    w = tmp_path / "demo"
    (w / "out").mkdir(parents=True)
    (w / "out/dubbed_new.mp4").write_bytes(b"old")
    assert not sync.render_state(w)["has_dubbed"]
    (w / "out/dubbed.mp4").write_bytes(b"good")
    assert sync.render_state(w)["unverified"]
    write_json(w / "export.json", {"files": {**{name: name for name in exports.SRT}, "dubbed.mp4": "../private.mp4"}})
    with pytest.raises(ValueError):
        exports.video_path(w)


@pytest.mark.parametrize("result,rc,waiting,stopping", [
    ("exported", 0, False, False), ("waiting_qc", 0, True, False), ("failed", 1, False, False),
    ("stopped", 1, False, True), ("completed", 0, False, False)])
def test_job_outcomes(result, rc, waiting, stopping):
    jobs = web.JobManager()
    stage = "mix" if result == "exported" else "tts"
    lines = [cli.PROGRESS_MARKER + json.dumps({"stage": stage, "project_id": "demo", "exported": result == "exported"})]
    if waiting:
        lines.append(cli.QC_PAUSE_MARKER)
    jobs.proc = SimpleNamespace(stdout=lines, wait=lambda: rc)
    jobs.stopping = stopping
    jobs._reader()
    data = jobs.status()
    assert (data["outcome"], data["project_id"], data["stage"]) == (result, "demo", stage)


def test_failed_launch_can_start_again(tmp_path, monkeypatch):
    jobs = web.JobManager()
    monkeypatch.setattr(web.time, "time_ns", lambda: 100)
    with monkeypatch.context() as m:
        def fail(*a, **k):
            raise OSError("Thiếu tiến trình")
        m.setattr(subprocess, "Popen", fail)
        with pytest.raises(RuntimeError):
            jobs.start("Thử", ["demo"], tmp_path, "demo")
    first = jobs.status()
    assert not first["running"] and first["outcome"] == "failed"
    second = jobs.start("Trợ giúp", ["--help"], cli.ROOT, "next")
    jobs.proc.wait(timeout=15)
    assert first["job_id"] != second and jobs.status()["project_id"] == "next"


@pytest.mark.parametrize("change,expected", [
    ({"dynamic_timeline": True}, "align"),
    ({"prosody_enabled": True}, "tts"),
    ({"mode": "long_tieng"}, "separate"),
])
def test_audio_toggles_report_actual_stage(project, change, expected):
    _w, _, run, calls, client = project
    assert client.post("/api/project/demo/config", json=change).is_success
    p = info(client)
    assert p["flags"]["next_stage"] == expected and p["flags"]["needs_export"]
    assert p["qc"] is None
    assert client.post("/api/project/demo/qc-fix-prompt", json={}).status_code == 400
    if expected == "align":
        assert run() == 0 and not calls
        assert info(client)["flags"]["has_dubbed"]


@pytest.mark.parametrize("method", ["manual", "qc", "shared"])
def test_ipa_edit_scoped_to_one_id(project, method, monkeypatch, tmp_path):
    w, _cfg, run, calls, client = project
    ipa = {"Carbon": "kˈɑːbən"}
    if method == "manual":
        rows = read_json(w / "translated.json")
        data = {"source_id": sync.digest(read_json(w / "sentences.json")), "phonemes": ipa,
                "sentences": [{"id": r["id"], "vi": r["vi"]} for r in rows]}
        assert translate.import_manual_reply(w, cli.ROOT, raw_text=json.dumps(data))["ok"]
    elif method == "qc":
        request = translate.export_qc_fix_prompt(w, cli.ROOT, pronunciation_ids=[1])
        data = {"request_id": request["request_id"], "phonemes": ipa,
                "sentences": [{"id": 1, "vi": "Chào Carbon."}]}
        translate.apply_partial_reply(w, cli.ROOT, json.dumps(data))
    else:
        csv = tmp_path / "test_ipa.csv"
        csv.write_text("term,ipa\nCarbon,kˈɑːbən\n", encoding="utf8")
        monkeypatch.setattr(translate, "IPA_FILE", csv)
    p = info(client)
    assert p["flags"]["dirty_ids"] == [1]
    assert p["rows"][1]["has_wav"] and not p["rows"][0]["has_wav"]
    assert run() == 0 and calls == ["0001.wav"]


def test_legacy_open_read_only_then_save_volume_and_voice(tmp_path):
    w = tmp_path / "work/demo"
    (w / "out").mkdir(parents=True)
    (w / "out/dubbed.mp4").write_bytes(b"old")
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    with TestClient(web.create_app(cfg, tmp_path)) as client:
        before = snapshot(w)
        assert info(client)["flags"]["unverified"]
        assert snapshot(w) == before
        url = "/api/project/demo/config"
        assert client.post(url, json={"background_volume": .3}).is_success
        assert info(client)["flags"]["next_stage"] == "mix"
        assert client.post(url, json={"voice": "Trúc Ly"}).is_success
        assert info(client)["flags"]["next_stage"] == "tts"


def test_restore_half_written_bundle(tmp_path):
    w = tmp_path / "demo"
    w.mkdir()
    incoming = tmp_path / "files"
    bundle(incoming)
    exports.publish(w, incoming, True)
    before = snapshot(w)
    backup = w / ".export-123"
    backup.mkdir()
    srt = w / "out/vi.srt"
    srt.rename(backup / srt.name)
    srt.write_bytes(b"partial")
    write_json(w / exports.JOURNAL, {"generation": 123, "previous": {srt.name: True}})
    assert not sync.render_state(w)["video_file"]
    exports.recover(w)
    assert snapshot(w) == before


def test_cancel_in_tts_does_not_claim_export(monkeypatch):
    jobs = web.JobManager()
    jobs.running = True
    jobs.project_id = "demo"
    jobs.proc = SimpleNamespace(pid=10001, poll=lambda: None, wait=lambda: 1, stdout=[
        cli.PROGRESS_MARKER + json.dumps({"stage": "tts", "project_id": "demo"})])
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))
    monkeypatch.setattr(os, "killpg", lambda *args: None, raising=False)
    assert jobs.stop()
    jobs._reader()
    assert jobs.status()["outcome"] == "stopped" and jobs.status()["stage"] == "tts"


@pytest.mark.skipif(os.name != "nt", reason="Khóa tệp đích trên Windows")
def test_windows_open_handles_and_commit_failure(tmp_path, monkeypatch):
    w = tmp_path / "demo"
    w.mkdir()
    incoming = tmp_path / "files"
    bundle(incoming, b"old")
    exports.publish(w, incoming, True)
    out = w / "out"
    bundle(incoming)
    with (out / "dubbed.mp4").open("rb") as mp4, (out / "nhac_nen.m4a").open("rb") as m4a:
        result = exports.publish(w, incoming, True)
        assert mp4.read() == m4a.read() == b"old"
        assert result[exports.VIDEO].name == "dubbed_new.mp4"
        assert result[exports.MUSIC].name == "nhac_nen_new.m4a"
    before = snapshot(w)
    bundle(incoming, b"later")
    lock(monkeypatch, w / exports.MANIFEST)
    with pytest.raises(PermissionError):
        exports.publish(w, incoming, True)
    assert snapshot(w) == before


def test_changed_delivery_and_subtitle_embedding(project):
    w, cfg, run, calls, client = project
    p = info(client)
    assert client.post("/api/project/demo/sentences", json={
        "deliveries": {"1": "question"}, "revision": p["translation_revision"]}).is_success
    assert info(client)["flags"]["dirty_ids"] == [1]
    assert run() == 0
    calls.clear()
    cfg.write_text(cfg.read_text(encoding="utf8").replace("loudnorm_two_pass: false",
                   "loudnorm_two_pass: false, embed_subtitles: false"), encoding="utf8")
    assert info(client)["flags"]["next_stage"] == "mix"
    assert run() == 0 and calls == []
    before = snapshot(w)
    assert info(client)["flags"]["has_dubbed"]
    assert snapshot(w) == before


def test_switch_thuyet_minh_to_long_tieng_preserves_asr_and_translation(project, monkeypatch):
    w, cfg, run, calls, client = project
    from dub import asr as asr_mod
    from dub import segment as seg_mod
    from dub import separate as sep_mod

    write_json(w / "asr.json", {"language": "en", "duration": 4.0, "audio_source": "audio.wav", "segments": []})
    write_json(w / "vad.json", {"enabled": True, "source": "audio.wav", "speech_segments": []})
    cfg_tm = cli.apply_project_config(cli.load_config(cfg, None), w, persist=False)
    stamps = read_json(w / "stages.json")
    for st in cli.build_stages(w.name, w, cfg_tm):
        if st.name in ("download", "asr", "segment"):
            stamps[st.name] = cli._stamp(st, w.parent)
    write_json(w / "stages.json", stamps)
    sents_before = (w / "sentences.json").read_bytes()
    trans_before = (w / "translated.json").read_bytes()

    assert client.post("/api/project/demo/config", json={"mode": "long_tieng"}).is_success
    assert info(client)["flags"]["next_stage"] == "separate"

    ran = []

    def fake_sep(work, _cfg):
        ran.append("separate")
        (work / "stems").mkdir(exist_ok=True)
        for name in ("vocals.wav", "no_vocals.wav"):
            (work / "stems" / name).write_bytes((work / "audio.wav").read_bytes())

    monkeypatch.setattr(sep_mod, "run", fake_sep)
    monkeypatch.setattr(asr_mod, "run", lambda *a, **k: pytest.fail("Không được chạy lại ASR khi chỉ đổi sang lồng tiếng"))
    monkeypatch.setattr(seg_mod, "run", lambda *a, **k: pytest.fail("Không được chia lại câu khi chỉ đổi sang lồng tiếng"))

    assert run("--redo", "mix") == 0
    assert ran == ["separate"]
    assert calls == []
    assert (w / "sentences.json").read_bytes() == sents_before
    assert (w / "translated.json").read_bytes() == trans_before
    assert (w / "out/nhac_nen.m4a").is_file()
    assert info(client)["flags"]["has_dubbed"]

    # Khi người dùng chủ động --redo asr, khâu ASR dùng stems/vocals.wav và ghi đủ đầu vào vào stages.json.
    def fake_asr(work, _cfg):
        ran.append("asr")
        write_json(work / "asr.json", {"language": "en", "duration": 4.0, "audio_source": "vocals.wav", "segments": []})
        write_json(work / "vad.json", {"enabled": True, "source": "vocals.wav", "speech_segments": []})

    monkeypatch.setattr(asr_mod, "run", fake_asr)
    assert run("--redo", "asr", "--until", "asr") == 0
    assert ran == ["separate", "asr"]
    asr_inputs = read_json(w / "stages.json")["asr"]["inputs"]
    assert any(Path(k).name == "vocals.wav" for k in asr_inputs)
