"""Kiểm thử từng phần dịch, xung đột và các cảnh báo không thay đổi điều kiện dừng QC."""
import json

import pytest
from fastapi.testclient import TestClient

from dub import cli, fidelity, qc, sync, translate, translation_parts, web
from dub.utils import read_json, write_json


@pytest.fixture
def corpus(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {tmp_path.as_posix()}/work\nmode: thuyet_minh\n"
                   "align: {dynamic_timeline: true, scene_detect: false}\n", encoding="utf8")
    w = tmp_path / "work/book"
    rows = [{"id": i, "start": n*3, "end": n*3+2, "text": f"Line {i}."} for n, i in enumerate([8, 12, 3, 17, 9])]
    write_json(w / "sentences.json", rows)
    write_json(w / "meta.json", {"duration": 15})
    write_json(w / "manual/source_review.json", {"source": sync.digest(rows), "context": {"topic": "Bài học"}})
    translate.export_manual_prompt(w, cli.ROOT)
    return w, cfg, rows


def raw(rows, ids, ipa=None, **fields):
    return json.dumps({"source_id": sync.digest(rows), "phonemes": ipa or {},
                       "sentences": [dict(id=i, vi=f"Câu {i}.", **fields) for i in ids]})


def content(prompt):
    return [json.loads(line) for line in prompt.split("DANH SÁCH CÂU CẦN DỊCH:")[1].strip().splitlines()]


def files(w):
    return {p.relative_to(w): (p.stat().st_mtime_ns, p.read_bytes()) for p in w.rglob("*") if p.is_file()}


URL = "/api/project/book"


@pytest.mark.parametrize("bad_block", [
    {"items": [{"id": 8.9, "vi": "Không phải câu tám."}]},
    {"id": "8", "vi": "Sai định dạng."},
    {"sentences": [{"id": 8, "vi": "Đã thay."}], "ipa": {"Demo": False}},
    {"sentences": [{"id": 8, "vi": "Đã thay."}], "phonemes": {"Demo": "/. /"}},
    {"sentences": [{"id": 8, "vi": "Đã thay."}], "phonemes": {"Demo": "dˈɛmoʊ", "DEMO": "dˈiːmoʊ"}},
])
def test_versioned_reply_cannot_use_unchecked_legacy_fields(corpus, bad_block):
    w, _, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, [12]))
    before = files(w)
    reply = json.dumps({"source_id": sync.digest(rows), **bad_block})
    with pytest.raises(ValueError, match="ID|sentences|phonemes"):
        translate.import_manual_reply(w, cli.ROOT, raw_text=reply, studio=True)
    assert files(w) == before


@pytest.mark.parametrize("field,value", [("id", True), ("start", False), ("end", True), ("vi", ["Chào."])])
def test_row_fields_must_keep_their_json_types(field, value):
    row = {"id": 1, "start": 0, "end": 1, "en": "Hi.", "vi": "Chào."}
    with pytest.raises(ValueError):
        sync.validate_rows([{**row, field: value}])


@pytest.mark.parametrize("renumber,missing", [(False, True), (True, True), (True, False)])
def test_reimport_preserves_manual_edits_after_source_change(corpus, renumber, missing):
    w, cfg, rows = corpus
    if renumber and missing:
        # Nguyên văn lặp ở hai mốc khác nhau. Chỉ mốc mới phân biệt được sau khi đổi ID.
        rows[2]["text"] = rows[0]["text"]
        write_json(w / "sentences.json", rows)
        translate.export_manual_prompt(w, cli.ROOT)
    original = json.loads(raw(rows, [r["id"] for r in rows], delivery="calm"))
    translate.import_manual_reply(w, cli.ROOT, raw_text=json.dumps(original))
    with TestClient(web.create_app(cfg)) as client:
        client.post(URL + "/sentences", json={"updates": {"8": "Lời chỉnh tay."},
                                              "deliveries": {"8": "excited"}}).raise_for_status()
        if renumber:
            rows[0]["id"], rows[2]["id"] = 3, 8
            original["sentences"][0]["id"], original["sentences"][2]["id"] = 3, 8
        if missing:
            rows[1]["text"] = "Changed."
        write_json(w / "sentences.json", rows)
        translate.export_manual_prompt(w, cli.ROOT)
        if missing:
            res = client.post(URL + "/import-reply", json={"reply_text": raw(rows, [12], delivery="calm")})
            assert res.json()["ok"]
            # Tệp tổng hợp cũng chứa bản sửa tay. Nhập lại nó không được đổi mốc đối chiếu.
            assert translate.import_manual_reply(w, cli.ROOT)["ok"]
        original["source_id"] = sync.digest(rows)
        res = client.post(URL + "/import-reply", json={"reply_text": json.dumps(original)})
        assert res.json()["ok"]
        saved = read_json(w / "translated.json")
        assert (saved[0]["vi"], saved[0]["delivery"]) == ("Lời chỉnh tay.", "excited")
        assert saved[2]["vi"] == "Câu 3."
        for change in ({"vi": "Khác hẳn."}, {"delivery": "explain"}):
            other = json.loads(json.dumps(original))
            other["sentences"][0].update(change)
            res = client.post(URL + "/import-reply", json={"reply_text": json.dumps(other)})
            assert res.status_code == 400 and "Xung đột" in res.json()["detail"]
            assert read_json(w / "translated.json") == saved


@pytest.mark.parametrize("failure", ["phonemes.json", "imported.json", "timing_plan.json", "terms_audit.json"])
def test_failed_translation_import_rolls_back_entire_session(corpus, monkeypatch, failure):
    from dub import tts

    w, cfg, rows = corpus
    ids = [r["id"] for r in rows]
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, ids, {"Demo": "dˈɛmoʊ"}))
    write_json(w / "shortened.json", {"8": {"src": tts.text_hash("Câu 8."), "vi": "Tám."}})
    write_json(w / "tts/index.json", {})
    write_json(w / "pending_render.json", {"ids": [9]})
    part = json.loads(raw(rows, [8]))
    part["sentences"][0]["vi"] = "Lời khác."
    translate.import_manual_reply(w, cli.ROOT, raw_text=json.dumps(part))
    final = raw(rows, ids[1:], {"Demo": "dˈiːmoʊ"})
    with TestClient(web.create_app(cfg)) as client:
        before = files(w)

        def fail(path, data):
            if path.name == failure:
                raise OSError("Giả lập lỗi ghi")
            write_json(path, data)

        with monkeypatch.context() as m:
            m.setattr(tts if failure == "terms_audit.json" else translate, "write_json", fail)
            response = client.post(URL + "/import-reply", json={"reply_text": final})
            assert response.status_code == 400 and "Giả lập" in response.json()["detail"]
        assert files(w) == before
        assert client.post(URL + "/import-reply", json={"reply_text": final}).json()["ok"]
        assert read_json(w / "translated.json")[0]["vi"] == "Lời khác."
        assert read_json(w / "phonemes.json") == {"Demo": "dˈiːmoʊ"}


@pytest.mark.parametrize("kind", ["full", "part", "array", "mixed", "foreign"])
def test_prompt_rejects_unbound_or_foreign_reply_before_any_write(corpus, kind):
    w, cfg, rows = corpus
    payload = json.loads(raw(rows, [8] if kind == "part" else [r["id"] for r in rows]))
    payload.pop("source_id")
    if kind == "foreign":
        payload["source_id"] = sync.digest([{**r, "text": "Other video."} for r in rows])
    text = json.dumps(payload["sentences"] if kind == "array" else payload)
    if kind == "mixed":
        text += "\n" + raw(rows, [8])
    before = files(w)
    with TestClient(web.create_app(cfg)) as client:
        resp = client.post(URL + "/import-reply", json={"source_revision": sync.digest(rows), "reply_text": text})
        assert resp.status_code == 400
        assert "source_id" in resp.json()["detail"] or "phiên bản" in resp.json()["detail"]
    with pytest.raises(ValueError):
        translate.import_manual_reply(w, cli.ROOT, raw_text=text)
    assert files(w) == before


def test_legacy_confirmation_is_explicit_and_cannot_override_new_prompt(corpus, monkeypatch, capsys):
    w, cfg, rows = corpus
    data = json.loads(raw(rows, [r["id"] for r in rows]))
    data.pop("source_id")
    write_json(w / "manual/reply.txt", data)
    args = ["import-translate", w.name, "--config", str(cfg)]
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("Không được bỏ qua source_id của prompt mới"))
    assert cli.main([*args, "--legacy"]) == 1
    # Prompt V2 cũ hơn cờ require_source_id vẫn phải được bảo vệ.
    write_json(w / "manual/source.json", {"source": sync.digest(rows)})
    assert cli.main([*args, "--legacy"]) == 1
    (w / "manual/source.json").unlink()
    (w / "manual/prompt.txt").unlink()
    before = files(w)
    assert cli.main(args) == 1
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert cli.main([*args, "--legacy"]) == 1
    preview = capsys.readouterr().out
    assert "Line 8." in preview and "Câu 8." in preview
    assert files(w) == before
    monkeypatch.setattr("builtins.input", lambda _: "NHAP")
    assert cli.main([*args, "--legacy"]) == 0
    assert read_json(w / "translated.json")[0]["vi"] == "Câu 8."


def test_first_import_ipa_failure_removes_new_files(corpus, monkeypatch):
    w, cfg, rows = corpus
    payload = raw(rows, [r["id"] for r in rows], {"Demo": "dˈɛmoʊ"})
    before = files(w)

    def fail(path, data):
        if path.name == "phonemes.json":
            raise OSError("Lỗi ghi IPA")
        write_json(path, data)

    monkeypatch.setattr(translate, "write_json", fail)
    with TestClient(web.create_app(cfg)) as client:
        assert client.post(URL + "/import-reply", json={"reply_text": payload}).status_code == 400
    assert files(w) == before


@pytest.mark.parametrize("reopen", ["web", "cli"])
def test_interrupted_translation_is_recovered_before_next_write(corpus, monkeypatch, reopen):
    from dub import translation_transaction

    w, cfg, _rows = corpus
    before = files(w)
    with monkeypatch.context() as m:
        # Mô phỏng tiến trình dừng trước khi khối xử lý lỗi có thể phục hồi.
        m.setattr(translation_transaction, "recover", lambda work: None)
        with pytest.raises(KeyboardInterrupt), translation_transaction.writing(w):
            write_json(w / "translated.json", [])
            write_json(w / "manual/reply.txt", {"wrong": True})
            (w / "timing_plan.json").unlink()
            raise KeyboardInterrupt
    with TestClient(web.create_app(cfg)) as client:
        assert client.get(URL).status_code == 400
        if reopen == "web":
            resp = client.post(URL + "/import-reply", json={"reply_text": "[]"})
            assert resp.status_code == 400 and "source_id" in resp.json()["detail"]
        else:
            assert cli.main(["import-translate", w.name, "--config", str(cfg)]) == 1
        assert client.get(URL).is_success
    assert before == files(w)


def test_sync_rolls_back_source_when_missing_prompt_fails(corpus, monkeypatch):
    w, _, rows = corpus
    write_json(w / "translated.json", translate._translated_rows(rows, {}, {r["id"]: "Đã dịch." for r in rows}))
    rows[1]["text"] = "Changed."
    write_json(w / "sentences.json", rows)
    before = files(w)

    def fail(*args, **kwargs):
        raise OSError("Lỗi tạo prompt")

    with monkeypatch.context() as patch:
        patch.setattr(translate, "build_manual_prompt", fail)
        with pytest.raises(OSError, match="Lỗi tạo prompt"):
            translate.sync_manual(w, cli.ROOT)
    assert files(w) == before
    with pytest.raises(ValueError, match="missing.txt"):
        translate.sync_manual(w, cli.ROOT)
    assert read_json(w / "manual/source.json")["pending"] == [12]
    assert [r["id"] for r in content((w / "manual/missing.txt").read_text("utf8"))] == [12]


def test_failure_preparing_missing_prompt_keeps_previous_part(corpus, monkeypatch):
    w, _, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, [8]))
    before = files(w)

    def fail(*args, **kwargs):
        raise OSError("Lỗi tạo prompt")

    monkeypatch.setattr(translate, "build_manual_prompt", fail)
    with pytest.raises(OSError, match="Lỗi tạo prompt"):
        translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, [3]))
    assert before == files(w)


def test_prompt_parts_preserve_order_neighbors_and_review_without_writes(corpus):
    w, cfg, rows = corpus
    before = files(w)
    with TestClient(web.create_app(cfg)) as c:
        assert c.get(URL + "/prompt-parts?limit=0").status_code == 400
        parts = c.get(URL + "/prompt-parts?limit=2").json()["parts"]
        assert [i for p in parts for i in p["ids"]] == [8, 12, 3, 17, 9]
        assert all(len(p["ids"]) <= 2 and "Bài học" in p["prompt_text"] and
                   sync.digest(rows) in p["prompt_text"] for p in parts)
        assert content(parts[0]["prompt_text"])[-1]["next_en"] == "Line 3."
        assert content(parts[1]["prompt_text"])[0]["prev_en"] == "Line 12."
        assert len(content(c.get(URL).json()["prompt_text"])) == 5
    assert files(w) == before


def test_split_prefers_anchors_and_never_drops_tail():
    items = [{"id": i, "en": "Example", "anchor": i==4} for i in range(8)]
    assert translation_parts.split_ids(items, 5) == [[0, 1, 2, 3], [4, 5, 6, 7]]
    assert translation_parts.split_ids(items, 1) == [[i] for i in range(8)]


def test_resume_out_of_order_repeated_then_finalize(corpus):
    w, cfg, rows = corpus
    first = raw(rows, [17, 9], {"Carbon": "kˈɑːbən"}, delivery="calm")
    with TestClient(web.create_app(cfg)) as c:
        for _ in range(2):
            r = c.post(URL + "/import-reply", json={"reply_text": first}).json()
            assert not r["ok"] and r["missing"] == [8, 12, 3]
        assert not (w / "translated.json").exists()
        assert not (w / "phonemes.json").exists()
    with TestClient(web.create_app(cfg)) as c:
        p = c.get(URL).json()
        assert not p["reply_text"] and p["partial"]["received"] == 2
        assert p["pending_ids"] == [8, 12, 3]
        assert content(p["prompt_text"])[-1]["next_vi"] == "Câu 17."
        assert c.post(URL + "/regenerate-prompt", json={"style": "tutorial"}).is_success
        assert [r["id"] for r in content(c.get(URL).json()["prompt_text"])] == [8, 12, 3]
        assert c.post(URL + "/import-reply", json={"reply_text": raw(rows, [8, 12])}).json()["missing"] == [3]
        assert c.post(URL + "/import-reply", json={"reply_text": raw(rows, [3])}).json()["ok"]
        p = c.get(URL).json()
        assert not p["pending_ids"] and p["partial"] is None
        assert [r["id"] for r in p["rows"]] == [8, 12, 3, 17, 9]
        assert p["rows"][-1]["delivery"] == "calm"
        assert p["phonemes"] == {"Carbon": "kˈɑːbən"}
        assert not (w / translation_parts.PENDING).exists()
        assert len(translate.parse_manual_replies(p["reply_text"])) == 5


@pytest.mark.parametrize("kind", ["ipa", "delivery", "vi"])
def test_conflicting_part_is_rejected_with_visible_reason(corpus, kind):
    w, cfg, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, [8], {"Carbon":"kˈɑːbən"}, delivery="calm"))
    data = json.loads(raw(rows, [8,12]))
    if kind == "ipa":
        data["phonemes"] = {"carbon": "kˈɪbən"}
    else:
        data["sentences"][0][kind] = "excited" if kind == "delivery" else "Khác."
    with TestClient(web.create_app(cfg)) as c:
        res = c.post(URL + "/import-reply", json={"reply_text": json.dumps(data)})
        assert res.status_code == 400 and "Xung đột" in res.json()["detail"]
        p = c.get(URL).json()
        assert p["partial"]["conflicts"] and p["partial"]["received"] == 1
        assert p["pending_ids"] == [12,3,17,9]
        assert not p["rows"]
        assert c.post(URL + "/import-reply", json={"reply_text": raw(rows,[12,3,17,9])}).json()["ok"]


def test_source_change_drops_old_pending_and_rejects_foreign_ids(corpus):
    w, cfg, rows = corpus
    with TestClient(web.create_app(cfg)) as c:
        c.post(URL + "/import-reply", json={"reply_text":raw(rows, [8])}).raise_for_status()
        old = files(w)
        for ids in ([100], [3,3]):
            assert c.post(URL + "/import-reply", json={"reply_text":raw(rows, ids)}).status_code == 400
        assert files(w) == old
        c.post(URL + "/source", json={"revision":sync.digest(rows),"updates":{"8":"Changed."}}).raise_for_status()
        assert c.get(URL).json()["partial"] is None
        assert c.post(URL + "/import-reply", json={"reply_text":raw(rows,[12])}).status_code == 400
        current = read_json(w / "sentences.json")
        assert c.post(URL + "/import-reply", json={"reply_text":raw(current,[12,3,17,9])}).json()["missing"] == [8]


def test_changed_source_pending_scope_keeps_existing_edits(corpus):
    w, cfg, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows,[8,12,3,17,9]))
    old = read_json(w / "translated.json")
    old[0].update(vi="Sửa bằng tay.",delivery="calm")
    translate.save_rows(w,old)
    write_json(w / "phonemes.json",{"Demo":"dˈɛmoʊ"})
    with TestClient(web.create_app(cfg)) as c:
        c.post(URL + "/source", json={"updates":{"12":"New.","3":"Example."}}).raise_for_status()
        new = read_json(w / "sentences.json")
        for ids in ([8], [12,17]):
            assert c.post(URL + "/import-reply", json={"reply_text":raw(new,ids)}).status_code == 400
        assert c.post(URL + "/import-reply",json={"reply_text":raw(new,[12])}).json()["missing"] == [3]
        assert read_json(w / "translated.json") == old
        p = c.get(URL).json()
        assert p["partial"]["total"] == 2 and p["pending_ids"] == [3]
        assert c.post(URL + "/import-reply",json={"reply_text":raw(new,[3])}).json()["ok"]
        p = c.get(URL).json()
        assert p["rows"][0]["vi"] == "Sửa bằng tay." and p["rows"][0]["delivery"] == "calm"
        assert p["phonemes"] == {"Demo":"dˈɛmoʊ"}


def test_two_clients_revision_conflict_is_atomic(corpus):
    w, cfg, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows,[8,12,3,17,9]))
    with TestClient(web.create_app(cfg)) as c:
        base = c.get(URL).json()
        for path, revision, one, two in [
            ("/sentences","translation_revision",{"updates":{"8":"Nháp A."}},{"deliveries":{"8":"calm"}}),
            ("/phonemes","ipa_revision",{"phonemes":{"Demo":"dˈɛmoʊ"}},{"phonemes":{"Demo":"dˈiːmoʊ"}})]:
            first = c.post(URL+path,json={"revision":base[revision],**one}).json()
            assert first["revision"] != base[revision]
            before = files(w)
            assert c.post(URL+path,json={"revision":base[revision],**two}).status_code == 409
            assert files(w) == before
            assert c.post(URL+path,json={"revision":first["revision"],**two}).is_success


@pytest.mark.parametrize("en,vi,kind",[
    ("Revenue rose by 20%.","Doanh thu giảm 20%.","direction"),
    ("Use at least 4 GB.","Dùng tối đa 4 GB.","bound"),
    ("From 10% to 20%.","Từ 20% xuống 10%.","range"),
    ("It fell by 20%.","Giảm còn 20%.","change"),
    ("It fell to 20%.","Giảm đi 20%.","change"),
    ("At most 5 minutes.","Ít nhất 5 phút.","bound"),
    ("Prices fell 3%, sales rose 4%.","Giá tăng 3%, doanh thu tăng 4%.","direction"),
])
def test_relation_warnings(en,vi,kind):
    assert kind in [i["kind"] for i in fidelity.check(en,vi)]


@pytest.mark.parametrize("en,vi",[
    ("Revenue rose by 20%.","Doanh thu tăng 20%."),
    ("Use at least 4 GB.","Dùng không dưới 4 GB."),
    ("Use no more than 4 GB.","Dùng tối đa 4 GB."),
    ("From 10% to 20%.","Từ 10% lên 20%."),
    ("It fell by 20%.","Giảm đi 20%."),
    ("It fell to 20%.","Giảm còn 20%."),
    ("It fell to 20%.","Giảm xuống còn 20%."),
    ("At most 5 minutes.","Không quá 5 phút."),
    ("Prices fell 3%, sales rose 4%.","Doanh thu tăng 4%, giá giảm 3%."),
    ("Revenue rose 5%, costs fell 5%.","Chi phí giảm 5%, doanh thu tăng 5%."),
])
def test_equivalent_relations(en,vi):
    assert not fidelity.check(en,vi)


def test_qc_group_preview_and_silence_do_not_change_request_or_stop(corpus):
    w,cfg,_ = corpus
    rows = [{"id": 8,"start": 0,"end": 4,"en": "Revenue rose by 20%.","vi": "Doanh thu giảm 20%.","source_tail_ms": 400},
            {"id": 12,"start": 4.4,"end": 6,"en": "Hello.","vi": "Chào."}]
    write_json(w / "translated.json", rows)
    write_json(w / "sentences.json", [{"id": r["id"],"text": r["en"],"start": r["start"],"end": r["end"]} for r in rows])
    timeline = [{"id": 8,"start": 0,"duration": 2},{"id": 12,"start": 4.4,"duration": 1.6}]
    report = qc.evaluate_timeline(timeline, rows, video_duration=6)
    assert report["flagged_ids"] == [8]
    write_json(w / "timeline.json",timeline)
    write_json(w / "qc_report.json",report)
    before = files(w)
    with TestClient(web.create_app(cfg)) as c:
        p=c.get(URL).json()
        first=p["rows"][0]
        assert first["manual_review"] and first["fidelity_issues"]
        assert first["silence"]=={"raw":2000,"credited":400,"excess":1600,"limit":500}
        assert files(w)==before
        result=c.post(URL+"/qc-fix-prompt",json={"natural":[12]}).json()
        after=files(w)
        p=c.get(URL).json()
        assert [r["id"] for r in p["rows"] if r["in_qc_prompt"]] == result["flagged_ids"]
        assert [r["id"] for r in p["rows"] if r["review_source"]] == result["source_review_ids"]
        assert files(w)==after


def test_duplicate_after_completion_never_reopens_pending_or_loses_manual_changes(corpus):
    w, cfg, rows = corpus
    a = raw(rows, [8,12], {"Demo": "dˈɛmoʊ"})
    b = raw(rows, [3,17,9])
    with TestClient(web.create_app(cfg)) as c:
        for part in [a,b]:
            c.post(URL + "/import-reply",json={"reply_text":part}).raise_for_status()
        c.post(URL+"/sentences",json={"updates":{"8":"Lời mới."},"deliveries":{"8":"excited"}}).raise_for_status()
        c.post(URL+"/phonemes",json={"phonemes":{"Demo":"dˈiːmoʊ"}}).raise_for_status()
        before=files(w)
        for part in [b,a]:
            assert c.post(URL+"/import-reply",json={"reply_text":part}).json()["duplicate"]
        assert files(w)==before
        assert not c.get(URL).json()["partial"]


def test_versioned_pastes_cannot_silently_override_each_other(corpus):
    w,_,rows=corpus
    first = raw(rows,[8],{"Demo":"dˈɛmoʊ"})
    second = raw(rows,[12],{"Demo":"dˈɑːmoʊ"})
    with pytest.raises(ValueError, match="Xung đột"):
        translate.import_manual_reply(w,cli.ROOT,raw_text=first+"\n"+second)
    assert not (w / translation_parts.PENDING).exists()
    translate.import_manual_reply(w,cli.ROOT,raw_text=first)
    before=files(w)
    for part in ['[{"id":12,"vi":"Sai."}]',second[:-1]]:
        with pytest.raises(ValueError,match="source_id"):
            translate.import_manual_reply(w,cli.ROOT,raw_text=part)
    assert files(w)==before


def test_cli_split_then_resume_with_only_missing_ids(corpus, monkeypatch):
    w, cfg, rows=corpus
    # Chỉ thay khâu lấy nguồn, toàn bộ thao tác xuất/nhập dùng lệnh CLI.
    monkeypatch.setattr(cli,"run_pipeline",lambda args:0)
    args=["export-translate",w.name,"--config",str(cfg),"--part-size","2"]
    assert cli.main(args)==0
    folder,=(w/"manual/parts").iterdir()
    chunks=[content(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.txt"))]
    assert [r["id"] for chunk in chunks for r in chunk]==[8,12,3,17,9]
    for i,chunk in enumerate(reversed(chunks)):
        (w/"manual/reply.txt").write_text(raw(rows,[r["id"] for r in chunk]),encoding="utf8")
        assert cli.main(["import-translate",w.name,"--config",str(cfg)])==(0 if i==len(chunks)-1 else 1)
    assert len(read_json(w/"translated.json"))==5
    assert len(read_json(w/"manual/reply.txt")["sentences"])==5


def test_manual_updates_during_parts_survive_merge(corpus):
    w,_,rows=corpus
    ipa={"Demo":"dˈɛmoʊ"}
    translate.import_manual_reply(w,cli.ROOT,raw_text=raw(rows,[8,12,3,17,9],ipa,delivery="calm"))
    translate.import_manual_reply(w,cli.ROOT,raw_text=raw(rows,[8,12],ipa,delivery="calm"))
    old=read_json(w/"translated.json")
    old[0].update(vi="Giữ lời đã sửa.",delivery="excited")
    translate.save_rows(w,old)
    write_json(w/"phonemes.json",{"Demo":"dˈiːmoʊ"})
    translate.import_manual_reply(w,cli.ROOT,raw_text=raw(rows,[3,17,9]))
    assert read_json(w/"translated.json")[0]==old[0]
    assert read_json(w/"phonemes.json")=={"Demo":"dˈiːmoʊ"}


@pytest.mark.parametrize("local", [{"Carbon": "kˈɪbən"}, {}])
def test_source_change_preserves_manual_ipa_even_with_different_case(corpus, local):
    w, cfg, rows = corpus
    ids = [r["id"] for r in rows]
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, ids, {"Carbon": "kˈɑːbən"}))
    with TestClient(web.create_app(cfg)) as c:
        c.post(URL + "/phonemes", json={"phonemes": local}).raise_for_status()
        c.post(URL + "/source", json={"updates": {"8": "Carbon changed."}}).raise_for_status()
        new = read_json(w / "sentences.json")
        before = files(w)
        conflict = raw(new, [8], {"carbon": "kˈɛbən"})
        r = c.post(URL + "/import-reply", json={"reply_text": conflict})
        assert r.status_code == 400 and "Xung đột IPA" in r.json()["detail"]
        assert files(w) == before
        identical = raw(new, [8], {"carbon": "kˈɑːbən"})
        assert c.post(URL + "/import-reply", json={"reply_text": identical}).json()["ok"]
        assert read_json(w / "phonemes.json") == local


@pytest.mark.parametrize("action", ["edit", "cancel", "restore"])
def test_session_failure_restores_prompt_and_revision(corpus, monkeypatch, action):
    from pathlib import Path

    w, cfg, rows = corpus
    url = URL + "/translation-session"
    with TestClient(web.create_app(cfg)) as client:
        client.post(URL + "/import-reply", json={"reply_text": raw(rows, [8, 12])}).raise_for_status()
        session = client.get(url).json()
        if action == "restore":
            client.post(url, json={"action": "cancel", "revision": session["revision"]}).raise_for_status()
            session = client.get(url).json()
        body = {"action": action, "revision": session["revision"], "reply_text": raw(rows, [8])}
        if action == "restore":
            body["key"] = session["history"][0]
        before = files(w)
        target = "prompt.txt" if action == "cancel" else "missing.txt"
        write = Path.write_text

        def fail(path, *a, **kw):
            if path.name == target:
                raise PermissionError("Đang khóa prompt")
            return write(path, *a, **kw)

        with monkeypatch.context() as m:
            m.setattr(Path, "write_text", fail)
            res = client.post(url, json=body)
            assert res.status_code == 400 and "khóa prompt" in res.text
        assert client.get(url).json()["revision"] == session["revision"]
        assert {p: v for p, v in files(w).items() if "backups" not in p.parts} == {
            p: v for p, v in before.items() if "backups" not in p.parts}
        client.post(url, json=body).raise_for_status()


def test_session_edit_cancel_restore_and_complete(corpus):
    w, cfg, rows = corpus
    url = URL + "/translation-session"
    with TestClient(web.create_app(cfg)) as c:
        first = raw(rows, [8, 12], {"Demo": "dˈɛmoʊ"}, delivery="calm")
        c.post(URL + "/import-reply", json={"reply_text": first}).raise_for_status()
        before = files(w)
        session = c.get(url).json()
        assert session["reply"] == json.loads(first) and files(w) == before
        reply = session["reply"]
        reply["sentences"][0]["vi"] = "Đã sửa."
        reply["sentences"].pop()
        edit = {"action": "edit", "revision": session["revision"], "reply_text": json.dumps(reply)}
        c.post(url, json=edit).raise_for_status()
        assert c.get(URL).json()["pending_ids"] == [12, 3, 17, 9]
        assert c.post(url, json=edit).status_code == 400
        session = c.get(url).json()
        assert session["reply"] == reply
        c.post(url, json={"action": "cancel", "revision": session["revision"]}).raise_for_status()
        assert c.get(URL).json()["partial"] is None
        assert not (w / "manual/missing.txt").exists()
        current = c.get(url).json()
        assert len(current["history"]) == 2 and not current["active"]
        assert c.get(url, params={"key": "../manual/source"}).status_code == 400
        restore = {"action": "restore", "key": current["history"][0], "revision": current["revision"]}
        c.post(url, json=restore).raise_for_status()
        assert c.get(url).json()["reply"] == reply
        assert not (w / "translated.json").exists() and not (w / "phonemes.json").exists()
        assert c.post(URL + "/import-reply", json={"reply_text": raw(rows, [12, 3, 17, 9])}).json()["ok"]
        assert read_json(w / "translated.json")[0]["vi"] == "Đã sửa."
        assert read_json(w / "phonemes.json") == reply["phonemes"]


def test_source_change_archives_and_only_restores_verified_lines(corpus):
    _w, cfg, rows = corpus
    url = URL + "/translation-session"
    with TestClient(web.create_app(cfg)) as c:
        first = raw(rows, [8, 12], {"Demo": "dˈɛmoʊ"}, delivery="calm")
        c.post(URL + "/import-reply", json={"reply_text": first}).raise_for_status()
        c.post(URL + "/source", json={"updates": {"8": "Different."}}).raise_for_status()
        current = c.get(url).json()
        assert not current["active"]
        key, = current["history"]
        preview = c.get(url, params={"key": key}).json()
        assert preview["reply"] == json.loads(first)
        assert [r["id"] for r in preview["restore"]["sentences"]] == [12]
        assert not preview["restore"]["phonemes"]
        c.post(url, json={"action": "restore", "revision": current["revision"], "key": key}).raise_for_status()
        assert c.get(URL).json()["pending_ids"] == [8, 3, 17, 9]
        assert c.get(url).json()["reply"] == preview["restore"]


def test_fix_conflict_in_received_part_preserves_local_edits(corpus):
    w, cfg, rows = corpus
    url = URL + "/translation-session"
    with TestClient(web.create_app(cfg)) as c:
        def submit(text):
            return c.post(URL + "/import-reply", json={"reply_text": text})
        assert submit(raw(rows, [8, 12, 3, 17, 9])).json()["ok"]
        c.post(URL + "/sentences", json={"updates": {"8": "Lời sửa tay."}}).raise_for_status()
        submit(raw(rows, [8, 12]).replace("8.", "8!")).raise_for_status()
        last = raw(rows, [3, 17, 9])
        assert submit(last).status_code == 400
        old = read_json(w / "translated.json")
        session = c.get(url).json()
        for invalid in [raw(rows, [8, 8]), raw(rows, [90]), raw(rows, [8, 12, 3, 17, 9]), "{}"]:
            r = c.post(url, json={"action": "edit", "revision": session["revision"], "reply_text": invalid})
            assert r.status_code == 400
        c.post(url, json={"action": "edit", "revision": session["revision"],
                          "reply_text": raw(rows, [8, 12])}).raise_for_status()
        assert submit(last).json()["ok"]
        assert read_json(w / "translated.json") == old


def test_backup_failure_keeps_pending_and_source(corpus, monkeypatch):
    w, cfg, rows = corpus
    translate.import_manual_reply(w, cli.ROOT, raw_text=raw(rows, [8]))
    before = files(w)

    def fail(*args):
        raise OSError("Không còn chỗ trống.")

    monkeypatch.setattr(translation_parts, "write_json", fail)
    with TestClient(web.create_app(cfg)) as c:
        session = c.get(URL + "/translation-session").json()
        assert c.post(URL + "/translation-session", json={"action": "cancel",
                      "revision": session["revision"]}).status_code == 400
        assert c.post(URL + "/source", json={"updates": {"8": "New."}}).status_code == 400
    assert files(w) == before
