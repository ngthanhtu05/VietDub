import json
import re

from dub.llm import parse_json
from dub.translate import items_to_map, translate_all


class FakeLLM:
    """Trả lời giả: dịch = "VI:" + câu, cố tình làm rơi một câu ở lần gọi đầu."""

    name = "fake"

    def __init__(self, drop_first=True):
        self.calls = []
        self.drop_first = drop_first

    def generate(self, prompt: str) -> str:
        self.calls.append(prompt)
        block = prompt.rsplit("\n\n", 1)[-1] if "CÂU CẦN" in prompt or "CÁC CÂU" in prompt else ""
        rows = [json.loads(line) for line in block.splitlines() if line.startswith("{")]
        out = []
        for r in rows:
            src = r.get("vi") or r["en"]
            out.append({"id": r["id"], "vi": f"VI:{src}" if "vi" not in r else src + " (đã sửa)"})
        if self.drop_first and len(self.calls) == 1 and len(out) > 1:
            out = out[1:]
        return "```json\n" + json.dumps(out, ensure_ascii=False) + "\n```"


def test_parse_json_variants():
    assert parse_json('[{"id": 1}]') == [{"id": 1}]
    assert parse_json('Đây:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('blah [{"id": 2, "vi": "x"}] blah') == [{"id": 2, "vi": "x"}]


def test_items_to_map_wrapped_and_dirty():
    data = {"items": [{"id": "3", "vi": "  xin   chào "}, {"id": "x", "vi": "bỏ"}, {"vi": "thiếu id"}]}
    assert items_to_map(data) == {3: "xin chào"}


def test_translate_all_keeps_ids_and_recovers_missing(tmp_path):
    sentences = [{"id": i, "start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"Sentence {i}."} for i in range(1, 8)]
    llm = FakeLLM()
    cfg = {"block_size": 3, "context_sentences": 2, "edit_pass": True, "provider": "fake"}
    rows = translate_all(llm, sentences, {"summary": "test"}, cfg,
                         tmp_path / "cache.json")
    assert [r["id"] for r in rows] == list(range(1, 8))
    assert all(r["vi_draft"] == f"VI:Sentence {r['id']}." for r in rows)
    assert all(r["vi"].endswith("(đã sửa)") for r in rows)
    # khối sau có ngữ cảnh của khối trước
    assert any("EN: Sentence 3." in c for c in llm.calls)
    # chạy lại: dùng bộ nhớ đệm, không gọi thêm
    n = len(llm.calls)
    translate_all(llm, sentences, {"summary": "test"}, cfg,
                  tmp_path / "cache.json")
    assert len(llm.calls) == n


def test_translation_and_edit_use_profile_but_ignore_obsolete_mappings(tmp_path):
    sentences = [{"id": 1, "start": 0, "end": 1, "text": "Hello."}]
    llm = FakeLLM(drop_first=False)
    profile = {"summary": "Video về GPU", "address": {"speaker": "mình", "audience": "các bạn"},
               "glossary": [{"en": "shader", "vi": "shader", "note": "giữ nguyên"}]}
    translate_all(llm, sentences, profile, {"block_size": 10, "edit_pass": True}, tmp_path / "c.json")
    prompt = llm.calls[0]
    assert len(llm.calls) == 2
    assert all("shader" not in p and "THUẬT NGỮ BẮT BUỘC" not in p for p in llm.calls)
    assert "Video về GPU" in prompt
    assert "speaker: mình" in prompt
    assert re.search(
        r'\{"id": 1, "sec": 1(\.0)?, "min_syllables": \d+, "target_syllables": \d+, "max_syllables": \d+, "en": "Hello\."\}',
        prompt,
    )


def test_render_single_pass_parse_json_backticks_and_carry_meta(tmp_path):
    from dub.translate import render

    # Giá trị thay thế chứa "{sentences}" không được bị thay tiếp ở lượt sau
    rendered = render("A={title} | B={sentences}", title="Mẫu {sentences}", sentences="OK")
    assert rendered == "A=Mẫu {sentences} | B=OK"

    # parse_json chịu được dấu ``` nằm bên trong chuỗi JSON
    payload = 'Kết quả:\n```json\n[{"id": 1, "vi": "Dùng ```python``` để chạy"}]\n```'
    assert parse_json(payload) == [{"id": 1, "vi": "Dùng ```python``` để chạy"}]

    # translate_all giữ lại pause_type / pause_after / speaker cho GĐ 6
    sents = [{"id": 1, "start": 0.0, "end": 2.0, "text": "Hello.",
              "pause_after": 1.1, "pause_type": "topic_shift", "speaker": "A"}]
    rows = translate_all(FakeLLM(drop_first=False), sents, {"summary": "t"},
                         {"block_size": 10, "edit_pass": False, "provider": "fake"}, tmp_path / "c.json")
    assert rows[0]["pause_type"] == "topic_shift"
    assert rows[0]["pause_after"] == 1.1
    assert rows[0]["speaker"] == "A"


def test_profile_ignores_unrequested_mapping_from_model(tmp_path):
    from dub.translate import ROOT, run_profile

    class ProfileModel:
        name = "fake"

        def generate(self, prompt):
            return json.dumps({"tone": "thân mật", "glossary": [{"en": "go", "vi": "đi"}]})

    (tmp_path / "sentences.json").write_text('[{"text":"Go."}]', encoding="utf-8")
    run_profile(tmp_path, {}, ROOT, client=ProfileModel())
    profile = json.loads((tmp_path / "profile.json").read_text(encoding="utf-8"))
    assert profile["tone"] == "thân mật" and "glossary" not in profile
