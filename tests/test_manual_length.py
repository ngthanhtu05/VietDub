import json
from pathlib import Path

from dub import cli, sync
from dub.translate import _syllable_plan, export_manual_prompt, import_manual_reply

ROOT = Path(__file__).resolve().parent.parent


def test_default_length_budget_uses_calibrated_floor_and_target():
    # Đo trên 520 câu VieNeu thật: sàn 0,85 / mục tiêu 0,92 khung câu ở 4,7 âm tiết/giây
    sents = [{"id": 1, "start": 0.0, "end": 5.0, "text": " ".join(["word"] * 16)}]
    assert _syllable_plan(sents, total=6.0)[1] == (20, 22, 28)


def test_forecast_warns_when_sparse_long_sentence_would_finish_early():
    from dub.translate import _length_forecast

    ac = cli.read_config(ROOT / "config.yaml")["align"]

    def forecast(item, n, duration):
        return _length_forecast([item], {2: "Lời thử."}, {2: n}, ac, {2: duration}, {})["short"]

    for sec, n in ((7.52, 28), (9.095, 30)):
        item = {"id": 2, "start": 0, "sec": sec, "anchor": True, "min_syllables": 22, "target_syllables": round(4.3 * sec),
                "max_syllables": 46, "en": "They have really, really, really long trunks and that's cool."}
        assert forecast(item, n, n / 4.7) == [2]
        assert not forecast(item, n, sec * .95)
        item.update(sec=5.0, frame_sec=sec)
        assert not forecast(item, n, n / 4.7)


def test_config_uses_calibrated_length_ratios():
    align = cli.load_config(ROOT / "config.yaml", None)["align"]
    assert align["min_syllable_ratio"] == 0.85
    assert align["target_syllable_ratio"] == 0.92


def _write_project(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({"title": "Demo", "channel": "Dev", "duration": 12.0}),
                                        encoding="utf-8")
    sents = [
        {"id": 1, "start": 0.0, "end": 5.0,
         "text": "Today I want to share with you a really neat way to save a lot of time every day."},
        {"id": 2, "start": 5.5, "end": 7.5, "text": "Quick note here, okay?"},
        {"id": 3, "start": 8.0, "end": 10.0, "text": "Thanks a lot for watching."},
    ]
    (tmp_path / "sentences.json").write_text(json.dumps(sents), encoding="utf-8")


def test_manual_prompt_puts_target_first_without_requiring_self_count(tmp_path):
    _write_project(tmp_path)
    prompt_p, _ = export_manual_prompt(tmp_path, ROOT, align_cfg={})
    txt = prompt_p.read_text(encoding="utf-8")
    row = next(line for line in txt.splitlines() if line.startswith('{"id": 1'))
    assert list(json.loads(row)) == ["id", "sec", "target_syllables", "min_syllables", "max_syllables", "en"]
    assert '"syl"' not in txt
    assert "không phải mục tiêu" in txt  # min/max chỉ là giới hạn, không nhắm vào sàn
    assert "```json" in txt and "nút Copy" in txt  # yêu cầu bọc code block để hiện nút Copy trên ChatGPT/Claude


def test_legacy_import_flags_wrong_length_and_fix_reply_can_be_appended(tmp_path):
    _write_project(tmp_path)
    # Dự án cũ chưa xuất prompt có mã nguồn cho phép dán nối bản sửa.
    (tmp_path / "manual").mkdir(exist_ok=True)
    reply = tmp_path / "manual" / "reply.txt"
    reply.write_text(json.dumps({"phonemes": {}, "sentences": [
        {"id": 1, "syl": 5, "vi": "Câu này quá ngắn thôi."},
        {"id": 2, "syl": 19, "vi": "Đây là một ghi chú rất nhanh mà mình muốn nói thêm với các bạn ngay bây giờ nhé."},
        {"id": 3, "syl": 10, "vi": "Cảm ơn các bạn đã theo dõi video nhé."},
    ]}, ensure_ascii=False), encoding="utf-8")

    res = import_manual_reply(tmp_path, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    assert res["ok"] is True
    assert res["length_fix"]["short"] == [1] and res["length_fix"]["long"] == [2]
    assert {i["id"]: i["action"] for i in res["length_fix"]["items"]} == {1: "expand", 2: "shorten"}
    assert not (tmp_path / "manual/fix_length.txt").exists()

    legacy = tmp_path / "manual/fix_length.txt"
    legacy.write_text("old record")
    # Dán nối bản sửa vẫn cập nhật đúng câu.
    with open(reply, "a", encoding="utf-8") as f:
        f.write("\n" + json.dumps([
            {"id": 1, "syl": 23, "vi": "Thật ra hôm nay mình muốn chia sẻ với các bạn một cách làm khá hay "
                                       "để tiết kiệm thời gian mỗi ngày."},
            {"id": 2, "syl": 8, "vi": "Ghi chú nhanh một chút nhé các bạn."},
        ], ensure_ascii=False))
    res2 = import_manual_reply(tmp_path, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    assert res2["length_fix"]["short"] == [] and res2["length_fix"]["long"] == []
    assert not res2["length_fix"]["items"]
    assert legacy.read_text() == "old record"
    rows = {r["id"]: r["vi"] for r in json.loads((tmp_path / "translated.json").read_text(encoding="utf-8"))}
    assert rows[1].startswith("Thật ra hôm nay") and rows[2] == "Ghi chú nhanh một chút nhé các bạn."


def test_web_import_reply_returns_only_forecast_ids(tmp_path):
    from fastapi.testclient import TestClient

    from dub.web import create_app

    work = tmp_path / "work" / "dQw4w9WgXcQ"
    work.mkdir(parents=True)
    _write_project(work)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nalign: {}\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))
    project = client.get("/api/project/dQw4w9WgXcQ").json()
    reply = json.dumps({"source_id": project["source_revision"], "phonemes": {}, "sentences": [
        {"id": 1, "syl": 5, "vi": "Câu này quá ngắn thôi."},
        {"id": 2, "syl": 8, "vi": "Ghi chú nhanh một chút nhé các bạn."},
        {"id": 3, "syl": 10, "vi": "Cảm ơn các bạn đã theo dõi video nhé."},
    ]}, ensure_ascii=False)
    r = client.post("/api/project/dQw4w9WgXcQ/import-reply", json={"reply_text": reply})
    assert r.status_code == 200, r.text
    fix = r.json()["length_fix"]
    assert fix["short"] == [1] and fix["long"] == []
    assert set(fix) == {"short", "long"}
    assert not (work / "manual/fix_length.txt").exists()


def test_import_only_flags_clearly_short_sentences(tmp_path):
    # Đo trên 4 video: cảnh báo ở sàn 0,80 (giữ giới hạn chống độn chữ) bắt 39/51 câu lỗi im lặng thật
    # mà chỉ báo nhầm 37 câu, thay vì 77 câu nếu dùng luôn sàn 0,85 của prompt.
    (tmp_path / "meta.json").write_text(json.dumps({"title": "Demo", "duration": 8.0}), encoding="utf-8")
    sents = [
        {"id": 1, "start": 0.0, "end": 5.0,
         "text": "Today I want to share with you a really neat way to save a lot of time every day."},
        {"id": 2, "start": 5.5, "end": 7.5, "text": "Thanks, guys."},
    ]
    (tmp_path / "sentences.json").write_text(json.dumps(sents), encoding="utf-8")
    (tmp_path / "manual").mkdir()
    (tmp_path / "manual" / "reply.txt").write_text(json.dumps([
        # 19 âm tiết: dưới sàn prompt (20) nhưng chưa tới mức ngắn rõ rệt (sàn kiểm tra 19)
        {"id": 1, "vi": "Hôm nay mình muốn chia sẻ với các bạn một cách rất hay để tiết kiệm thời gian nhé."},
        {"id": 2, "vi": "Cảm ơn mọi người."},
    ], ensure_ascii=False), encoding="utf-8")
    res = import_manual_reply(tmp_path, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    assert res["length_fix"]["short"] == [] and not res["length_fix"]["items"]


def test_manual_prompt_style_rules_from_real_translation_issues(tmp_path):
    # Các lỗi văn phong đo được trên ~630 câu dịch thủ công thật: trộn xưng hô (mình/ta/chúng ta),
    # mở đầu bằng "Nó" cho phần mềm/AI, độn từ nhấn mạnh để đủ độ dài, dịch máy móc "So/And" đầu câu.
    _write_project(tmp_path)
    prompt_p, _ = export_manual_prompt(tmp_path, ROOT, align_cfg={})
    txt = prompt_p.read_text(encoding="utf-8")
    assert 'KHÔNG chen "ta", "tôi", "chúng tôi"' in txt
    assert 'KHÔNG mở đầu câu bằng "Nó"' in txt
    assert "KHÔNG thêm từ nhấn mạnh mà bản gốc không có" in txt
    assert 'đừng dịch máy móc mọi "So" thành "Vậy"' in txt


def _tmp_root(tmp_path, glossary_csv: str) -> Path:
    root = tmp_path / "root"
    (root / "prompts").mkdir(parents=True)
    (root / "prompts" / "manual_translate.txt").write_text(
        (ROOT / "prompts" / "manual_translate.txt").read_text(encoding="utf-8"), encoding="utf-8")
    (root / "glossary.csv").write_text(glossary_csv, encoding="utf-8")
    return root


def test_manual_prompt_lets_llm_choose_terms_instead_of_injecting_glossary(tmp_path):
    root = _tmp_root(tmp_path, "en,vi,doc_la\nGPU,GPU,gi pi diu\ndeep learning,học sâu,\n")
    work = tmp_path / "w"
    work.mkdir()
    (work / "meta.json").write_text(json.dumps({"title": "Demo", "duration": 6.0}), encoding="utf-8")
    (work / "sentences.json").write_text(json.dumps([
        {"id": 1, "start": 0.0, "end": 4.0, "text": "We trained a deep learning model on a GPU."},
    ]), encoding="utf-8")
    txt = export_manual_prompt(work, root, align_cfg={})[0].read_text(encoding="utf-8")
    assert "THUẬT NGỮ BẮT BUỘC" not in txt and "→ học sâu" not in txt  # không chèn glossary.csv
    assert '"terms"' not in txt and '"sentences"' in txt
    assert '"phonemes"' in txt and '"readings"' not in txt


REPLY_WITH_TERMS = {
    "terms": [{"en": "deep learning", "vi": "học sâu"}, {"en": "pull request", "vi": "pull request"}],
    "phonemes": {},
    "sentences": [
        {"id": 1, "syl": 9, "vi": "Mình đã huấn luyện mô hình học sâu."},
        {"id": 2, "syl": 8, "vi": "Rồi mở một pull request nhé."},
    ],
}


def _two_sentence_work(tmp_path):
    work = tmp_path / "w"
    (work / "manual").mkdir(parents=True)
    (work / "meta.json").write_text(json.dumps({"title": "Demo", "duration": 6.0}), encoding="utf-8")
    (work / "sentences.json").write_text(json.dumps([
        {"id": 1, "start": 0.0, "end": 2.2, "text": "We trained a deep learning model."},
        {"id": 2, "start": 2.5, "end": 4.5, "text": "Then we opened a pull request."},
    ]), encoding="utf-8")
    return work


def test_legacy_reply_imports_sentences_without_persisting_term_choices(tmp_path):
    work = _two_sentence_work(tmp_path)
    (work / "manual" / "reply.txt").write_text(json.dumps(REPLY_WITH_TERMS, ensure_ascii=False), encoding="utf-8")
    res = import_manual_reply(work, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    assert res["ok"] is True and res["total"] == 2  # "terms" đứng trước không làm mất "sentences"
    assert not (work / "terms.json").exists()
    assert json.loads((work / "translated.json").read_text(encoding="utf-8"))[0]["vi"] == "Mình đã huấn luyện mô hình học sâu."


def test_follow_up_prompts_use_sentence_context_and_ignore_legacy_term_files(tmp_path):
    work = _two_sentence_work(tmp_path)
    legacy = work / "terms.json"
    legacy.write_text(json.dumps([{"en":"deep learning","vi":"MAPPING_FROM_PAST"}]), encoding="utf-8")
    partial = {**REPLY_WITH_TERMS, "sentences": REPLY_WITH_TERMS["sentences"][:1]}  # thiếu câu 2
    (work / "manual" / "reply.txt").write_text(json.dumps(partial, ensure_ascii=False), encoding="utf-8")
    res = import_manual_reply(work, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    assert res["ok"] is False and res["missing"] == [2]
    miss = res["missing_file"].read_text(encoding="utf-8")
    assert "MAPPING_FROM_PAST" not in miss and "deep learning → học sâu" not in miss
    assert '"terms"' not in miss and '"id": 2' in miss

    # Prompt sửa câu ngắn chỉ dựa vào ngữ cảnh gần.
    full = {**REPLY_WITH_TERMS, "sentences": [{"id": 1, "vi": "Học sâu."}, REPLY_WITH_TERMS["sentences"][1]]}
    (work / "manual" / "reply.txt").write_text(json.dumps(full, ensure_ascii=False), encoding="utf-8")
    res2 = import_manual_reply(work, ROOT, align_cfg={}, confirm_legacy=lambda *_: True)
    fix = json.dumps(res2["length_fix"]["items"], ensure_ascii=False)
    assert "deep learning → học sâu" not in fix and "MAPPING_FROM_PAST" not in fix
    assert "MAPPING_FROM_PAST" in legacy.read_text(encoding="utf-8")
    # Ngữ cảnh câu kề (next_vi) được đính kèm để sửa độ dài mà không đứt mạch nói
    assert '"next_vi": "Rồi mở một pull request nhé."' in fix


def test_manual_prompt_priority_asr_guardrail_and_semantic_punctuation():
    # Kiểm tra các cải tiến P0/P1/P2 trên toàn bộ bộ prompt (thủ công + tự động)
    manual = (ROOT / "prompts" / "manual_translate.txt").read_text(encoding="utf-8")
    assert "## 1. HỒ SƠ VIDEO & PHONG CÁCH" in manual
    assert "## 2. THỨ TỰ ƯU TIÊN & QUY TRÌNH DỊCH" in manual
    assert "Global Flow" in manual
    assert "Phân biệt sửa lỗi nhận dạng giọng nói với sửa kiến thức" in manual
    assert "14 chữ" not in manual  # đã bỏ quy tắc chèn dấu phẩy máy móc theo số chữ
    assert "KHÔNG chèn dấu phẩy máy móc" in manual


def test_style_presets_keep_verified_ipa_hint(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    (work / "meta.json").write_text(json.dumps({"title": "RabbitMQ Talk", "channel": "TED", "duration": 10.0}),
                                    encoding="utf-8")
    (work / "sentences.json").write_text(json.dumps([
        {"id": 1, "start": 0.0, "end": 5.0, "text": "RabbitMQ uses AMQP and a CLI tool inside a Docker container."},
        {"id": 2, "start": 5.2, "end": 9.5, "text": "You may deploy it to a server with an API."},
    ]), encoding="utf-8")

    # 1. Preset ted_talk đổi xưng hô sang "tôi" – "các bạn" (không ép "mình")
    p_ted, _ = export_manual_prompt(work, ROOT, align_cfg={}, style="ted_talk")
    txt_ted = p_ted.read_text(encoding="utf-8")
    assert "Loại video: ted_talk" in txt_ted
    assert 'xưng "tôi"' in txt_ted
    # Tự động liệt kê từ đã có trong từ điển xác minh phonemes_en.csv xuất hiện trong video
    assert "Từ điển phát âm xác minh của hệ thống đã có sẵn" in txt_ted
    assert "AMQP" in txt_ted and "CLI" in txt_ted and "RabbitMQ" in txt_ted

    # 2. Tùy biến phong cách cho hội nghị
    p_custom, _ = export_manual_prompt(
        work, ROOT, align_cfg={},
        style={"video_type": "conference_talk", "formality": "formal", "address": "tôi – quý vị"},
    )
    txt_custom = p_custom.read_text(encoding="utf-8")
    assert "Loại video: conference_talk | Mức độ trang trọng: formal" in txt_custom
    assert "tôi – quý vị" in txt_custom
    assert "developer_friendly" not in txt_custom and '"terms"' not in txt_custom
    assert "Docker" in txt_custom and "container" in txt_custom
    assert "Kubernetes" not in txt_custom and "Stack Overflow" not in txt_custom  # không phình prompt


def test_python_validator_catches_plurals_format_pronouns_ipa_and_duplicates(tmp_path):
    from dub.translate import validate_translation

    rows = [
        {"id": 1, "start": 0.0, "end": 4.0, "en": "RabbitMQ manages a queue for servers.",
         "vi": "RabbitMQ giúp mình quản lý queue cho các servers."},
        {"id": 2, "start": 4.2, "end": 8.0, "en": "It sends data quickly.",
         "vi": "RabbitMQ giúp mình gửi **dữ liệu** rất nhanh 🚀"},
        {"id": 3, "start": 8.2, "end": 12.0, "en": "It scales well.",
         "vi": "RabbitMQ giúp tôi mở rộng tốt hơn."},
        {"id": 4, "start": 12.2, "end": 15.0, "en": "It runs on Docker.",
         "vi": "Nó chạy trên nhiều APIs."},
    ]
    raw = json.dumps({
        "terms": [{"en": "queue", "vi": "hàng đợi"}, {"en": "server", "vi": "server"}],
        "phonemes": {"BadWord": "tiếng việt 123", "file": "faɪl"},
        "sentences": [
            {"id": 1, "syl": 10, "vi": rows[0]["vi"]},
            {"id": 1, "syl": 2, "vi": rows[0]["vi"]},  # trùng ID trong cùng một khối
            {"id": 2, "syl": 10, "vi": rows[1]["vi"]},
            {"id": 3, "syl": 9, "vi": rows[2]["vi"]},
            {"id": 4, "syl": 6, "vi": rows[3]["vi"]},
            {"id": 99, "syl": 3, "vi": "ID lạ"},
        ],
    }, ensure_ascii=False)
    val = validate_translation(
        rows,
        phonemes={"BadWord": "tiếng việt 123", "file": "faɪl"},
        root=ROOT,
        raw_text=raw,
    )
    assert val["ok"] is False
    assert val["duplicate_ids"] == [1]
    assert val["unknown_ids"] == [99]
    assert not any(x["id"] == 1 and x["term"] == "queue" for x in val["term_issues"])
    assert any(x["id"] == 1 and "servers" in x["reason"] for x in val["term_issues"])
    assert any(x["id"] == 4 and "APIs" in x["reason"] for x in val["term_issues"])
    assert any(x["id"] == 2 and "markdown" in x["reason"] for x in val["format_issues"])
    assert any(x["id"] == 2 and "emoji" in x["reason"] for x in val["format_issues"])
    assert any(x["id"] == 3 and "trộn xưng hô" in x["reason"] for x in val["style_issues"])
    assert any(x["id"] == 3 and "3 câu liên tiếp" in x["reason"] for x in val["style_issues"])
    assert any(x["id"] == 4 and "Nó" in x["reason"] for x in val["style_issues"])
    assert any(x["term"] == "BadWord" for x in val["ipa_invalid"])
    assert "file" in val["ipa_redundant"]
    assert "syl_mismatch" not in val


def test_web_legacy_project_regenerates_by_style_without_shared_terms(tmp_path):
    from fastapi.testclient import TestClient

    from dub.web import create_app

    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "manual_translate.txt").write_text(
        (ROOT / "prompts" / "manual_translate.txt").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "glossaries").mkdir()
    (tmp_path / "glossaries" / "tech.csv").write_text("en,vi,doc_la\nDocker,Docker,đóc cơ\n", encoding="utf-8")
    (tmp_path / "dub/assets").mkdir(parents=True)
    (tmp_path / "dub/assets/phonemes_en.csv").write_text("term,ipa\ncli,sˈiː ˈɛl ˈaɪ\n", encoding="utf-8")
    work = tmp_path / "work" / "dQw4w9WgXcQ"
    work.mkdir(parents=True)
    _write_project(work)
    (work / "project.json").write_text('{"topic":"tech", "style":"tutorial"}', encoding="utf-8")
    (work / "manual").mkdir()
    old = work / "manual/prompt.txt"
    old.write_text('Object gồm 3 khóa:\n- "terms": bảng thuật ngữ cũ', encoding="utf-8")
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nalign: {}\ntopic: tech\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))

    boot = client.get("/api/bootstrap").json()
    assert any(s["id"] == "ted_talk" for s in boot["style_presets"])
    assert "topics" not in boot and "topic" not in boot["config"]
    proj = client.get("/api/project/dQw4w9WgXcQ").json()
    assert "terms_count" not in proj and "topic" not in proj["project_config"]
    assert '"terms"' not in proj["prompt_text"] and "Loại video: tutorial" in proj["prompt_text"]
    assert '"terms"' in old.read_text(encoding="utf-8")
    legacy = "Lượt ② · Bạn là biên dịch viên kiêm biên tập lời lồng tiếng Việt."
    old.write_text(legacy, encoding="utf-8")
    reply_file = work / "manual/reply.txt"
    reply_file.write_text("Bản nháp đang soạn", encoding="utf-8")
    preview = client.get("/api/project/dQw4w9WgXcQ").json()
    assert preview["prompt_text"].startswith("Lượt ② · Biên tập lời")
    assert preview["source_revision"] in preview["prompt_text"]
    assert old.read_text(encoding="utf-8") == legacy
    assert preview["reply_text"] == reply_file.read_text(encoding="utf-8") == "Bản nháp đang soạn"
    old.write_text('Yêu cầu cũ "syl"', encoding="utf-8")
    preview = client.get("/api/project/dQw4w9WgXcQ").json()["prompt_text"]
    assert '"syl"' not in preview and '"syl"' in old.read_text(encoding="utf-8")
    old.write_text('Yêu cầu cũ\n- "readings": ...', encoding="utf-8")
    preview = client.get("/api/project/dQw4w9WgXcQ").json()["prompt_text"]
    assert '"phonemes"' in preview and '"readings"' not in preview
    old.write_text("THUẬT NGỮ BẮT BUỘC:\n- queue → hàng đợi", encoding="utf-8")
    preview = client.get("/api/project/dQw4w9WgXcQ").json()["prompt_text"]
    assert "queue → hàng đợi" not in preview and "Loại video: tutorial" in preview

    regen = client.post("/api/project/dQw4w9WgXcQ/regenerate-prompt",
                        json={"style": "lecture", "topic": "tech"}).json()
    assert regen["ok"] is True and regen["style"] == "lecture" and "topic" not in regen
    assert "Loại video: lecture" in regen["prompt_text"]

    reply = json.dumps({
        "source_id": proj["source_revision"],
        "terms": [{"en": "queue", "vi": "hàng đợi"}],
        "phonemes": {},
        "sentences": [
            {"id": 1, "syl": 22, "vi": "Hôm nay tôi muốn chia sẻ với các bạn một cách rất hay để tiết kiệm thời gian mỗi ngày."},
            {"id": 2, "syl": 8, "vi": "Ghi chú nhanh một chút nhé các bạn."},
            {"id": 3, "syl": 10, "vi": "Cảm ơn các bạn đã theo dõi video nhé."},
        ],
    }, ensure_ascii=False)
    imp = client.post("/api/project/dQw4w9WgXcQ/import-reply", json={"reply_text": reply}).json()
    assert imp["ok"] is True and imp["validation"]["ok"] is True

    assert client.post("/api/project/dQw4w9WgXcQ/save-terms", json={}).status_code == 404
    assert not (work / "terms.json").exists()


def test_import_collects_metadata_once_and_ignores_old_counts(tmp_path, monkeypatch):
    from dub import translate

    _write_project(tmp_path)
    calls = []
    original = translate._json_blocks

    def counted(raw):
        calls.append(raw)
        yield from original(raw)

    monkeypatch.setattr(translate, "_json_blocks", counted)
    rows = [{"id": i, "vi": "Xin chào.", "delivery": "calm"} for i in (1, 2, 3)]
    for old in (False, True):
        source = json.loads((tmp_path / "sentences.json").read_text(encoding="utf8"))
        raw = json.dumps({"source_id": sync.digest(source),
                          "sentences": [dict(r, syl=999) if old else r for r in rows]})
        res = import_manual_reply(tmp_path, ROOT, raw_text=raw)
        assert calls == [raw]
        assert "syl_mismatch" not in res["validation"]
        assert all(r["delivery"] == "calm" for r in json.loads((tmp_path / "translated.json").read_text("utf8")))
        calls.clear()
