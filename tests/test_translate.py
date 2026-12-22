import json

from dub import cli, translate
from dub.utils import read_json, write_json


def test_parse_manual_replies_wrapped_and_dirty():
    data = {"items": [{"id": "3", "vi": "  xin   chào "}, {"id": "x", "vi": "bỏ"}, {"vi": "thiếu id"}]}
    assert translate.parse_manual_replies(json.dumps(data)) == {3: "xin chào"}


def test_render_single_pass_and_manual_reply_preserves_metadata(tmp_path):
    from dub.translate import render

    # Giá trị thay thế chứa "{sentences}" không được bị thay tiếp ở lượt sau
    rendered = render("A={title} | B={sentences}", title="Mẫu {sentences}", sentences="OK")
    assert rendered == "A=Mẫu {sentences} | B=OK"

    sents = [{"id": 1, "start": 0.0, "end": 2.0, "text": "Hello.",
              "pause_after": 1.1, "pause_type": "topic_shift", "speaker": "A"}]
    write_json(tmp_path / "sentences.json", sents)
    reply = tmp_path / "reply.txt"
    reply.write_text('Dịch xong.\n```json\n[{"id": 1, "vi": "Xin chào."}]\n```', encoding="utf-8")
    assert translate.import_manual_reply(tmp_path, cli.ROOT, reply_path=reply, confirm_legacy=lambda *_: True)["ok"]
    rows = read_json(tmp_path / "translated.json")
    assert rows[0]["pause_type"] == "topic_shift"
    assert rows[0]["pause_after"] == 1.1
    assert rows[0]["speaker"] == "A"
