"""Nghe thử, đối chiếu SRT và hoàn tác trên dự án tạm."""
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from dub import (
    cli,
    edit_history,
    mix,
    preview,
    sync,
    translate,
    translation_transaction,
    tts,
    web,
)
from dub.utils import read_json, work_lock, write_json, write_wav

URL = "/api/project/demo/"


def snapshot(w):
    return {p.relative_to(w): (p.stat().st_mtime_ns, p.read_bytes()) for p in w.rglob("*")
            if p.is_file() and p.name != ".lock"}


@pytest.fixture
def studio(tmp_path):
    w = tmp_path / "work/demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {w.parent.as_posix()}\nmode: thuyet_minh\n"
                   "prosody: {enabled: true}\nalign: {dynamic_timeline: true, scene_detect: false}\n"
                   "tts: {vieneu: {voice: Hải Đăng}, qc: {whisper: false}}\n"
                   "mix: {subtitle_max_chars: 22, subtitle_min_duration: 1.2}\n", encoding="utf8")
    rows = [{"id": sid, "start": i * 2, "end": i * 2 + 1.6, "en": en, "vi": vi}
            for i, (sid, en, vi) in enumerate([(9, "First.", "Câu đầu."),
                                               (20, "Only 1.234 seconds.", "Chỉ 1,234 giây."),
                                               (2, "Last.", "Câu cuối.")])]
    write_json(w / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]} for r in rows])
    write_json(w / "translated.json", rows)
    write_json(w / "meta.json", {"duration": 6})
    write_json(w / "phonemes.json", {"Carbon": "kˈɑːbən"})
    write_json(w / "shortened.json", {"9": {"src": tts.text_hash(rows[0]["vi"]), "vi": "Mở bài."}})
    write_wav(w / "audio.wav", np.sin(np.arange(16000 * 6) * .09) * .1, 16000)
    write_json(w / "manual/qc_request.json", {"request_id": "pending"})
    index, tl = {}, []
    for row in rows:
        sid = row["id"]
        name = f"tts/{sid:04d}.wav"
        write_wav(w / name, np.ones(48000) * .1, 48000)
        index[str(sid)] = {"duration": 1., "key": "saved", "qc_key": "done"}
        tl.append({"id": sid, "start": row["start"]+.1, "duration": 1., "file": name, "orig_start": row["start"],
                   "orig_end": row["end"], "spoken_digest": sync.digest("Mở bài." if sid == 9 else row["vi"])})
    write_json(w / "tts/index.json", index)
    write_json(w / "timeline.json", tl)
    write_json(w / "qc_report.json", {"total": 3, "failed": 0, "segments": []})
    (w / "out").mkdir()
    (w / "out/dubbed.mp4").write_bytes(b"original")
    with TestClient(web.create_app(cfg)) as c:
        yield w, c, rows


def test_missing_ipa_table_is_not_an_explicit_clear(studio):
    work, client, _ = studio
    before = snapshot(work)
    for body in ({}, {"phonemes": None}, {"phonemes": ""}, {"phonemes": []}):
        assert client.post(URL + "phonemes", json=body).status_code == 400
        assert snapshot(work) == before
    assert client.post(URL + "phonemes", json={"phonemes": {}}).is_success
    assert read_json(work / "phonemes.json") == {}


@pytest.mark.parametrize("table", [
    {"Tên": None}, {"Tên": False}, {"Tên": []}, {"Tên": 1}, {"Tên": "  "}, {"Tên": "/. /"},
    {" ": "ipa"}, {"Carbon": "kˈɑːbən", " carbon ": "kˈɛbən"},
])
def test_invalid_ipa_entry_cannot_replace_or_preview_a_dictionary(studio, table):
    work, client, rows = studio
    before = snapshot(work)
    for path, extra in [("phonemes", {}), ("phonemes", {"preview": True}),
                        ("preview-line", {"kind": "text", "id": 9, "revision": sync.digest(rows)})]:
        result = client.post(URL + path, json={"phonemes": table, **extra})
        assert result.status_code == 400 and "phonemes" in result.text
    assert snapshot(work) == before


@pytest.mark.parametrize("field", ["source_revision", "draft_scope"])
def test_editor_rejects_old_source_and_foreign_draft_before_writes(studio, field):
    work, client, _ = studio
    project = client.get(URL.rstrip("/")).json()
    guard = {key: project[key] for key in ("source_revision", "draft_scope")}
    assert guard["draft_scope"] == client.get("/api/bootstrap").json()["projects"][0]["draft_scope"]
    guard[field] = "khác"
    before = snapshot(work)
    for path, body in [
        ("sentences", {"revision": project["translation_revision"], "updates": {"9": "Không được ghi."}}),
        ("phonemes", {"revision": project["ipa_revision"], "phonemes": {}}),
    ]:
        assert client.post(URL + path, json={**guard, **body}).status_code == 409
        assert snapshot(work) == before


@pytest.mark.parametrize("sid,expected", [(20, [9, 20, 2]), (2, [20, 2]), (9, [9, 20])])
def test_text_is_actual_input_with_chronological_neighbors(studio, sid, expected):
    w, c, rows = studio
    before = snapshot(w)
    body = {"id": sid, "revision": sync.digest(rows), "kind": "text", "context": True, "updates": {"20": "AI chờ 60s."},
            "phonemes": {"AI": "ˈeɪ ˈaɪ"}}
    data = c.post(URL + "preview-line", json=body).json()
    assert [r["id"] for r in data["lines"]] == expected
    assert data["lines"][expected.index(20)]["tts"] == "A I chờ sáu mươi giây."
    if 9 in expected:
        assert data["lines"][0]["vi"] == "Mở bài."
    assert snapshot(w) == before


def test_draft_cache_ipa_tone_and_no_project_writes(studio, monkeypatch):
    w, c, rows = studio
    before = snapshot(w)
    calls = []

    def generate(self, cfg, dictionary, jobs):
        calls.append((dictionary, jobs))
        return {j["id"]: np.ones(tts.SR // 2, dtype=np.float32) * .2 for j in jobs}

    monkeypatch.setattr(preview.VoicePreview, "_generate", generate)
    body = {"id": 20, "revision": sync.digest(rows), "kind": "draft", "token": "test", "context": True,
            "updates": {"20": "Carbon giảm -5%."}, "deliveries": {"20": "calm"}}
    for _ in range(2):
        res = c.post(URL + "preview-line", json=body)
        assert res.is_success and res.headers["content-type"] == "audio/wav"
        assert sf.info(io.BytesIO(res.content)).duration == pytest.approx(2.3)
    assert len(calls) == 1
    assert [job["id"] for job in calls[0][1]] == [9, 20, 2]
    assert calls[0][1][1]["text"] == "Carbon giảm âm năm phần trăm."
    body["deliveries"]["20"] = "excited"
    c.post(URL + "preview-line", json=body).raise_for_status()
    assert calls[0][1][1]["temperature"] != calls[-1][1][0]["temperature"]
    body["phonemes"] = {"Carbon": "kˈɪbən"}
    c.post(URL + "preview-line", json=body).raise_for_status()
    assert len(calls) == 3 and calls[2][0]["carbon"] == "kˈɪbən"
    assert [j["id"] for j in calls[-1][1]] == [20]
    assert snapshot(w) == before


def test_original_and_aligned_never_read_unsaved_text(studio):
    w, c, rows = studio
    before = snapshot(w)
    for kind, duration in [("aligned", 5), ("original", 5.6)]:
        res = c.post(URL + "preview-line", json={"kind": kind, "revision": sync.digest(rows),
                     "context": True, "id": 20, "updates": {"20": ""}})
        assert res.is_success and sf.info(io.BytesIO(res.content)).duration == pytest.approx(duration)
    assert snapshot(w) == before
    sync.mark_edited(w, [20])
    assert c.post(URL + "preview-line", json={"id": 20, "kind": "aligned", "revision": sync.digest(rows)}).status_code == 400


@pytest.mark.parametrize("bad", [{"id": True}, {"id": 1234}, {"revision": "old"},
                                  {"deliveries": {"20": "bad"}}, {"updates": {"2": "  "}}])
def test_preview_rejects_invalid_edits(studio, bad):
    w, c, rows = studio
    before = snapshot(w)
    res = c.post(URL + "preview-line", json={"kind": "draft", "id": 20, "revision": sync.digest(rows), "token": "x", **bad})
    assert res.status_code == 400
    assert snapshot(w) == before


def test_cancel_only_stops_own_worker_and_leaves_no_audio(studio, monkeypatch):
    w, c, rows = studio
    before = snapshot(w)
    started, stopped = threading.Event(), threading.Event()

    class Worker:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def communicate(self, payload, **kw):
            started.set()
            assert stopped.wait(10)
            return None, ""

        def poll(self):
            return None

        def terminate(self):
            stopped.set()

    monkeypatch.setattr(preview.subprocess, "Popen", Worker)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(c.post, URL + "preview-line",
                             json={"id": 20, "revision": sync.digest(rows), "kind": "draft", "token": "first"})
        assert started.wait(12)
        assert not c.post("/api/preview-line/cancel", json={"token": "second"}).json()["stopped"]
        assert c.post("/api/preview-line/cancel", json={"token": "first"}).json()["stopped"]
        assert "hủy" in future.result().json()["detail"]
    assert snapshot(w) == before


def test_preview_matches_all_three_export_files_and_marks_drafts(studio, tmp_path):
    w, c, rows = studio
    before = snapshot(w)
    body = {"revision": sync.digest(rows)}
    result = c.post(URL + "preview-subtitles", json=body).json()
    assert result["aligned"]
    by_id = {r["id"]: r for r in rows}
    subs = mix.subtitle_entries(read_json(w / "timeline.json"), by_id, {9: "Mở bài."})
    mix.write_subtitle_files(tmp_path, subs, by_id, {"subtitle_max_chars": 22})
    for track, frames in result["tracks"].items():
        expected = "\n".join(f"{i}\n{f['start']} --> {f['end']}\n{f['text']}\n" for i, f in enumerate(frames, 1))
        assert (tmp_path / f"{track}.srt").read_text(encoding="utf8") == expected
    body["updates"] = {"9": "Đây là một bản nháp rất dài, cần kiểm tra cách ngắt phụ đề."}
    data = c.post(URL + "preview-subtitles", json=body).json()
    assert not data["aligned"] and data["tracks"]["song_ngu"][0]["issues"]
    assert "bản nháp" in data["tracks"]["song_ngu"][0]["text"]
    assert snapshot(w) == before


def test_subtitle_rates_use_display_time_and_preserve_draft(studio):
    w, c, rows = studio
    before = snapshot(w)
    body = {"revision": sync.digest(rows)}
    data = c.post(URL + "preview-subtitles", json=body).json()
    assert data["aligned"] and data["cps_limit"] == 20
    frame = data["tracks"]["song_ngu"][0]
    assert frame["id"] == 9 and frame["text"] == "Mở bài.\nFirst."
    # Bắt đầu ở 0,1 và giữ tới 1,6 dù chỉ đọc trong một giây.
    assert frame["cps"] == pytest.approx({"vi": 7/1.5, "en": 6/1.5})
    assert not frame["fast_languages"]
    body["updates"] = {"9": "Một   hai\nba " + "a"*24}
    draft = c.post(URL + "preview-subtitles", json=body).json()
    assert not draft["aligned"]
    first = draft["tracks"]["song_ngu"][0]
    assert first["cps"] == {"vi": 35/1.6, "en": 6/1.6}
    assert first["fast_languages"] == ["vi"]
    assert draft["tracks"]["vi"][0]["cps"] == {"vi": 35/1.6}
    assert draft["tracks"]["en"][0]["cps"] == {"en": 6/1.6}
    assert snapshot(w) == before


@pytest.mark.parametrize("ms,fast", [(1001, []), (1000, []), (999, ["vi", "en"])])
def test_subtitle_speed_strict_cutoff_and_wrapped_languages(tmp_path, ms, fast):
    rows = [{"id": 71, "start": 0., "end": ms/1000, "en": "one two three four x", "vi": "một hai ba bốn năm a"}]
    write_json(tmp_path / "translated.json", rows)
    cfg = {"mix": {"subtitle_max_chars": 8, "subtitle_wrap_bilingual_overflow": True}}
    data = preview.subtitles(tmp_path, cfg, {"revision": sync.digest(rows)})
    frame, = data["tracks"]["song_ngu"]
    assert len(frame["text"].splitlines()) > 2
    assert frame["cps"] == {"vi": 20000/ms, "en": 20000/ms}
    assert frame["fast_languages"] == fast


@pytest.mark.parametrize("duration_ms,fast", [(3250, False), (3249, True)])
def test_bilingual_preview_and_all_three_srt_share_exact_layout(tmp_path, duration_ms, fast):
    rows = [{"id": 9, "start": 0., "end": duration_ms/1000,
             "vi": "a"*8 + " " + "b"*32, "en": "x"*33 + " " + "y"*8},
            {"id": 17, "start": 4., "end": 7.6, "vi": "Mình sẽ nhờ nhóm chạy hill climbing để tìm kết quả mới.",
             "en": "We will ask the team to run hill climbing to get a new result."}]
    write_json(tmp_path / "translated.json", rows)
    cfg = {"mix": {"subtitle_max_chars": 35}}
    before = snapshot(tmp_path)
    result = preview.subtitles(tmp_path, cfg, {"revision": sync.digest(rows)})
    assert snapshot(tmp_path) == before
    frames = [f for f in result["tracks"]["song_ngu"] if f["id"] == 9]
    assert len(frames) == 2
    assert any(f["fast_languages"] for f in frames) == fast
    assert not any(f["issues"] for f in frames)
    if not fast:
        assert frames[0]["end"] == frames[1]["start"] == "00:00:01,650"
    subs = [(r["start"], r["end"], r["vi"], r["en"], r["end"]) for r in rows]
    mix.write_subtitle_files(tmp_path / "out", subs, {r["id"]: r for r in rows}, cfg["mix"])
    for track in ("vi", "song_ngu", "en"):
        expected = "\n".join(f"{i}\n{f['start']} --> {f['end']}\n{f['text']}\n"
                             for i, f in enumerate(result["tracks"][track], 1))
        assert (tmp_path / "out" / f"{track}.srt").read_text(encoding="utf8") == expected


def test_subtitle_preview_and_writer_keep_one_millisecond_frames_separate(tmp_path):
    rows = [{"id": 1, "start": .0005, "end": .0045, "vi": "a b c d", "en": "x y z w"}]
    write_json(tmp_path / "translated.json", rows)
    layout = {"subtitle_max_chars": 1, "subtitle_max_lines": 1, "subtitle_min_duration": 0}
    result = preview.subtitles(tmp_path, {"mix": layout}, {"revision": sync.digest(rows)})
    mix.write_subtitle_files(tmp_path, [(.0005, .0045, "a b c d", "x y z w", .0045)], {1: rows[0]}, layout)
    for track, frames in result["tracks"].items():
        assert len(frames) == 4
        srt = (tmp_path / f"{track}.srt").read_text(encoding="utf8")
        for i, f in enumerate(frames):
            timing = f"00:00:00,00{i} --> 00:00:00,00{i+1}"
            assert f"{f['start']} --> {f['end']}" == timing
            assert timing in srt and not f["issues"]


def test_fast_english_only_is_independent_of_layout_warnings(tmp_path):
    rows = [{"id": 3, "start": 1., "end": 2.5, "en": "The trip will take thirty minutes.", "vi": "Mất 30 phút."}]
    write_json(tmp_path / "translated.json", rows)
    tracks = preview.subtitles(tmp_path, {"mix": {}}, {"revision": sync.digest(rows)})["tracks"]
    assert tracks["vi"][0]["fast_languages"] == []
    for name in ("en", "song_ngu"):
        assert tracks[name][0]["fast_languages"] == ["en"]
        assert tracks[name][0]["issues"] == []


def test_repeated_id_uses_each_cues_own_text_and_milliseconds(tmp_path):
    rows = [{"id": 92, "start": 1.0004, "end": 5.2006, "en": "First part, next part, last part.",
             "vi": "Mở đầu, giải thích thật kỹ nội dung rồi kết thúc."}]
    write_json(tmp_path / "translated.json", rows)
    cfg = {"mix": {"subtitle_max_chars": 15, "subtitle_min_duration": 1.2}}
    result = preview.subtitles(tmp_path, cfg, {"revision": sync.digest(rows)})
    cues = result["tracks"]["song_ngu"]
    assert len(cues) == 3 and all(f["id"] == 92 for f in cues)
    assert cues[0]["start"] == "00:00:01,000" and cues[-1]["end"] == "00:00:05,201"
    for frame in cues:
        vi, en = frame["text"].splitlines()
        a, b = (int(frame[k][-6:].replace(",", "")) for k in ("start", "end"))
        assert frame["cps"] == {"vi": len(vi)*1000/(b-a), "en": len(en)*1000/(b-a)}


@pytest.mark.parametrize("end", [1., .5, float("nan"), float("inf")])
def test_invalid_generated_cue_rejected_before_division(studio, monkeypatch, end):
    w, c, rows = studio
    before = snapshot(w)
    monkeypatch.setattr(mix, "subtitle_parts", lambda *args: {"vi": [(9, 1., end, {"vi": "Chào."})]})
    res = c.post(URL + "preview-subtitles", json={"revision": sync.digest(rows)})
    assert res.status_code == 400 and "câu 9" in res.json()["detail"]
    assert snapshot(w) == before


@pytest.mark.parametrize("bad", [0., -1., float("nan"), float("inf")])
def test_subtitle_invalid_time_does_not_produce_a_rate(tmp_path, bad):
    rows = [{"id": 8, "start": 0., "end": bad, "en": "Test.", "vi": "Thử."}]
    write_json(tmp_path / "translated.json", rows)
    with pytest.raises(ValueError, match="Mốc thời gian"):
        preview.subtitles(tmp_path, {"mix": {}}, {"revision": sync.digest(rows)})


def test_history_undo_and_redo_restores_spoken_text_and_ipa(studio):
    w, c, _rows = studio
    url = URL + "edit-history"
    before = edit_history.current(w)
    c.post(URL + "sentences", json={"updates": {"9": "Mở đầu mới."}, "deliveries": {"9": "calm"}}).raise_for_status()
    c.post(URL + "phonemes", json={"phonemes": {"Carbon": "kˈɪbən"}}).raise_for_status()
    edited = edit_history.current(w)
    assert not edited["short"]
    versions = c.get(url).json()
    assert len(versions["keys"]) == 2 and len(versions["ipa"]) == 1
    previous = c.get(url, params={"key": versions["keys"][1]}).json()
    assert previous["changes"][0]["old_spoken"] == "Mở bài."
    assert c.post(url, json=previous).is_success
    assert edit_history.current(w) == before
    assert c.get(URL.rstrip("/")).json()["flags"]["stale"]
    assert c.post(url, json=previous).status_code == 400
    assert c.post(url, json=c.get(url).json()).is_success
    assert edit_history.current(w) == edited
    assert read_json(w / "manual/qc_request.json")["request_id"] == "pending"


def test_history_rejects_source_mismatch_conflicts_and_foreign_paths(studio):
    w, c, _rows = studio
    url = URL + "edit-history"
    c.post(URL + "sentences", json={"updates": {"20": "Câu khác."}}).raise_for_status()
    old = c.get(url).json()
    assert c.get(url, params={"key": "../project"}).status_code == 400
    with work_lock(w):
        assert c.post(url, json=old).status_code == 409
    c.post(URL + "sentences", json={"updates": {"20": "Một câu nữa."}}).raise_for_status()
    assert c.post(url, json=old).status_code == 400
    source = read_json(w / "sentences.json")
    source[0]["text"] = "Changed."
    write_json(w / "sentences.json", source)
    before = snapshot(w)
    assert c.post(url, json=old).status_code == 400
    assert snapshot(w) == before


def test_backup_failure_prevents_edit(studio, monkeypatch):
    w, c, _ = studio
    before = snapshot(w)

    def fail(*args):
        raise OSError("Hết chỗ lưu.")

    monkeypatch.setattr(edit_history, "write_json", fail)
    assert c.post(URL + "sentences", json={"updates": {"9": "Câu khác."}}).status_code == 400
    assert snapshot(w) == before


@pytest.mark.parametrize("failure", ["translated", "srt", "audit"])
def test_failed_edit_restores_entire_project_and_allows_retry(studio, monkeypatch, failure):
    w, c, rows = studio
    translate.write_srt_preview(w, rows)
    write_json(w / "translated.prev.json", [dict(rows[0], vi="Bản cũ.")])
    write_json(w / "pending_render.json", {"ids": [2]})
    write_json(w / "terms_audit.json", {"items": []})
    write_json(w / "tts/index.json", {"9": {"key": "old"}})
    edit_history.checkpoint(w, "Bản đã lưu")
    before = snapshot(w)
    old_ipa = read_json(w / "phonemes.json")
    endpoint = "phonemes" if failure == "audit" else "sentences"
    body = ({"phonemes": {"Carbon": "kˈɪbən"}, "revision": sync.digest(old_ipa)} if failure == "audit"
            else {"updates": {"9": "Lời mới."}, "revision": sync.digest(rows)})

    def fail_write(path, data):
        if path.name == "translated.json":
            assert read_json(w / "shortened.json") == {}
            raise OSError("Lỗi thử ghi bản dịch")
        write_json(path, data)

    def fail_srt(work, updated):
        assert read_json(work / "translated.json")[0]["vi"] == "Lời mới."
        (work / "out/vi_nhap.srt").write_text("Dở dang", encoding="utf8")
        raise OSError("Lỗi thử ghi SRT")

    def fail_audit(work, *args, **kwargs):
        assert read_json(work / "phonemes.json") != old_ipa
        assert (work / "tts/legacy_ipa.json").is_file()
        write_json(work / "terms_audit.json", {"items": ["Dở dang"]})
        raise OSError("Lỗi thử rà thuật ngữ")

    with monkeypatch.context() as m:
        if failure == "audit":
            m.setattr(tts, "audit_terms", fail_audit)
            # create_app lấy hàm rà thuật ngữ khi tạo ứng dụng.
            with TestClient(web.create_app(w.parent.parent / "config.yaml")) as client:
                response = client.post(URL + endpoint, json=body)
        else:
            m.setattr(translate, "write_json" if failure == "translated" else "write_srt_preview",
                      fail_write if failure == "translated" else fail_srt)
            response = c.post(URL + endpoint, json=body)
    assert response.status_code == 400 and "Lỗi thử" in response.json()["detail"]
    assert snapshot(w) == before
    assert not list(w.glob(".translation-*"))
    c.post(URL + endpoint, json=body).raise_for_status()
    assert len(edit_history.versions(w)) == 2
    if failure == "audit":
        assert read_json(w / "phonemes.json") != old_ipa
    else:
        assert "Lời mới." in (w / "out/vi_nhap.srt").read_text(encoding="utf8")
        assert read_json(w / "shortened.json") == {}


def test_interrupted_direct_edit_recovers_before_revision_check(studio, monkeypatch):
    w, c, rows = studio
    before = snapshot(w)
    updated = [dict(rows[0], vi="Chưa lưu xong."), *rows[1:]]

    def interrupt(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as m, work_lock(w):
        # Dừng sau khi thay lời, trước khi ghi SRT và trước khi kịp phục hồi.
        m.setattr(translate, "write_srt_preview", interrupt)
        m.setattr(translation_transaction, "recover", lambda work: None)
        with pytest.raises(KeyboardInterrupt):
            translate.save_rows(w, updated)
    assert read_json(w / "translated.json") == updated
    assert c.get(URL.rstrip("/")).status_code == 400
    # Người dùng có thể dán phản hồi vào tệp khi Studio đang đóng.
    reply = w / "manual/reply.txt"
    reply.write_text("Phản hồi mới", encoding="utf8")
    before[reply.relative_to(w)] = (reply.stat().st_mtime_ns, reply.read_bytes())
    body = {"updates": {"9": "Không ghi đè."}, "revision": sync.digest(updated)}
    assert c.post(URL + "sentences", json=body).status_code == 409
    assert snapshot(w) == before
    assert not list(w.glob(".translation-*"))


def test_background_measurement_reused_until_audio_changes(tmp_path, monkeypatch):
    path = tmp_path / "ambience.wav"
    calls = []
    real = mix.read_wav
    monkeypatch.setattr(mix, "read_wav", lambda p: (calls.append(p), real(p))[1])
    write_wav(path, np.zeros(48000), 48000)
    mix.background_level(path, {})
    mix.background_level(path, {"background_volume": .3})
    assert len(calls) == 1
    write_wav(path, np.zeros(96000), 48000)
    mix.background_level(path, {})
    assert len(calls) == 2


def test_failed_restore_rolls_back_rows_ipa_and_render_state(studio, monkeypatch):
    w, c, _ = studio
    c.post(URL + "sentences", json={"updates": {"9": "Lời mới."}}).raise_for_status()
    c.post(URL + "phonemes", json={"phonemes": {}}).raise_for_status()
    url = URL + "edit-history"
    key = c.get(url).json()["keys"][-1]
    old = c.get(url, params={"key": key}).json()
    before = snapshot(w)

    def fail(*args, **kwargs):
        raise OSError("Không lưu được IPA.")

    monkeypatch.setattr(translate, "save_phonemes", fail)
    assert c.post(url, json=old).status_code == 400
    assert snapshot(w) == before


def test_changed_voice_during_comparison_rejects_previous_text(studio):
    _, c, rows = studio
    body = {"id": 9, "kind": "text", "revision": sync.digest(rows)}
    url = URL + "preview-line"
    rev = c.post(url, json=body).json()["voice_revision"]
    c.post(URL + "config", json={"voice": "Trúc Ly"}).raise_for_status()
    res = c.post(url, json={**body, "voice_revision": rev, "kind": "draft", "token": "test"})
    assert res.status_code == 400 and "thay đổi" in res.json()["detail"]


def test_voice_review_does_not_change_qc_or_pending_request(studio):
    w, c, rows = studio
    before = snapshot(w)
    revision = translate._qc_revision(w)
    endpoint = URL + "voice-review"
    assert c.post(endpoint, json={"revision": "old"}).status_code == 400
    assert before == snapshot(w)
    assert c.post(endpoint, json={"revision": sync.digest(rows)}).json()["count"] == 3
    assert translate._qc_revision(w) == revision
    assert [p.as_posix() for p, v in snapshot(w).items() if before.get(p) != v] == ["qc_report.json"]
    data = c.get(URL.rstrip("/")).json()
    assert data["voice_reviewed"] and data["qc"]["failed"] == 0
    assert all(r["voice_review"]["issues"] and not r["manual_review"] for r in data["rows"])
    sync.mark_edited(w, [20])
    assert c.post(endpoint, json={"revision": sync.digest(rows)}).status_code == 400
    assert not c.get(URL.rstrip("/")).json()["voice_reviewed"]


def test_natural_preview_uses_same_job_as_render_without_saving(studio, monkeypatch):
    w, c, rows = studio
    rows[1].update(vi="Nếu máy bạn đã cài Docker phiên bản mới thì chỉ cần chạy lệnh này để thử.", end=7)
    write_json(w / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]} for r in rows])
    write_json(w / "translated.json", rows)
    before = snapshot(w)
    sent = []

    def generate(self, cfg, dictionary, jobs):
        sent.extend(jobs)
        return {j["id"]: np.ones(48000) * .1 for j in jobs}

    monkeypatch.setattr(preview.VoicePreview, "_generate", generate)
    req = {"kind": "text", "id": 20, "revision": sync.digest(rows)}
    first = c.post(URL + "preview-line", json=req).json()
    req["natural_reading"] = True
    second = c.post(URL + "preview-line", json=req).json()
    assert not first["lines"][0]["pauses"] and second["lines"][0]["pauses"]
    assert first["lines"][0]["vi"] == second["lines"][0]["vi"] == rows[1]["vi"]
    req.update(kind="draft", token="trial", voice_revision=second["voice_revision"])
    c.post(URL + "preview-line", json=req).raise_for_status()
    assert sent[0]["text"] == second["lines"][0]["tts"]
    assert snapshot(w) == before
    c.post(URL + "config", json={"natural_reading": True}).raise_for_status()
    assert c.get(URL.rstrip("/")).json()["project_config"]["natural_reading"]
    assert not c.get("/api/bootstrap").json()["config"]["natural_reading"]


def test_vad_budget_matches_preview_cache_and_render(studio, monkeypatch):
    w, c, rows = studio
    rows[0].update(end=3.5, vi="Nếu bạn đang làm việc trên máy thì hãy lưu lại tất cả thay đổi.")
    rows[1].update(start=3.6, end=3.9)
    write_json(w / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]} for r in rows])
    write_json(w / "translated.json", rows)
    req = {"kind": "text", "id": 9, "revision": sync.digest(rows), "natural_reading": True}
    url = URL + "preview-line"
    initial = c.post(url, json=req).json()
    assert initial["lines"][0]["pauses"]
    write_json(w / "vad.json", {"speech_segments": [{"start": 0, "end": 1}, {"start": 2, "end": 3.5}]})
    res = c.post(url, json={**req, "voice_revision": initial["voice_revision"]})
    assert res.status_code == 400
    data = c.post(url, json=req).json()
    assert not data["lines"][0]["pauses"]
    assert data["lines"][0]["tts"] == rows[0]["vi"]
    jobs = []

    def collect(self, todo):
        jobs.extend(todo)
        return read_json(w/"tts/index.json")

    monkeypatch.setattr(tts.Synth, "ensure", collect)
    cfg = {"natural_reading": True}
    tts.run(w, cfg, cli.ROOT)
    assert jobs[0]["text"] == data["lines"][0]["tts"]
    monkeypatch.setattr(tts.Synth, "_key", lambda self, text, *args: "saved" if text == rows[0]["vi"] else "other")
    idx = read_json(w / "tts/index.json")
    key = tts.Synth(cfg, cli.ROOT, w).qc_key
    for entry in idx.values():
        entry["qc_key"] = key
    write_json(w / "tts/index.json", idx)
    assert 9 not in cli.tts_changes(w, {"tts": cfg}, rows, check_keys=True)


def test_focus_revision_history_and_reimport(studio):
    w, c, rows = studio
    req = {"revision": sync.digest(rows), "focuses": {"20": "1,234 giây"}}
    for invalid in ["giâ", "không trùng", "Chỉ 1,234 giây", 2]:
        assert c.post(URL + "sentences", json={"focuses": {"20":invalid}}).status_code == 400
    c.post(URL + "sentences", json=req).raise_for_status()
    assert c.post(URL + "sentences", json=req).status_code == 409
    diff = c.get(URL + "edit-history").json()
    assert diff["changes"][0]["focus"] == "1,234 giây"
    assert diff["changes"][0]["old_focus"] == ""
    raw = {"source_id": sync.digest(read_json(w / "sentences.json")),
           "sentences": [{"id": r["id"],"vi": r["vi"]} for r in rows]}
    translate.import_manual_reply(w,cli.ROOT,raw_text=json.dumps(raw))
    row = read_json(w / "translated.json")[1]
    assert row["emphasis"] == "1,234 giây" and row["vi"] == rows[1]["vi"]
    c.post(URL + "sentences", json={"updates":{"20":"Bản khác."}}).raise_for_status()
    assert "emphasis" not in read_json(w / "translated.json")[1]
    history = c.get(URL + "edit-history").json()
    c.post(URL + "edit-history", json=history).raise_for_status()
    assert read_json(w / "translated.json")[1]["emphasis"] == "1,234 giây"


def test_draft_toggle_focus_applies_to_only_selected_audio(studio, monkeypatch):
    w, c, rows = studio
    before = snapshot(w)
    calls = []
    def generate(self, cfg, dictionary, jobs):
        calls.append(1)
        jobs[0]["words"] = [["Câu",.1,.3,.95],["cuối",.3,.6,.95]]
        return {j["id"]:np.sin(np.arange(48000)*.1).astype("float32")*.15 for j in jobs}
    monkeypatch.setattr(preview.VoicePreview, "_generate", generate)
    body = {"id": 2, "kind": "draft", "revision": sync.digest(rows), "token": "cache","focuses": {"2":"cuối"}}
    url = URL + "preview-line"
    focused = c.post(url,json=body)
    assert json.loads(focused.headers["X-VietDub-Focus"]) == {"2":True}
    plain = c.post(url,json={**body,"focuses":{"2":"-"}})
    assert plain.content != focused.content and len(plain.content)==len(focused.content)
    assert c.post(url,json=body).content == focused.content
    assert calls == [1] and snapshot(w) == before


def test_legacy_review_does_not_display_unverified_links_or_old_diagnostics(studio):
    w, c, _ = studio
    tl = read_json(w/"timeline.json")
    tl[0]["flow_next"] = 20
    write_json(w/"timeline.json", tl)
    q = read_json(w/"qc_report.json")
    q["voice_review"] = {"by_id":{"9":{"issues":["Cũ"]}}, "ids":[9], "skipped":[]}
    write_json(w/"qc_report.json",q)
    before = snapshot(w)
    project = c.get(URL.rstrip("/")).json()
    assert not project["voice_reviewed"] and project["qc"]["failed"] == 0
    assert not project["rows"][0]["flow_next"] and not project["rows"][0]["voice_review"]
    assert snapshot(w) == before


def test_subtitle_review_identifies_short_overlapping_and_overrun(studio):
    w, c, rows = studio
    rows[0]["end"] = 2.2
    rows[1]["end"] = 2.5
    rows[2]["end"] = 6.7
    write_json(w / "translated.json", rows)
    write_json(w / "sentences.json", [{"id": r["id"], "start": r["start"], "end": r["end"], "text": r["en"]} for r in rows])
    out = c.post(URL + "preview-subtitles", json={"revision": sync.digest(rows)}).json()
    assert not out["aligned"]
    frames = out["tracks"]["en"]
    assert frames[1]["issues"] == ["Câu gốc ngắn 0.5 giây", "Chồng 200 ms"]
    assert "Vượt cuối video" in frames[-1]["issues"]


def test_translation_import_and_ipa_are_one_undo_step(studio):
    w, c, rows = studio
    before = edit_history.current(w)
    raw = {"source_id": sync.digest(read_json(w / "sentences.json")),
           "sentences": [{"id": r["id"], "vi": "Câu thay thế."} for r in rows], "phonemes": {"Demo": "dˈɛmoʊ"}}
    translate.import_manual_reply(w, cli.ROOT, raw_text=json.dumps(raw))
    assert len(edit_history.versions(w)) == 1
    url = URL + "edit-history"
    result = c.get(url).json()
    assert len(result["changes"]) == 3 and result["ipa"][0]["term"] == "Demo"
    c.post(url, json=result).raise_for_status()
    assert edit_history.current(w) == before


def test_legacy_previous_file_can_restore_without_replacing_ipa(studio):
    w, c, rows = studio
    rows[1]["vi"] = "Lời cũ."
    write_json(w / "translated.prev.json", rows)
    url = URL + "edit-history"
    previous = c.get(url).json()
    assert previous["key"] == "previous"
    c.post(url, json=previous).raise_for_status()
    assert read_json(w / "translated.json") == rows
    assert read_json(w / "phonemes.json") == {"Carbon": "kˈɑːbən"}
