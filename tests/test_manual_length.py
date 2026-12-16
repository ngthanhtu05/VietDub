import json
from pathlib import Path

import yaml

from dub.translate import _syllable_ranges, _syllable_targets, export_manual_prompt, import_manual_reply

ROOT = Path(__file__).resolve().parent.parent


def test_default_length_budget_uses_calibrated_floor_and_target():
    # Đo trên 520 câu VieNeu thật: sàn 0,85 / mục tiêu 0,92 khung câu ở 4,7 âm tiết/giây
    sents = [{"id": 1, "start": 0.0, "end": 5.0, "text": " ".join(["word"] * 16)}]
    ranges = _syllable_ranges(sents, total=6.0, align_cfg={})
    targets = _syllable_targets(sents, ranges, align_cfg={})
    assert ranges[1] == (20, 28)
    assert targets[1] == 22


def test_config_uses_calibrated_length_ratios():
    align = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["align"]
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


def test_manual_prompt_puts_target_first_and_asks_model_to_count(tmp_path):
    _write_project(tmp_path)
    for engine in ("vieneu", None):
        prompt_p, _ = export_manual_prompt(tmp_path, ROOT, align_cfg={}, engine=engine)
        txt = prompt_p.read_text(encoding="utf-8")
        row = next(line for line in txt.splitlines() if line.startswith('{"id": 1'))
        assert list(json.loads(row)) == ["id", "sec", "target_syllables", "min_syllables", "max_syllables", "en"]
        assert '"syl"' in txt  # yêu cầu mô hình tự đếm âm tiết từng câu
        assert "không phải mục tiêu" in txt  # min/max chỉ là giới hạn, không nhắm vào sàn


def test_import_flags_wrong_length_and_fix_reply_can_be_appended(tmp_path):
    _write_project(tmp_path)
    export_manual_prompt(tmp_path, ROOT, align_cfg={}, engine="vieneu")
    reply = tmp_path / "manual" / "reply.txt"
    reply.write_text(json.dumps({"phonemes": {}, "sentences": [
        {"id": 1, "syl": 5, "vi": "Câu này quá ngắn thôi."},
        {"id": 2, "syl": 19, "vi": "Đây là một ghi chú rất nhanh mà mình muốn nói thêm với các bạn ngay bây giờ nhé."},
        {"id": 3, "syl": 10, "vi": "Cảm ơn các bạn đã theo dõi video nhé."},
    ]}, ensure_ascii=False), encoding="utf-8")

    res = import_manual_reply(tmp_path, ROOT, align_cfg={}, engine="vieneu")
    assert res["ok"] is True
    assert res["length_fix"]["short"] == [1] and res["length_fix"]["long"] == [2]
    fix_path = res["length_fix"]["path"]
    fix_txt = fix_path.read_text(encoding="utf-8")
    assert '"id": 1' in fix_txt and '"id": 2' in fix_txt and '"id": 3' not in fix_txt
    assert '"action": "expand"' in fix_txt and '"action": "shorten"' in fix_txt
    assert "reply.txt" in fix_txt  # hướng dẫn dán nối vào cuối reply.txt rồi import lại

    # Dán câu trả lời sửa độ dài nối cuối reply.txt -> import lại hết cảnh báo, file sửa được dọn
    with open(reply, "a", encoding="utf-8") as f:
        f.write("\n" + json.dumps([
            {"id": 1, "syl": 23, "vi": "Thật ra hôm nay mình muốn chia sẻ với các bạn một cách làm khá hay "
                                       "để tiết kiệm thời gian mỗi ngày."},
            {"id": 2, "syl": 8, "vi": "Ghi chú nhanh một chút nhé các bạn."},
        ], ensure_ascii=False))
    res2 = import_manual_reply(tmp_path, ROOT, align_cfg={}, engine="vieneu")
    assert res2["length_fix"]["short"] == [] and res2["length_fix"]["long"] == []
    assert res2["length_fix"]["path"] is None and not fix_path.exists()
    rows = {r["id"]: r["vi"] for r in json.loads((tmp_path / "translated.json").read_text(encoding="utf-8"))}
    assert rows[1].startswith("Thật ra hôm nay") and rows[2] == "Ghi chú nhanh một chút nhé các bạn."


def test_web_import_reply_returns_length_fix_prompt(tmp_path):
    from fastapi.testclient import TestClient

    from dub.web import create_app

    work = tmp_path / "work" / "dQw4w9WgXcQ"
    work.mkdir(parents=True)
    _write_project(work)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("work_dir: work\nalign: {}\n", encoding="utf-8")
    client = TestClient(create_app(config_path=cfg_file, root=tmp_path))
    reply = json.dumps({"phonemes": {}, "sentences": [
        {"id": 1, "syl": 5, "vi": "Câu này quá ngắn thôi."},
        {"id": 2, "syl": 8, "vi": "Ghi chú nhanh một chút nhé các bạn."},
        {"id": 3, "syl": 10, "vi": "Cảm ơn các bạn đã theo dõi video nhé."},
    ]}, ensure_ascii=False)
    r = client.post("/api/project/dQw4w9WgXcQ/import-reply", json={"reply_text": reply})
    assert r.status_code == 200, r.text
    fix = r.json()["length_fix"]
    assert fix["short"] == [1] and fix["long"] == []
    assert '"id": 1' in fix["prompt_text"] and "CÁC CÂU CẦN SỬA ĐỘ DÀI" in fix["prompt_text"]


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
    res = import_manual_reply(tmp_path, ROOT, align_cfg={}, engine="vieneu")
    assert res["length_fix"]["short"] == [] and res["length_fix"]["path"] is None


def test_manual_prompt_style_rules_from_real_translation_issues(tmp_path):
    # Các lỗi văn phong đo được trên ~630 câu dịch thủ công thật: trộn xưng hô (mình/ta/chúng ta),
    # mở đầu bằng "Nó" cho phần mềm/AI, độn từ nhấn mạnh để đủ độ dài, dịch máy móc "So/And" đầu câu.
    _write_project(tmp_path)
    prompt_p, _ = export_manual_prompt(tmp_path, ROOT, align_cfg={}, engine="vieneu")
    txt = prompt_p.read_text(encoding="utf-8")
    assert 'KHÔNG chen "ta", "tôi", "chúng tôi"' in txt
    assert 'KHÔNG mở đầu câu bằng "Nó"' in txt
    assert "KHÔNG thêm từ nhấn mạnh mà bản gốc không có" in txt
    assert 'đừng dịch máy móc mọi "So" thành "Vậy"' in txt


def _tmp_root(tmp_path, glossary_csv: str) -> Path:
    root = tmp_path / "root"
    (root / "prompts").mkdir(parents=True)
    (root / "prompts" / "manual_translate.md").write_text(
        (ROOT / "prompts" / "manual_translate.md").read_text(encoding="utf-8"), encoding="utf-8")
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
    for engine in ("vieneu", None):
        txt = export_manual_prompt(work, root, align_cfg={}, engine=engine)[0].read_text(encoding="utf-8")
        assert "THUẬT NGỮ BẮT BUỘC" not in txt and "→ học sâu" not in txt  # không chèn glossary.csv
        assert '"terms"' in txt  # mô hình tự lập bảng thuật ngữ và trả về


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


def test_import_reads_terms_listed_before_sentences_and_saves_terms_json(tmp_path):
    work = _two_sentence_work(tmp_path)
    (work / "manual" / "reply.txt").write_text(json.dumps(REPLY_WITH_TERMS, ensure_ascii=False), encoding="utf-8")
    res = import_manual_reply(work, ROOT, align_cfg={}, engine="vieneu")
    assert res["ok"] is True and res["total"] == 2  # "terms" đứng trước không làm mất "sentences"
    assert json.loads((work / "terms.json").read_text(encoding="utf-8")) == REPLY_WITH_TERMS["terms"]


def test_follow_up_prompts_reuse_the_terms_the_llm_chose(tmp_path):
    work = _two_sentence_work(tmp_path)
    partial = {**REPLY_WITH_TERMS, "sentences": REPLY_WITH_TERMS["sentences"][:1]}  # thiếu câu 2
    (work / "manual" / "reply.txt").write_text(json.dumps(partial, ensure_ascii=False), encoding="utf-8")
    res = import_manual_reply(work, ROOT, align_cfg={}, engine="vieneu")
    assert res["ok"] is False and res["missing"] == [2]
    miss = res["missing_file"].read_text(encoding="utf-8")
    assert "deep learning → học sâu" in miss and "Giữ nguyên tiếng Anh: pull request" in miss

    # Câu 1 quá ngắn -> file sửa độ dài cũng nhắc lại bảng thuật ngữ đã chọn
    full = {**REPLY_WITH_TERMS, "sentences": [{"id": 1, "vi": "Học sâu."}, REPLY_WITH_TERMS["sentences"][1]]}
    (work / "manual" / "reply.txt").write_text(json.dumps(full, ensure_ascii=False), encoding="utf-8")
    res2 = import_manual_reply(work, ROOT, align_cfg={}, engine="vieneu")
    fix = res2["length_fix"]["path"].read_text(encoding="utf-8")
    assert "deep learning → học sâu" in fix
