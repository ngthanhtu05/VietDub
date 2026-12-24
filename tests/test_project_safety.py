"""Bảo toàn bản nhập và bản biên tập. Mọi đầu ra đều ở tmp_path."""
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dub import cli, download, source_review, sync, web
from dub.utils import log, read_json, run_ffmpeg, work_lock, write_json


@pytest.fixture
def project(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {tmp_path.as_posix()}/work\nmode: thuyet_minh\n"
                   "asr:\n  vad:\n    enabled: false\nalign:\n  scene_detect: false\n", encoding="utf-8")
    work = tmp_path / "work/clip"
    work.mkdir(parents=True)
    yield work, cfg
    for h in list(log.handlers):
        h.close()
        log.removeHandler(h)


def video(path, color="blue"):
    path.parent.mkdir(exist_ok=True)
    run_ffmpeg(["-f", "lavfi", "-i", f"color=c={color}:s=64x64:d=1",
                "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "libx264", "-c:a", "aac", path])
    return path


def run(cfg, source, *options):
    return cli.main([str(source), "--config", str(cfg), "--until", "download", *options])


@pytest.mark.parametrize("vid", ["_abcdefghij", "-abcdefghij", "aBcdefghij_"])
def test_youtube_project_id_roundtrip(project, monkeypatch, vid):
    w, cfg = project
    url = f"https://youtu.be/{vid}"
    key = download.video_id(url)
    assert not key.startswith(("_", "-"))
    assert download.video_id(vid) == download.video_id(f"https://www.youtube.com/watch?v={vid}") == key
    calls = []

    def remote(source, incoming, config):
        calls.append(source)
        video(incoming / "video.mp4")
        return {"id": vid, "url": url, "title": "Thử"}

    monkeypatch.setattr(download, "_download_youtube", remote)
    assert run(cfg, url) == run(cfg, key) == run(cfg, url) == 0
    assert calls == [url]
    assert read_json(w.parent / key / "meta.json")["id"] == vid
    with TestClient(web.create_app(cfg)) as client:
        assert key in [i["id"] for i in client.get("/api/bootstrap").json()["projects"]]
        assert client.get("/api/project/" + key).status_code == 200
        monkeypatch.setattr(web.JobManager, "start", lambda self, label, args, root, pid: "1")
        for source in (url, key):
            response = client.post("/api/jobs/run", json={"action": "run", "source": source})
            assert response.json()["project_id"] == key
        assert client.post("/api/jobs/run", json={"action": "run", "source": "-abcdefghij"}).status_code == 400
    if key != vid:
        assert run(cfg, key, "--redo", "download") == 0
        assert calls == [url, url]


def test_youtube_alias_does_not_expose_internal_folder_or_accept_different_id(project, monkeypatch):
    w, cfg = project
    vid = "_abcdefghij"
    internal = w.parent / vid
    write_json(internal / "meta.json", {"title": "Nội bộ"})
    key = download.video_id(vid)
    assert cli._project_work(cli.load_config(cfg, None), vid) == w.parent / key

    def wrong_id(source, incoming, config):
        assert source == "https://youtu.be/" + vid
        return {"id": "abcdefghij", "title": "Khác mã"}

    monkeypatch.setattr(download, "_download_youtube", wrong_id)
    assert run(cfg, vid) == 1
    assert not (w.parent / key / "meta.json").exists()
    assert read_json(internal / "meta.json") == {"title": "Nội bộ"}
    with TestClient(web.create_app(cfg)) as client:
        assert client.get("/api/project/" + vid).status_code == 404


def snapshot(work):
    return {p.relative_to(work): p.read_bytes() for p in work.rglob("*")
            if p.is_file() and p.name not in ("run.log", ".lock")}


def test_local_collision_before_writes_and_detached_project(project, tmp_path):
    w, cfg = project
    a = video(tmp_path / "a/clip.mp4")
    b = video(tmp_path / "b/clip.mp4", "red")
    assert run(cfg, a, "--voice", "Hải Đăng") == 0
    before = snapshot(w)
    assert run(cfg, a) == 0
    assert run(cfg, b, "--voice", "Giọng khác") == 1
    assert cli.main(["delete", str(b), "--config", str(cfg), "--yes"]) == 1
    assert snapshot(w) == before
    a.write_bytes(b"new")
    assert run(cfg, a, "--mode", "long_tieng") == 1
    a.unlink()
    assert run(cfg, w.name) == 0
    assert snapshot(w) == before


def test_failed_reimport_preserves_all_files(project, tmp_path):
    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src, "--voice", "Hải Đăng") == 0
    (w / "subs_en.vtt").write_bytes(b"WEBVTT")
    (w / "video.notes").write_text("keep")
    for name in ("sentences", "translated", "phonemes"):
        write_json(w / (name + ".json"), [])
    before = snapshot(w)
    src.write_bytes(b"bad")
    assert run(cfg, src, "--voice", "Khác", "--redo", "download") == 1
    assert snapshot(w) == before


@pytest.mark.parametrize("failure", [PermissionError, KeyboardInterrupt])
def test_publish_rollback(project, tmp_path, monkeypatch, failure):
    w, _ = project
    src = video(tmp_path / "clip.mp4")
    for name in ("video.mp4", "audio.wav", "subs_en.vtt", "video.extra"):
        (w / name).write_bytes(b"old")
    write_json(w / "meta.json", {"url": str(src), "local_signature": download.local_signature(str(src))})
    before = snapshot(w)
    real = Path.replace

    def fail_once(path, target):
        if target == w / "meta.json":
            monkeypatch.setattr(Path, "replace", real)
            raise failure()
        return real(path, target)

    monkeypatch.setattr(Path, "replace", fail_once)
    with pytest.raises(failure):
        download.run(str(src), w, {})
    assert snapshot(w) == before


def test_audio_only_is_not_a_video(project, tmp_path):
    w, _ = project
    src = tmp_path / "clip.wav"
    run_ffmpeg(["-f", "lavfi", "-i", "sine=duration=1", src])
    with pytest.raises(RuntimeError):
        download.run(str(src), w, {})
    assert not snapshot(w)


@pytest.mark.parametrize("lock", ["none", "temporary", "persistent"])
def test_preserve_manual_source_then_backup_before_explicit_redo(project, monkeypatch, lock):
    w, cfg = project
    rows = [{"id": 1, "text": "Original.", "start": 0, "end": 1}]
    write_json(w / "sentences.json", rows)
    write_json(w / "asr.json", {"model": "human_subtitles", "segments": [
        {"words": [{"word": "Original.", "start": 0, "end": 1}]}]})
    with TestClient(web.create_app(cfg)) as client:
        result = client.post("/api/project/clip/source", json={
            "updates": {"1": "Corrected."}, "revision": sync.digest(rows)})
        assert result.is_success, result.text
    edited = read_json(w / "sentences.json")
    assert not source_review.current_review(w, edited)
    write_json(w / "translated.json", [{"id": 1, "en": "Corrected.", "vi": "Đã sửa.", "start": 0, "end": 1}])
    write_json(w / "phonemes.json", {"AI": "test"})
    cfg_obj = cli.load_config(cfg, None)
    stages = cli.build_stages("clip", w, cfg_obj)
    for stage in stages[:3]:
        if stage.enabled:
            for p in stage.outputs:
                if not p.exists():
                    p.write_text("{}")
    write_json(w / "stages.json", {s.name: cli._stamp(s, w.parent) for s in stages[:4]})
    with cfg.open("a", encoding="utf-8") as f:
        f.write("segment:\n  max_words: 42\n")
    args = ["clip", "--config", str(cfg), "--until", "segment"]
    assert cli.main(args) == 0
    assert read_json(w / "sentences.json") == edited
    rename = Path.rename
    attempts = []

    def simulate_lock(path, target):
        if path.parent == w / "backups" and path.suffix == ".tmp":
            attempts.append(path)
            if lock == "persistent" or (lock == "temporary" and len(attempts) == 1):
                raise PermissionError("Thư mục đang bị khóa")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", simulate_lock)
    if lock == "persistent":
        before = snapshot(w)
        assert cli.main(args + ["--redo", "segment"]) == 1
        assert 1 < len(attempts) <= 5
        assert len(set(attempts)) == 1
        assert all((w / path).read_bytes() == data for path, data in before.items())
        assert not any(p.suffix != ".tmp" for p in (w / "backups").iterdir())
        return
    assert cli.main(args + ["--redo", "segment"]) == 0
    if lock == "temporary":
        assert len(attempts) >= 2 and len(set(attempts)) == 1
    assert read_json(w / "sentences.json")[0]["text"] == "Original."
    backup, = (w / "backups").iterdir()
    assert read_json(backup / "sentences.json") == edited
    for name in ("translated.json", "phonemes.json", "manual/source.json"):
        assert read_json(backup / name) == read_json(w / name)


@pytest.mark.parametrize("name", ["qc_report.json", "project.json", "meta.json", "translated.json"])
def test_broken_project_isolated(project, name):
    w, cfg = project
    write_json(w.parent / "good1/meta.json", {"title": "Được"})
    write_json(w.parent / "good2/meta.json", {"title": "Tốt"})
    (w / name).write_text("{")
    with TestClient(web.create_app(cfg)) as client:
        items = {p["id"]: p for p in client.get("/api/bootstrap").json()["projects"]}
        assert name in items["clip"]["error"]
        for valid in ("good1", "good2"):
            assert not items[valid].get("error")
            assert client.get("/api/project/" + valid).is_success
        assert client.get("/api/project/clip").status_code == 400
        if name == "project.json":
            assert client.post("/api/project/clip/config", json={"voice": "Khác"}).status_code == 400
    assert (w / name).read_text() == "{"


@pytest.mark.parametrize("cmd", [["audit-terms"], ["qc-report", "--recompute"]])
def test_cli_writers_respect_lock(project, cmd, capsys):
    w, cfg = project
    write_json(w / "translated.json", [])
    write_json(w / "timeline.json", [])
    before = snapshot(w)
    with work_lock(w):
        assert cli.main([*cmd, "clip", "--config", str(cfg)]) == 1
    assert "tiến trình" in capsys.readouterr().out
    assert snapshot(w) == before


def test_forced_stop_and_recovery_on_next_cli_call(project, tmp_path):
    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src) == 0
    cli.setup_logging(False)
    (w / "subs_en.vtt").write_text("WEBVTT")
    before = snapshot(w)
    # Tiến trình thử dừng ngay sau khi chuyển bản WAV cũ vào thư mục dự phòng.
    script = """
import os, sys
from pathlib import Path
from dub import download
from dub.utils import work_lock
w = Path(sys.argv[1])
incoming = Path(sys.argv[2])
real = Path.replace
def stop(self, target):
    result = real(self, target)
    if self == w / "audio.wav":
        os._exit(72)
    return result
Path.replace = stop
with work_lock(w):
    download._publish(w, incoming)
"""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "video.mp4").write_bytes(b"another video")
    result = subprocess.run([sys.executable, "-c", script, str(w), str(incoming)], check=False, timeout=30)
    assert result.returncode == 72
    assert (w / download.PENDING_IMPORT).exists()
    assert web.list_projects(w.parent)[0]["error"]
    with TestClient(web.create_app(cfg)) as client:
        assert client.get("/api/project/clip").status_code == 400
    assert run(cfg, w.name) == 0
    assert not (w / download.PENDING_IMPORT).exists()
    assert snapshot(w) == before


def test_reimport_uses_complete_bundle_and_keeps_user_files(project, tmp_path):
    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src) == 0
    (w / "subs_en.vtt").write_text("WEBVTT")
    (w / "video.notes").write_text("keep")
    write_json(w / "project.json", {"topic": "old", "voice": "Hải Đăng"})
    assert run(cfg, w.name, "--redo", "download", "--voice", "Trúc Ly") == 0
    assert read_json(w / "project.json") == {"topic": "old", "voice": "Trúc Ly"}
    assert not (w / "subs_en.vtt").exists()
    assert (w / "video.notes").read_text() == "keep"
    assert read_json(w / "meta.json")["local_signature"] == download.local_signature(str(src))
    assert not list(w.glob(".import-*"))


def test_failed_extraction_does_not_commit_settings(project, tmp_path, monkeypatch):
    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src, "--voice", "Hải Đăng") == 0
    before = snapshot(w)

    def broken(*args, **kwargs):
        raise RuntimeError("FFmpeg lỗi thử nghiệm")

    monkeypatch.setattr(download, "run_ffmpeg", broken)
    assert run(cfg, src, "--mode", "long_tieng", "--redo", "download") == 1
    assert snapshot(w) == before


def test_legacy_local_id_cannot_be_replaced_by_youtube_or_changed_file(project, tmp_path):
    _, cfg = project
    vid = "dQw4w9WgXcQ"
    src = tmp_path / (vid + ".mp4")
    src.write_bytes(b"new")
    w = tmp_path / "work" / vid
    write_json(w / "meta.json", {"url": str(src), "id": vid})
    for name in ("audio.wav", "video.mp4"):
        (w / name).write_bytes(b"old")
    before = snapshot(w)
    assert run(cfg, vid) == 0
    assert run(cfg, src) == 1
    assert run(cfg, "https://youtu.be/" + vid) == 1
    assert snapshot(w) == before


def test_same_length_changed_mtime_is_not_reused(project, tmp_path):
    import os
    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src) == 0
    before = snapshot(w)
    stamp = src.stat().st_mtime_ns + 2_000_000_000
    os.utime(src, ns=(stamp, stamp))
    assert run(cfg, src) == 1
    assert snapshot(w) == before


def test_manual_merge_after_review_keeps_previous_version(project):
    w, cfg = project
    rows = [{"id": i, "text": text, "start": i, "end": i+1} for i, text in enumerate(("Open.", "Close."), 1)]
    write_json(w / "sentences.json", rows)
    write_json(w / "manual/source_review.json", {"source": sync.digest(rows), "context": {"topic": "Cửa"}})
    with TestClient(web.create_app(cfg)) as client:
        res = client.post("/api/project/clip/source", json={
            "revision": sync.digest(rows), "updates": {"1": "Open it."}, "actions": {"2": "merge"}})
        assert res.is_success, res.text
    newer = read_json(w / "sentences.json")
    assert len(newer) == 1 and newer[0]["text"] == "Open it. Close."
    assert source_review.protected_source(w, newer)
    assert not source_review.current_review(w, newer)
    folder, = (w / "backups").iterdir()
    assert read_json(folder / "sentences.json") == rows
    assert source_review.current_review(folder, rows)["context"]["topic"] == "Cửa"


def test_legacy_manual_source_without_marker(project):
    w, _ = project
    rows = [{"id": 1, "start": 0, "end": 1, "text": "Edited."}]
    write_json(w / "sentences.prev.json", [])
    write_json(w / "manual/source.json", {"source": sync.digest(rows)})
    assert source_review.protected_source(w, rows)
    assert not source_review.protected_source(w, [{**rows[0], "text": "Other."}])


def test_recompute_does_not_replace_existing_qc_request(project):
    w, cfg = project
    write_json(w / "translated.json", [{"id": 1, "start": 0, "end": 1, "en": "Hi.", "vi": "Xin chào."}])
    write_json(w / "timeline.json", [{"id": 1, "start": 0, "duration": 1, "speed": 1, "orig_start": 0, "orig_end": 1}])
    write_json(w / "manual/qc_request.json", {"request_id": "pending"})
    assert cli.main(["qc-report", "clip", "--recompute", "--config", str(cfg)]) == 0
    assert (w / "qc_report.json").is_file()
    assert read_json(w / "manual/qc_request.json") == {"request_id": "pending"}


@pytest.mark.parametrize("fault", ["network", "video", "audio", "duration"])
def test_remote_failure_cannot_publish_incomplete_media(project, tmp_path, monkeypatch, fault):
    _, cfg = project
    vid = "dQw4w9WgXcQ"
    w = tmp_path / "work" / vid
    url = "https://youtu.be/" + vid
    write_json(w / "meta.json", {"id": vid, "url": url})
    for name in ("video.mp4", "audio.wav", "subs_en.vtt"):
        (w / name).write_bytes(b"old")
    write_json(w / "stages.json", {"download": {"config": "old"}})
    before = snapshot(w)

    def fake_youtube(source, incoming, config):
        assert incoming.parent == w
        if fault == "network":
            raise RuntimeError("Lỗi mạng")
        if fault == "audio":
            run_ffmpeg(["-f", "lavfi", "-i", "color=s=64x64:d=1", incoming / "video.mp4"])
        elif fault == "video":
            (incoming / "video.mp4").write_bytes(b"broken")
        else:
            video(incoming / "video.mp4")
        return {"url": source, "id": vid, "title": vid, "human_subtitles": None}

    monkeypatch.setattr(download, "_download_youtube", fake_youtube)
    if fault == "duration":
        monkeypatch.setattr(download, "media_duration", lambda p: 0)
    assert run(cfg, url, "--voice", "Khác", "--redo", "download") == 1
    assert snapshot(w) == before


def test_failed_backup_stops_before_source_edit(project, monkeypatch):
    w, cfg = project
    rows = [{"id": i, "text": "Example.", "start": i, "end": i + 1} for i in (1, 2)]
    write_json(w / "sentences.json", rows)
    write_json(w / "translated.json", [{"vi": "Ví dụ."}])
    write_json(w / "phonemes.json", {"AI": "test"})
    before = snapshot(w)

    def no_space(*args):
        raise OSError("Không đủ dung lượng")

    monkeypatch.setattr(source_review.shutil, "copyfile", no_space)
    with TestClient(web.create_app(cfg)) as client:
        resp = client.post("/api/project/clip/source", json={
            "revision": sync.digest(rows), "updates": {}, "actions": {"2": "drop"}})
        assert resp.status_code == 400
    assert snapshot(w) == before


def test_damaged_config_is_not_overwritten_by_cli(project, tmp_path):
    w, cfg = project
    path = w / "project.json"
    path.write_bytes(b"{")
    assert run(cfg, video(tmp_path / "clip.mp4"), "--voice", "Hải Đăng") == 1
    assert path.read_bytes() == b"{"
    assert not (w / "video.mp4").exists()


def test_local_short_and_dash_filenames_map_to_valid_project_ids(project, tmp_path):
    from dub.utils import PROJECT_ID_RE, delete_project

    _, cfg = project
    for stem, expected in [("-demo", "demo"), ("1", "v_1"), ("a", "v_a"), ("--x", "v_x"), ("---", "video")]:
        assert download.slug(stem) == expected
        assert PROJECT_ID_RE.fullmatch(expected) and not expected.startswith(("_", "-"))

    for filename, expected_id in [("1.mp4", "v_1"), ("-demo.mp4", "demo")]:
        src = video(tmp_path / filename)
        assert download.video_id(str(src)) == expected_id
        assert run(cfg, src) == 0
        cli.setup_logging(False)
        ids = {p["id"] for p in web.list_projects(tmp_path / "work", cfg)}
        assert expected_id in ids
        assert delete_project(tmp_path / "work", expected_id)["ok"]


def test_segment_auto_rerun_backs_up_existing_translation(project):
    w, cfg = project
    asr_data = {
        "language": "en", "duration": 3.0, "audio_source": "audio.wav",
        "segments": [{"start": 0.0, "end": 2.0, "text": "Hello world.",
                      "words": [{"start": 0.0, "end": 1.0, "word": " Hello", "p": 0.99},
                                {"start": 1.0, "end": 2.0, "word": " world.", "p": 0.99}]}],
    }
    old_sents = [{"id": 1, "start": 0.0, "end": 2.0, "text": "Old sentence."}]
    old_trans = [{"id": 1, "start": 0.0, "end": 2.0, "en": "Old sentence.", "vi": "Câu cũ."}]
    write_json(w / "asr.json", asr_data)
    write_json(w / "sentences.json", old_sents)
    write_json(w / "translated.json", old_trans)
    for name in ("video.mp4", "audio.wav", "meta.json"):
        (w / name).write_bytes(b"{}" if name.endswith(".json") else b"x")
    stages = cli.build_stages("clip", w, cli.load_config(cfg, None))
    write_json(w / "stages.json", {s.name: cli._stamp(s, w.parent) for s in stages[:4]})
    with cfg.open("a", encoding="utf-8") as f:
        f.write("segment:\n  max_words: 30\n")
    assert cli.main(["clip", "--config", str(cfg), "--until", "segment"]) == 0
    assert read_json(w / "sentences.json")[0]["text"] == "Hello world."
    backup, = (w / "backups").iterdir()
    assert read_json(backup / "sentences.json") == old_sents
    assert read_json(backup / "translated.json") == old_trans


def test_studio_recover_endpoint_restores_interrupted_journals(project, tmp_path):
    from dub import translation_transaction

    w, cfg = project
    src = video(tmp_path / "clip.mp4")
    assert run(cfg, src) == 0
    cli.setup_logging(False)
    rows = [{"id": 1, "start": 0.0, "end": 1.0, "text": "Hello."}]
    trans = [{"id": 1, "start": 0.0, "end": 1.0, "en": "Hello.", "vi": "Xin chào."}]
    write_json(w / "sentences.json", rows)
    write_json(w / "translated.json", trans)
    before = snapshot(w)

    # 1) Giả lập dừng giữa giao dịch sửa lời (pending_translation_import.json)
    script = """
import os, sys
from pathlib import Path
from dub import translation_transaction
from dub.utils import work_lock, write_json
w = Path(sys.argv[1])
with work_lock(w):
    with translation_transaction.writing(w, group="edit"):
        write_json(w / "translated.json", [{"id": 1, "start": 0.0, "end": 1.0, "en": "Hello.", "vi": "Dở dang."}])
        os._exit(73)
"""
    res = subprocess.run([sys.executable, "-c", script, str(w)], check=False, timeout=30)
    assert res.returncode == 73
    assert (w / translation_transaction.JOURNAL).is_file()
    items = web.list_projects(w.parent, cfg)
    assert items[0]["error"] and items[0].get("can_recover") is True

    with TestClient(web.create_app(cfg)) as client:
        assert client.get("/api/project/clip").status_code == 400
        with work_lock(w):
            assert client.post("/api/project/clip/recover", json={}).status_code == 409
        rec = client.post("/api/project/clip/recover", json={})
        assert rec.status_code == 200 and rec.json() == {"ok": True, "recovered": True}
        assert not (w / translation_transaction.JOURNAL).exists()
        assert snapshot(w) == before
        assert client.get("/api/project/clip").status_code == 200

        # 2) Nhật ký hỏng trả 400 và giữ nguyên nhật ký để kiểm tra.
        write_json(w / translation_transaction.JOURNAL, {"key": "bad", "previous": {}})
        bad = client.post("/api/project/clip/recover", json={})
        assert bad.status_code == 400
        assert (w / translation_transaction.JOURNAL).is_file()
