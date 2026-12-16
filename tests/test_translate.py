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
    rows = translate_all(llm, sentences, {"summary": "test"}, [{"en": "API", "vi": "API", "doc_la": ""}], cfg,
                         tmp_path / "cache.json")
    assert [r["id"] for r in rows] == list(range(1, 8))
    assert all(r["vi_draft"] == f"VI:Sentence {r['id']}." for r in rows)
    assert all(r["vi"].endswith("(đã sửa)") for r in rows)
    # khối sau có ngữ cảnh của khối trước
    assert any("EN: Sentence 3." in c for c in llm.calls)
    # chạy lại: dùng bộ nhớ đệm, không gọi thêm
    n = len(llm.calls)
    translate_all(llm, sentences, {"summary": "test"}, [{"en": "API", "vi": "API", "doc_la": ""}], cfg,
                  tmp_path / "cache.json")
    assert len(llm.calls) == n


def test_prompt_contains_glossary_and_profile(tmp_path):
    sentences = [{"id": 1, "start": 0, "end": 1, "text": "Hello."}]
    llm = FakeLLM(drop_first=False)
    profile = {"summary": "Video về GPU", "address": {"speaker": "mình", "audience": "các bạn"},
               "glossary": [{"en": "shader", "vi": "shader", "note": "giữ nguyên"}]}
    translate_all(llm, sentences, profile, [{"en": "GPU", "vi": "GPU", "doc_la": "gi pi diu"}],
                  {"block_size": 10, "edit_pass": False}, tmp_path / "c.json")
    prompt = llm.calls[0]
    assert "GPU → GPU" in prompt and "shader → shader (giữ nguyên)" in prompt
    assert "speaker: mình" in prompt
    assert re.search(r'\{"id": 1, "sec": 1(\.0)?, "max_syllables": \d+, "en": "Hello\."\}', prompt)
