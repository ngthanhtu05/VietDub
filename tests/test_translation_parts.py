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
    rows = [dict(id=i, start=n*3, end=n*3+2, text=f"Line {i}.") for n, i in enumerate([8, 12, 3, 17, 9])]
    write_json(w / "sentences.json", rows)
    write_json(w / "meta.json", {"duration": 15})
    write_json(w / "manual/source_review.json", {"source": sync.digest(rows), "context": {"topic": "Bài học"}})
    translate.export_manual_prompt(w, cli.ROOT)
    return w, cfg, rows


def raw(rows, ids, ipa=None, **fields):
    return json.dumps(dict(source_id=sync.digest(rows), phonemes=ipa or {},
                           sentences=[dict(id=i, vi=f"Câu {i}.", **fields) for i in ids]))


def content(prompt):
    return [json.loads(line) for line in prompt.split("DANH SÁCH CÂU CẦN DỊCH:")[1].strip().splitlines()]


def files(w):
    return {p.relative_to(w): (p.stat().st_mtime_ns, p.read_bytes()) for p in w.rglob("*") if p.is_file()}


URL = "/api/project/book"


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
    items = [dict(id=i, en="Example", anchor=i==4) for i in range(8)]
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
    rows = [dict(id=8,start=0,end=4,en="Revenue rose by 20%.",vi="Doanh thu giảm 20%.",source_tail_ms=400),
            dict(id=12,start=4.4,end=6,en="Hello.",vi="Chào.")]
    write_json(w / "translated.json", rows)
    write_json(w / "sentences.json", [dict(id=r["id"],text=r["en"],start=r["start"],end=r["end"]) for r in rows])
    timeline = [dict(id=8,start=0,duration=2),dict(id=12,start=4.4,duration=1.6)]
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
        edit = dict(action="edit", revision=session["revision"], reply_text=json.dumps(reply))
        c.post(url, json=edit).raise_for_status()
        assert c.get(URL).json()["pending_ids"] == [12, 3, 17, 9]
        assert c.post(url, json=edit).status_code == 400
        session = c.get(url).json()
        assert session["reply"] == reply
        c.post(url, json=dict(action="cancel", revision=session["revision"])).raise_for_status()
        assert c.get(URL).json()["partial"] is None
        assert not (w / "manual/missing.txt").exists()
        current = c.get(url).json()
        assert len(current["history"]) == 2 and not current["active"]
        assert c.get(url, params={"key": "../manual/source"}).status_code == 400
        restore = dict(action="restore", key=current["history"][0], revision=current["revision"])
        c.post(url, json=restore).raise_for_status()
        assert c.get(url).json()["reply"] == reply
        assert not (w / "translated.json").exists() and not (w / "phonemes.json").exists()
        assert c.post(URL + "/import-reply", json={"reply_text": raw(rows, [12, 3, 17, 9])}).json()["ok"]
        assert read_json(w / "translated.json")[0]["vi"] == "Đã sửa."
        assert read_json(w / "phonemes.json") == reply["phonemes"]


def test_source_change_archives_and_only_restores_verified_lines(corpus):
    w, cfg, rows = corpus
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
        c.post(url, json=dict(action="restore", revision=current["revision"], key=key)).raise_for_status()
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
            r = c.post(url, json=dict(action="edit", revision=session["revision"], reply_text=invalid))
            assert r.status_code == 400
        c.post(url, json=dict(action="edit", revision=session["revision"],
                              reply_text=raw(rows, [8, 12]))).raise_for_status()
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
