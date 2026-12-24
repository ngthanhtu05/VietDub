"""Đối chiếu đầu câu, mốc cảnh và đoạn hình thực. Mọi dự án đều ở thư mục tạm."""
import subprocess

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dub import preview, sync, timeline, visual_review, web
from dub.utils import (
    decode_audio,
    media_duration,
    read_json,
    run_ffmpeg,
    wav_stamp,
    work_lock,
    write_json,
    write_wav,
)


def samples(offsets):
    rows, aligned = [], []
    for sid, delta in zip([9, 21, 4, 3], offsets):
        start = len(rows) + 2
        rows.append({"id": sid, "start": start, "end": start + .95, "en": f"{sid}.", "vi": f"{sid}."})
        aligned.append({"id": sid, "start": start + delta / 1000, "duration": .3,
                        "orig_start": start, "orig_end": start + .95, "file": f"tts_fit/{sid:04}.wav",
                        "spoken_digest": sync.digest(f"{sid}.")})
    return rows, aligned


@pytest.mark.parametrize("sign", [-1, 1])
def test_sequence_uses_signed_starts_and_chronology(sign):
    rows, aligned = samples([sign * i for i in (136, 454, 713)])
    info = visual_review.analyze(rows[::-1], aligned[::-1], [])
    assert list(info) == [9, 21, 4]
    assert [v["offset_ms"] for v in info.values()] == [sign * i for i in (136, 454, 713)]
    for v in info.values():
        assert v["flagged"]
        assert v["sequence"] == {"first_id": 9, "last_id": 4, "first_ms": sign*136, "last_ms": sign*713, "count": 3}


@pytest.mark.parametrize("why", ["speaker", "scene", "anchor", "pause", "gap", "sign", "head", "short", "text"])
def test_sequence_does_not_bridge_unrelated_starts(why):
    rows, aligned = samples([136, 300, 450])
    scenes = []
    if why == "speaker":
        rows[1]["speaker"] = "B"
    elif why == "scene":
        scenes = [3.0]
    elif why == "anchor":
        aligned[1]["is_anchor"] = True
    elif why == "pause":
        rows[0]["pause_type"] = "topic_shift"
    elif why == "gap":
        rows[0]["end"] = 2.3
    elif why == "sign":
        aligned[1]["start"] = 2.7
    elif why == "head":
        rows[1]["source_head_ms"] = 250
    elif why == "short":
        aligned[0]["start"] = 2.25
    elif why == "text":
        rows[1].update(en="One of them.", vi="Một trong số đó.")
    info = visual_review.analyze(rows, aligned, scenes)
    assert not any(v["sequence"] for v in info.values())
    assert [i for i, v in info.items() if v["flagged"]] == [4]


@pytest.mark.parametrize("offset,scene,head,crossed,flagged", [
    (150, 2, 0, False, False), (150, 2.15, 0, True, True),
    (-150, 2, 0, True, True), (-149, 1.9, 0, True, False),
    (500, 2.3, 500, True, False), (500, 2.3, 350, True, True),
    (399, 2.6, 0, False, False), (-400, 2.6, 500, False, True),
])
def test_scene_boundary_and_initial_silence(offset, scene, head, crossed, flagged):
    rows, aligned = samples([offset])
    rows[0].update(en="Press Enter.", vi="Bấm Enter.", source_head_ms=head)
    info = visual_review.analyze(rows, aligned, [scene])[9]
    assert info["kind"] == "action" and info["offset_ms"] == offset
    assert info["crossed_scene"] is crossed and info["flagged"] is flagged


def test_window_prioritizes_selected_line_and_avoids_remote_neighbors():
    rows, aligned = samples([0, 400, 0])
    rows[1].update(start=40, end=66)
    rows[2].update(start=90, end=91)
    aligned[1].update(start=40.4, duration=25)
    aligned[2].update(start=90)
    assert visual_review.window(rows, aligned, 21, 100)[:2] == (39750, 66250)
    rows[0].update(start=30, end=39)
    aligned[0].update(start=30, duration=9)
    start, stop, _ = visual_review.window(rows, aligned, 21, 100)
    assert start < 40000 and stop >= 66000 and stop - start <= 30000
    with pytest.raises(ValueError, match="ngoài video"):
        visual_review.window(rows, aligned, 21, 40)


URL = "/api/project/demo"


@pytest.fixture
def project(tmp_path):
    work = tmp_path / "work/demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work\nmode: thuyet_minh\n", encoding="utf8")
    rows, aligned = samples([0, 450, 400])
    write_json(work / "meta.json", {"duration": 5})
    write_json(work / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]}
                                         for r in rows])
    write_json(work / "translated.json", rows)
    write_json(work / "manual/qc_request.json", {"request_id": "bảo toàn"})
    write_json(work / "qc_report.json", {"total": 3, "failed": 0, "segments": []})
    for t in aligned:
        write_wav(work / t["file"], .1 * np.sin(np.arange(4800) * .17), 16000)
    write_json(work / "timeline.json", aligned)
    (work / "video.mp4").write_bytes(b"video")
    with TestClient(web.create_app(cfg, root=tmp_path)) as client:
        yield work, client


def details(client):
    res = client.get(URL)
    assert res.is_success, res.text
    return res.json()


def test_clip_uses_real_muxer_and_keeps_project_intact(project, tmp_path):
    work, client = project
    run_ffmpeg(["-f", "lavfi", "-i", "color=c=navy:s=160x90:r=25:d=5",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=5", "-c:v", "libx264", work / "video.mp4"])

    def snapshot():
        return {p: (wav_stamp(p), p.read_bytes()) for p in work.rglob("*") if p.is_file() and p.name != ".lock"}

    before = snapshot()
    data = details(client)
    assert data["visual_revision"] and not data["flags"]["has_dubbed"]
    assert data["rows"][1]["visual_review"]["flagged"]
    assert not any(r["manual_review"] or r["in_qc_prompt"] for r in data["rows"])
    res = client.post(URL + "/preview-visual", json={"revision": data["visual_revision"], "id": 21})
    assert res.is_success, res.text[:200]
    assert res.headers["content-type"] == "video/mp4" and res.headers["cache-control"] == "no-store"
    assert [res.headers[f"X-VietDub-{k}-Ms"] for k in ("Start", "End")] == ["1750", "5000"]
    path = tmp_path / "test.mp4"
    path.write_bytes(res.content)
    assert abs(media_duration(path) - 3.25) <= .05
    wave = decode_audio(path, 16000)
    for ms in (250, 1700, 2650):
        assert np.max(np.abs(wave[(ms-150)*16:(ms-30)*16])) < .005
        assert np.max(np.abs(wave[(ms+50)*16:(ms+250)*16])) > .05
    assert snapshot() == before


def test_only_current_scene_cache_and_effective_speech_are_used(project):
    work, client = project
    from dub.tts import text_hash
    timing = read_json(work / "timeline.json")
    timing[0]["start"] = 2.25
    timing[0]["spoken_digest"] = sync.digest("Nhấn Enter.")
    write_json(work / "shortened.json", {"9": {"src": text_hash("9."), "vi": "Nhấn Enter."}})
    write_json(work / "timeline.json", timing)
    write_json(work / "vad.json", {"speech_segments": [{"start": 3.3, "end": 4}]})
    cache = {"video_sig": wav_stamp(work / "video.mp4"), "scene_cfg": timeline.scene_config({}),
             "scene_times": [-1, 2.1, 5, "hỏng"]}
    write_json(work / "anchors.json", cache)
    data = details(client)
    first, second, _ = (r["visual_review"] for r in data["rows"])
    assert first["flagged"] and first["scene_ms"] == 2100 and first["kind"] == "action"
    assert not second["flagged"] and second["head_ms"] == 300
    for stale in ({"video_sig": [1, 2]}, {"scene_cfg": {}}):
        write_json(work / "anchors.json", {**cache, **stale})
        first = details(client)["rows"][0]["visual_review"]
        assert first["scene_ms"] is None and not first["flagged"]


@pytest.mark.parametrize("change", ["video", "missing", "file", "wav", "vad", "edits", "timeline", "source", "id"])
def test_stale_or_invalid_preview_is_rejected_before_ffmpeg(project, change, monkeypatch):
    work, client = project
    data = details(client)
    body = {"revision": data["visual_revision"], "id": 21}
    assert body["revision"]
    if change == "video":
        (work / "video.mp4").write_bytes(b"changed video")
    elif change == "missing":
        (work / "video.mp4").unlink()
    elif change == "wav":
        write_wav(work / "tts_fit/0021.wav", np.zeros(7200), 24000)
    elif change == "vad":
        write_json(work / "vad.json", {"enabled": False})
    elif change == "edits":
        sync.mark_edited(work, [21])
    elif change == "source":
        rows = read_json(work / "sentences.json")
        rows[0]["text"] = "Changed."
        write_json(work / "sentences.json", rows)
    elif change == "id":
        body["id"] = True
    else:
        tl = read_json(work / "timeline.json")
        if change == "file":
            tl[1]["file"] = "../outside.wav"
        else:
            tl[1]["start"] += .2
        write_json(work / "timeline.json", tl)
    monkeypatch.setattr(preview.subprocess, "run", lambda *a, **k: pytest.fail("Không được gọi FFmpeg"))
    if change in ("file", "missing", "source", "edits"):
        fresh = details(client)
        assert fresh["visual_revision"] is None and not any(r["visual_review"] for r in fresh["rows"])
    assert client.post(URL + "/preview-visual", json=body).status_code == 400


def test_export_block_stays_in_force_for_overrun_during_review(project):
    work, client = project
    write_json(work / "meta.json", {"duration": 4.5})
    data = details(client)
    assert data["flags"]["export_blocked"] and data["visual_revision"]
    rows = read_json(work / "translated.json")
    tl = read_json(work / "timeline.json")
    assert visual_review.window(rows, tl, 4, 4.5)[1] == 4500
    with pytest.raises(ValueError, match="vượt thời lượng"):
        sync.validate_timeline(work, rows, tl, 4.5)
    write_json(work / "meta.json", {"duration": 4.2})
    data = details(client)
    assert data["rows"][0]["visual_review"] and not data["rows"][-1]["visual_review"]


def test_locked_project_and_ffmpeg_timeout(project, monkeypatch):
    work, client = project
    body = {"revision": details(client)["visual_revision"], "id": 21}
    with work_lock(work):
        assert client.post(URL + "/preview-visual", json=body).status_code == 409

    def fail(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(preview.subprocess, "run", fail)
    res = client.post(URL + "/preview-visual", json=body)
    assert res.status_code == 400 and "quá lâu" in res.json()["detail"]
