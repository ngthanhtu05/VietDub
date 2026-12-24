"""Ba lượt thủ công từ duyệt nguồn tới đo lại WAV."""
import json

import pytest
from fastapi.testclient import TestClient

from dub import cli, qc, source_review, sync, timeline, translate, vad, web
from dub.utils import read_json, write_json


@pytest.fixture
def project(tmp_path):
    work = tmp_path / "work" / "clip"
    rows = [{"id": 1, "start": 0, "end": 2, "text": "Open Cloud MD."},
            {"id": 2, "start": 2, "end": 6, "text": "Save it. Then exit."},
            {"id": 3, "start": 6, "end": 8, "text": "Try DropBot."}]
    write_json(work / "sentences.json", rows)
    write_json(work / "meta.json", {"title": "Using CLAUDE.md", "duration": 8})
    words = [{"word": " " + word, "start": start, "end": end} for word, start, end in
             [("Save", 2, 2.6), ("it.", 2.6, 3.4), ("Then", 4.1, 5), ("exit.", 5, 6)]]
    write_json(work / "asr.json", {"segments": [{"words": words}]})
    write_json(work / "vad.json", {"speech_segments": [{"start": 0, "end": 3.4}, {"start": 4.1, "end": 8}]})
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {work.parent.as_posix()}\nalign:\n  dynamic_timeline: true\n", encoding="utf8")
    return work, cfg


def source_reply(code):
    return json.dumps({"request_id": code, "context": {"topic": "Agent CLI", "audience": "người học"},
                       "edits": [
                           {"id": 1, "action": "replace", "text": "Open CLAUDE.md.", "confidence": "high",
                            "reason": "Tiêu đề", "start": 999, "end": 1000},
                           {"id": 2, "action": "split", "after": 2, "reason": "Hai mệnh đề"},
                           {"id": 3, "action": "replace", "text": "Try GrokBot.", "confidence": "low"}]})


@pytest.mark.parametrize("name", ["sentences.prev.json", "source_edit.json", "sentences.json", "source_review.json", "prompt"])
def test_source_failure_keeps_previous_edit_protected(project, monkeypatch, name):
    w, cfg = project
    url = "/api/project/clip"
    with TestClient(web.create_app(cfg)) as client:
        client.post(url + "/source", json={"updates": {"1": "First edit."}}).raise_for_status()
        old = read_json(w / "sentences.json")
        code = client.post(url + "/review-source", json={"action": "export"}).json()["request_id"]
        body = {"action": "apply", "reply_text": source_reply(code), "ids": [1]}

        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in w.rglob("*") if p.is_file() and p.name != ".lock"}

        before = snapshot()

        def fail(path, value):
            if path.name == name:
                raise PermissionError("Tệp đang bị khóa")
            write_json(path, value)

        with monkeypatch.context() as m:
            m.setattr(source_review, "write_json", fail)
            if name == "prompt":
                def stop(*args, **kwargs):
                    raise OSError("Tệp đang bị khóa")
                m.setattr(translate, "build_manual_prompt", stop)
            res = client.post(url + "/review-source", json=body)
            assert res.status_code == 400 and "đang bị khóa" in res.text
        assert snapshot() == before
        assert source_review.protected_source(w, old)
        client.post(url + "/review-source", json=body).raise_for_status()


def test_source_interrupted_while_syncing_translation(project, monkeypatch):
    from dub import translation_transaction
    from dub.utils import work_lock

    w, _ = project
    rows = read_json(w / "sentences.json")
    with work_lock(w):
        source_review.save_source(w, rows, structural=False)
        write_json(w / "translated.json", translate._translated_rows(rows, {}, {1: "Một.", 2: "Hai.", 3: "Ba."}))
        before = read_json(w / "translated.json")
        with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
            m.setattr(translation_transaction, "recover", lambda work: None)
            with translation_transaction.writing(w, group="source"):
                source_review.save_source(w, rows[:2], structural=True)
                translate.export_manual_prompt(w, cli.ROOT)
                assert len(read_json(w / "translated.json")) == 2
                raise KeyboardInterrupt
        replies = [w / "manual" / name for name in ("reply.txt", "source_reply.txt", "qc_fix_reply.txt")]
        for path in replies:
            path.write_text("Phản hồi mới", encoding="utf8")
        translation_transaction.recover(w)
        assert all(path.read_text(encoding="utf8") == "Phản hồi mới" for path in replies)
        assert read_json(w / "translated.json") == before
        assert read_json(w / "sentences.json") == rows and source_review.protected_source(w, rows)
        assert not list((w / "backups/edits").glob("*.json"))


def test_review_preview_and_split_are_bound_to_whisper_words(project):
    w, _ = project
    before = read_json(w / "sentences.json")
    prompt = source_review.export_prompt(w, {})
    raw = source_reply(prompt["request_id"])
    result = source_review.review(w, raw)
    assert [e["listen"] for e in result["edits"]] == [False, True, True]
    assert read_json(w / "sentences.json") == before
    source_review.review(w, raw, apply=True, selected=[1, 2])
    assert read_json(w / "sentences.prev.json") == before
    updated = read_json(w / "sentences.json")
    assert [(s["id"], s["start"], s["end"]) for s in updated] == [(1, 0, 2), (2, 2, 3.4), (4, 4.1, 6), (3, 6, 8)]
    assert updated[0]["text"] == "Open CLAUDE.md." and updated[-1]["text"] == "Try DropBot."
    with pytest.raises(ValueError, match="mã yêu cầu"):
        source_review.review(w, raw, apply=True)


def test_source_prompt_maps_warnings_to_overlapping_sentences(project):
    work, _ = project
    original = read_json(work / "sentences.json")
    write_json(work / "asr_review.json", {
        "warnings": [
            {"start": 2, "end": 2.4, "reasons": ["dày từ"]},
            {"start": 5.9, "end": 6.1, "reasons": ["dày từ", "ngoài vùng thoại"]},
        ],
        "uncertain_terms": [{"start": 6, "term": "DropBot"}],
    })
    request = source_review.export_prompt(work, {})
    rows = [json.loads(line) for line in request["prompt_text"].split("Lời gốc theo thứ tự video\n")[1].splitlines()]
    assert "asr_warnings" not in rows[0] and "duration_ms" not in rows[0]
    assert rows[1]["asr_warnings"] == rows[2]["asr_warnings"] == ["dày từ", "ngoài vùng thoại"]
    assert rows[1]["duration_ms"] == 4000 and rows[2]["duration_ms"] == 2000
    assert "uncertain" not in rows[1] and rows[2]["uncertain"] == ["DropBot"]
    assert rows[1]["split_after"] == [1, 2, 3]

    raw = json.dumps({"request_id": request["request_id"], "edits": [
        {"id": 3, "action": "flag", "confidence": "low", "reason": "Nghe lại đoạn cuối."}]})
    result = source_review.review(work, raw, apply=True)
    assert result["edits"][0]["listen"] and not result["selected"]
    assert read_json(work / "sentences.json") == original


def test_review_rejects_unknown_and_untrusted_splits(project):
    w, _ = project
    write_json(w / "asr.json", {"model": "human_subtitles", "segments": []})
    raw = source_reply(source_review.export_prompt(w, {})["request_id"])
    result = source_review.review(w, raw)
    assert result["edits"][1]["action"] == "flag"
    for ids in ([2], [99]):
        with pytest.raises(ValueError):
            source_review.review(w, raw, apply=True, selected=ids)
    assert source_review.review(w, raw, apply=True)["selected"] == [1]


def test_merge_and_drop_need_explicit_selection(project):
    w, _ = project
    code = source_review.export_prompt(w, {})["request_id"]
    raw = json.dumps({"request_id": code, "edits": [
        {"id": 2, "action": "merge", "confidence": "high", "reason": "Cùng ý"},
        {"id": 3, "action": "drop", "confidence": "high", "reason": "Lặp"}]})
    assert source_review.review(w, raw, apply=True)["selected"] == []
    assert len(read_json(w / "sentences.json")) == 3
    source_review.review(w, raw, apply=True, selected=[2, 3])
    row, = read_json(w / "sentences.json")
    assert (row["id"], row["start"], row["end"]) == (1, 0, 6)
    assert row["text"] == "Open Cloud MD. Save it. Then exit."


def test_cli_review_then_translation_plan(project, monkeypatch):
    w, cfg = project
    calls = []
    monkeypatch.setattr(timeline, "detect_scene_changes", lambda *args: calls.append(1) or [2.0])
    cmd = ["review-source", w.name, "--config", str(cfg)]
    assert cli.main(cmd) == 0
    request = source_review.export_prompt(w, {})["request_id"]
    (w / "manual/source_reply.txt").write_text(source_reply(request), encoding="utf8")
    assert cli.main(cmd + ["--preview"]) == 0
    assert not (w / "manual/prompt.txt").exists()
    assert cli.main(cmd + ["--apply"]) == 0
    prompt = (w / "manual/prompt.txt").read_text(encoding="utf8")
    assert "Agent CLI" in prompt and "Open CLAUDE.md." in prompt and "GrokBot" not in prompt
    plan = read_json(w / "timing_plan.json")
    assert calls == [1] and plan["scene_times"] == [2.0]
    row = plan["sentences"][1]
    assert row["anchor"] and row["block"] == 2
    assert row["breaks"] == [[1.4, 2.1]] and row["sec"] == 3.3
    assert '"sec": 3.3' in prompt and '"frame_sec": 4' in prompt


def test_disabled_vad_never_reuses_evidence(project):
    w, _ = project
    vad.run_vad(w, {"enabled": False})
    translate.export_manual_prompt(w, cli.ROOT)
    assert read_json(w / "timing_plan.json")["sentences"][1]["sec"] == 4


def test_web_preview_import_and_reject_wrong_turn(project):
    w, cfg = project
    client = TestClient(web.create_app(cfg, cli.ROOT))
    url = "/api/project/" + w.name
    code = client.post(url + "/review-source", json={"action": "export"}).json()["request_id"]
    assert client.get(url).json()["waiting_source"]
    raw = source_reply(code)
    payload = {"action": "preview", "reply_text": raw}
    assert client.post(url + "/review-source", json=payload).json()["edits"][0]["id"] == 1
    assert client.post(url + "/review-source", json={**payload, "action": "apply", "ids": [1]}).is_success
    project = client.get(url).json()
    assert not project["waiting_source"] and "Agent CLI" in project["prompt_text"]
    assert client.post(url + "/import-reply", json={"reply_text": raw}).status_code == 400
    assert not (w / "manual/reply.txt").read_text(encoding="utf8")
    reply = {"source_id": project["source_revision"], "sentences": [
        {"id": 1, "vi": "Mở CLAUDE.md."}, {"id": 2, "vi": "Lưu rồi thoát."}, {"id": 3, "vi": "Thử DropBot."}]}
    bad = {**reply, "phonemes": {"DropBot": ["IPA"]}}
    assert client.post(url + "/import-reply", json={"reply_text": json.dumps(bad)}).status_code == 400
    assert not (w / "translated.json").exists()
    assert client.post(url + "/import-reply", json={"reply_text": json.dumps(reply)}).json()["ok"]
    reply["source_id"] = "stale"
    assert client.post(url + "/import-reply", json={"reply_text": json.dumps(reply)}).status_code == 400
    assert "stale" not in (w / "manual/reply.txt").read_text(encoding="utf8")


def test_append_keeps_local_dialogue_delivery_and_ipa(project):
    w, _ = project
    def import_legacy(text):
        return translate.import_manual_reply(w, cli.ROOT, raw_text=text, confirm_legacy=lambda *_: True)

    raw = json.dumps({"sentences": [{"id": 1, "vi": "Mở.", "delivery": "calm"},
                                   {"id": 2, "vi": "Lưu."}, {"id": 3, "vi": "Thử."}],
                      "phonemes": {"Vite": "vit"}})
    import_legacy(raw)
    rows = read_json(w / "translated.json")
    rows[0].update(vi="Mở nhé!", delivery="excited")
    translate.save_rows(w, rows)
    write_json(w / "phonemes.json", {"Vite": "vˈiːt"})
    import_legacy(raw + '\n[{"id":2,"vi":"Lưu lại."}]')
    saved = read_json(w / "translated.json")
    assert saved[0]["vi"] == "Mở nhé!" and saved[0]["delivery"] == "excited"
    assert saved[1]["vi"] == "Lưu lại."
    assert read_json(w / "phonemes.json") == {"Vite": "vˈiːt"}
    with pytest.raises(ValueError, match="Xung đột"):
        import_legacy(raw + '\n[{"id":1,"vi":"Mở ngay."}]')
    assert read_json(w / "translated.json") == saved


def real_report(w):
    rows = [{**s, "en": s["text"], "vi": "Câu số " + str(s["id"])} for s in read_json(w / "sentences.json")]
    write_json(w / "translated.json", rows)
    idx = {str(i): {"duration": d, "syllables": int(5*d)} for i, d in enumerate([2.8, 4.1, 2], 1)}
    idx["1"].update(cer=.6, heard="Câu gì")
    write_json(w / "tts/index.json", idx)
    tl = [{"id": i, "start": s, "duration": d, "speed": v}
          for i, s, d, v in [(1, 0, 2, 1.4), (2, 2, 4, 1), (3, 6, 2, 1)]]
    write_json(w / "timeline.json", tl)
    report = qc.evaluate_timeline(tl, rows, idx)
    write_json(w / "qc_report.json", report)
    return report


def test_no_edit_before_qc_and_combined_actions(project):
    w, _ = project
    real_report(w)
    (w / "qc_report.json").unlink()
    with pytest.raises(ValueError, match="WAV"):
        translate.export_qc_fix_prompt(w, cli.ROOT)
    real_report(w)
    result = translate.export_qc_fix_prompt(w, cli.ROOT, content_ids=[2], natural_ids=[2])
    assert result["flagged_ids"] == [1, 2]
    assert "1 câu có cảnh báo QC và 1 câu do người biên tập chọn thêm" in result["prompt_text"]
    one, two = result["items"]
    assert one["actions"] == ["shorten", "rewrite_pronounce"] and one["tts_heard"] == "Câu gì"
    assert one["actual_sec"] == 2.8 and one["aligned_sec"] == 2 and one["target_sec"] == 2
    assert two["actions"] == ["correct_content", "naturalize"]
    assert two["prev_vi"] == "Câu số 1" and two["next_vi"] == "Câu số 3"
    assert (w / "manual/qc_fix_prompt.txt").read_text(encoding="utf-8") == result["prompt_text"]
    assert not (w / "manual/retranslate_duration.txt").exists()


def test_reject_out_of_scope_or_outdated_qc_before_saving(project):
    w, cfg = project
    real_report(w)
    client = TestClient(web.create_app(cfg, cli.ROOT))
    url = "/api/project/" + w.name
    assert client.post(url + "/qc-fix-prompt", json={"natural": [2]}).json()["flagged_ids"] == [1, 2]
    before = read_json(w / "translated.json")
    code = read_json(w / "manual/qc_request.json")["request_id"]

    def send(request_id, sid):
        raw = json.dumps({"request_id": request_id, "sentences": [{"id": sid, "vi": "Lời mới."}]})
        return client.post(url + "/apply-partial", json={"reply_text": raw})

    assert send(code, 3).status_code == 400
    assert send(code, 1.5).status_code == 400
    assert send(code, True).status_code == 400
    for sid in (True, 1.5, "1"):
        raw = json.dumps({"request_id": code, "items": [{"id": sid, "vi": "Sai cấu trúc."}]})
        assert client.post(url + "/apply-partial", json={"reply_text": raw}).status_code == 400
    assert send("old", 1).status_code == 400
    assert read_json(w / "translated.json") == before
    assert not (w / "manual/qc_fix_reply.txt").read_text(encoding="utf8")
    assert send(code, 2).json()["updated_ids"] == [2]
    assert send(code, 1).status_code == 400
    assert sync.render_state(w)["dirty_ids"] == [2]


def test_qc_ipa_failure_keeps_dialogue_and_current_request(project, monkeypatch):
    w, cfg = project
    real_report(w)
    url = "/api/project/" + w.name
    with TestClient(web.create_app(cfg, cli.ROOT)) as client:
        client.post(url + "/qc-fix-prompt", json={"natural": [2]}).raise_for_status()
        request = read_json(w / "manual/qc_request.json")
        raw = json.dumps({"request_id": request["request_id"], "phonemes": {"Carbon": "kˈɑːbən"},
                          "sentences": [{"id": 2, "vi": "Chào Carbon."}]})
        before = {p: p.read_bytes() for p in w.rglob("*") if p.is_file()}

        def fail(path, data):
            if path.name == "phonemes.json":
                raise OSError("Lỗi ghi IPA")
            write_json(path, data)

        with monkeypatch.context() as m:
            m.setattr(translate, "write_json", fail)
            res = client.post(url + "/apply-partial", json={"reply_text": raw})
            assert res.status_code == 400 and "Lỗi ghi IPA" in res.json()["detail"]
        assert before == {p: p.read_bytes() for p in w.rglob("*") if p.is_file()}
        assert client.post(url + "/apply-partial", json={"reply_text": raw}).json()["updated_ids"] == [2]


def test_silence_due_to_timing_is_not_a_request_for_more_words(project):
    w, _ = project
    report = real_report(w)
    report["segments"][1].update(manual_review=True, issue_codes=["silence"], issues=["Dư lặng"])
    write_json(w / "qc_report.json", report)
    result = translate.export_qc_fix_prompt(w, cli.ROOT)
    assert result["source_review_ids"] == [2] and result["flagged_ids"] == [1]


def test_small_tempo_adjustment_keeps_sql_within_borrow_limit():
    rows = [{"id": 1, "start": 0, "end": 8.4}, {"id": 2, "start": 8.6, "end": 17.1}]
    placed = timeline.dynamic_place(rows, {1: 1.62, 2: 9.88}, 17.1, {"smart_pause": True})
    assert 1 < placed[1]["speed"] <= 1.03
    assert abs(placed[1]["borrowed_sec"]) <= 1.2
    assert placed[1]["end"] <= 17.1


def test_last_line_qc_respects_video_boundary_and_source_tail():
    row = {"id": 1, "start": 1, "end": 5, "source_tail_ms": 800}

    def check(duration):
        tl = [{"id": 1, "start": 1, "duration": duration}]
        return qc.evaluate_timeline(tl, [row], video_duration=5)["segments"][0]

    assert check(3.2)["passed"]
    assert check(2.3)["excess_silence_ms"] == 900
    assert check(2.3)["issue_codes"] == ["silence"]
    assert check(4.12)["issue_codes"] == ["end"]


def test_restored_pause_only_fills_the_missing_part(tmp_path):
    import numpy as np

    from dub.align import extend_internal_pauses
    from dub.utils import write_wav

    sr = 24000
    wav = 0.25 * np.sin(2 * np.pi * 220 * np.arange(4 * sr) / sr)
    wav[sr:int(1.2 * sr)] = 0
    src, dst = tmp_path / "in.wav", tmp_path / "out.wav"
    write_wav(src, wav, sr)
    assert extend_internal_pauses(src, dst, .6, source_breaks=[(1, 1.15)]) == 0
    added = extend_internal_pauses(src, dst, .6, source_breaks=[(1, 1.3)])
    assert .09 <= added <= .13
