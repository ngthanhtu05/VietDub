"""Hồi quy cho độ trung thực bản dịch và cách đọc lời thuyết minh."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dub import align, cli, prosody, qc, separate, sync, translate, tts, vad, web
from dub.utils import decode_audio, read_json, work_lock, write_json, write_wav


def row(en, vi, **extra):
    return {"id": 1, "start": 0, "end": 4, "en": en, "vi": vi, **extra}


@pytest.mark.parametrize("offset", [-0.125, 0.0, 0.125])
def test_demucs_does_not_copy_input_dc_into_each_stem(tmp_path, monkeypatch, offset):
    import torch

    class Model:
        samplerate = 44100
        sources = ("drums", "vocals", "bass", "other")

        def eval(self):
            pass

    def split(model, mix, device, segment, shifts):
        # Bốn nguồn cộng lại đúng bằng tín hiệu đã chuẩn hóa.
        weights = np.array([0.5, 0.25, 0.125, 0.125], dtype=np.float32)
        return torch.from_numpy(weights[:, None, None] * mix.numpy())

    monkeypatch.setattr("demucs.pretrained.get_model", lambda name: Model())
    monkeypatch.setattr(separate, "_separate", split)
    signal = np.tile([[0.125, 0.25], [-0.125, -0.25]], (1024, 1))
    with work_lock(tmp_path):
        write_wav(tmp_path / "audio.wav", signal + offset, Model.samplerate)
        separate.run(tmp_path, {"device": "cpu"})
    for name, weight in (("vocals.wav", 0.25), ("no_vocals.wav", 0.75)):
        samples = decode_audio(tmp_path / "stems" / name, Model.samplerate, mono=False)
        np.testing.assert_allclose(samples, signal * weight, atol=1 / 32768)


@pytest.mark.parametrize("en,vi,kind", [
    ("It costs 15% less.", "Chi phí giảm 50%.", "number"),
    ("Over 3 million users.", "Hơn 3 tỷ người dùng.", "number"),
    ("Two million tokens.", "2 tỷ token.", "number"),
    ("It takes 250 ms.", "Mất 250 giây.", "unit"),
    ("Needs 4 GB.", "Cần 4 MB.", "unit"),
    ("Don't enable it.", "Hãy bật lên.", "negation"),
    ("This will never work.", "Cách này sẽ chạy.", "negation"),
    ("If it fails, retry.", "Lỗi rồi, thử lại.", "condition"),
    ("This might work.", "Cách này chắc chắn chạy được.", "certainty"),
    ("It usually works.", "Lúc nào cũng chạy.", "certainty"),
    ("Use GPT-4o here.", "Dùng GPT-4 ở đây.", "technical"),
    ("Try Claude 3.5.", "Thử Claude 3.7.", "technical"),
    ("You need Python 3.12.1.", "Bạn cần Python 3.12.2.", "technical"),
    ("Run npm install --save-dev.", "Chạy npm install --save.", "technical"),
    ("Run git pull.", "Chạy git push.", "technical"),
    ("Update config.yaml.", "Sửa config.json.", "technical"),
])
def test_fidelity_warnings(en, vi, kind):
    report = translate.validate_translation([row(en, vi)])
    assert not report["ok"] and report["warning_count"] > 0
    assert any(i["kind"] == kind and i["id"] == 1 and i["reason"] for i in report["fidelity_issues"])


@pytest.mark.parametrize("en,vi", [
    ("Only 1,500 users and 2.5 million tokens.", "Chỉ 1.500 người dùng và 2,5 triệu token."),
    ("15 percent.", "15%."),
    ("It takes 2 seconds.", "Mất 2 giây."),
    ("You might not need 8 GB.", "Bạn có thể chẳng cần 8GB."),
    ("If it fails, retry.", "Nếu lỗi thì thử lại."),
    ("It usually works.", "Thường thì chạy được."),
    ("Not only in May 2025.", "Không chỉ vào tháng 5 năm 2025."),
    ("Try GPT-4o and Claude 3.5.", "Thử GPT-4o và Claude 3.5."),
    ("Use GitHub and Docker.", "Dùng GitHub và Docker."),
])
def test_fidelity_allows_equivalent_localization(en, vi):
    assert translate.validate_translation([row(en, vi)])["fidelity_issues"] == []


def test_manual_delivery_roundtrip_and_incremental_edit(tmp_path):
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 3, "text": "Is that all?"},
                                            {"id": 2, "start": 3, "end": 5, "text": "Exactly."}])
    prompt, reply = translate.export_manual_prompt(tmp_path, cli.ROOT)
    assert "delivery" in prompt.read_text(encoding="utf8")
    write_json(reply, {"source_id": read_json(tmp_path / "manual/source.json")["source"], "sentences": [
        {"id": 1, "vi": "Chỉ thế thôi sao?", "delivery": "rhetorical"},
        {"id": 2, "vi": "Chính xác.", "delivery": "unsupported"}]})
    assert translate.import_manual_reply(tmp_path, cli.ROOT)["ok"]
    rows = read_json(tmp_path / "translated.json")
    assert rows[0]["delivery"] == "rhetorical" and "delivery" not in rows[1]
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 3, "text": "Is that all?"},
                                            {"id": 2, "start": 3, "end": 5, "text": "No."}])
    translate.export_manual_prompt(tmp_path, cli.ROOT)
    write_json(reply, {"source_id": read_json(tmp_path / "manual/source.json")["source"],
                       "sentences": [{"id": 2, "vi": "Không.", "delivery": "calm"}]})
    translate.import_manual_reply(tmp_path, cli.ROOT)
    assert [r["delivery"] for r in read_json(tmp_path / "translated.json")] == ["rhetorical", "calm"]
    assert json.loads(reply.read_text(encoding="utf8"))["sentences"][0]["delivery"] == "rhetorical"


def test_quantity_words_are_not_units_or_decades():
    from dub.fidelity import check
    assert not check("The old ones in the early 70s.", "Những cái cũ hồi đầu những năm 70.")
    assert not check("In May we could try it.", "Tháng 5 mình có thể thử.")
    assert not check("In May it worked.", "Tháng 5 chạy được.")
    assert not check("It takes 70s.", "Mất 70 giây.")


def test_prosody_blends_delivery_with_audio_and_refreshes_cache(tmp_path):
    sr = 16000
    t = np.arange(sr * 4) / sr
    write_wav(tmp_path / "audio.wav", (np.sin(2*np.pi*t*160)*.2).astype(np.float32), sr)
    line = row("Does that help?", "Có tác dụng không?", delivery="rhetorical")
    cfg = {"enabled": True, "max_pitch_semitones": .4, "max_energy_db": .7}
    first = prosody.analyze_video_prosody(tmp_path, [line], cfg)["segments"]["1"]
    assert first["delivery"] == "rhetorical"
    line["delivery"] = "emphatic"
    second = prosody.analyze_video_prosody(tmp_path, [line], cfg)["segments"]["1"]
    assert second["delivery"] == "emphatic"
    assert second["tts_temperature"] != first["tts_temperature"]
    assert 0 < second["target_energy_db"] <= .7 and abs(second["target_pitch_st"]) <= .4
    legacy = prosody.analyze_video_prosody(tmp_path, [line], {**cfg, "contextual": False})
    assert legacy["segments"]["1"]["tts_temperature"] == .75


def test_connected_speech_smooths_levels_but_resets_at_speaker_or_anchor(tmp_path):
    sr = 16000
    tone = np.sin(2*np.pi*160*np.arange(2*sr)/sr).astype(np.float32)
    write_wav(tmp_path / "audio.wav", np.concatenate([tone*.07, tone*.3]), sr)
    a = row("If you read the docs,", "Nếu đọc tài liệu,", end=2, speaker="A")
    b = row("you'll see.", "bạn sẽ thấy.", id=2, start=2, speaker="A")
    def measure(extra):
        data = prosody.analyze_video_prosody(tmp_path, [a, {**b, **extra}])
        x, y = data["segments"].values()
        assert x["delivery"] == "continuation"
        return abs(y["target_energy_db"] - x["target_energy_db"])
    same = measure({})
    assert same < measure({"speaker": "B"})
    assert same < measure({"anchor": True})
    assert same < measure({"delivery": "transition"})


def test_qc_only_credits_real_tail_silence(tmp_path):
    rows = [row("Thank you.", "Cảm ơn."), row("Next.", "Tiếp.", id=2, start=4.4, end=6)]
    tl = [{"id": 1, "start": 0, "duration": 3.1}, {"id": 2, "start": 4.4, "duration": 1.4}]
    def run(spans):
        write_json(tmp_path / "vad.json", {"speech_segments": [{"start": a, "end": b} for a,b in spans]})
        return qc.evaluate_timeline(tl, vad.with_pauses(tmp_path, rows))["segments"][0]
    actual = run([(0, 3.2), (4.4, 6)])
    assert actual["passed"] and actual["raw_excess_silence_ms"] == 900
    assert actual["source_tail_ms"] == 800 and actual["excess_silence_ms"] == 100
    assert not run([])["passed"]
    assert not run([(0, .3), (4.4, 6)])["passed"]
    assert not run([(0, 1.5), (2.3, 4), (4.4, 6)])["passed"]
    assert "source_tail_ms" not in rows[0]


def test_pause_changes_spoken_target_without_increasing_maximum(tmp_path):
    rows = [row("This is a deliberate pause in a long explanation.", "Nghỉ một lát.")]
    write_json(tmp_path / "vad.json", {"speech_segments": [{"start": 0, "end": 1.6},{"start": 2.4, "end": 4}]})
    prepared = vad.with_pauses(tmp_path, rows)
    assert prepared[0]["source_break_ms"] == 800
    assert align.classify(rows, {1:2.8}, 4, {})[0]["action"] == "expand"
    assert align.classify(prepared, {1:2.8}, 4, {})[0]["action"] != "expand"
    _, target, maximum = translate._syllable_plan(rows, 4)[1]
    _, with_pause, pause_maximum = translate._syllable_plan(prepared, 4)[1]
    assert maximum == pause_maximum
    assert with_pause < target


def test_context_pronunciation_distinguishes_vietnamese_words_and_technical_terms(tmp_path):
    from vieneu_utils.phonemize_text import phonemize_text_with_emotions
    write_json(tmp_path / "phonemes.json", {"AI": "ˈeɪ ˈaɪ"})
    engine = tts.VieNeuEngine({"vieneu": {}}, cli.ROOT, tmp_path)
    captured = []
    class Voice:
        def infer_batch(self, texts, batch_size, **kw):
            captured.extend(phonemize_text_with_emotions(t, phoneme_dict=kw["phoneme_dict"]) for t in texts)
            return [np.ones(20, dtype=np.float32)] * len(texts)
    engine.tts = Voice()
    lines = ["Ai dùng AI?", "Ngôn ngữ Go gặp vấn đề gay go.", "Dùng AWS, VS Code, .NET và K8s."]
    engine._infer_batch([tts.normalize_bilingual(s) for s in lines], None)
    assert captured[0].count("ˈeɪ ˈaɪ") == 1
    assert captured[1].count("ɡˈoʊ") == 1 and "ɣˈɔ" in captured[1]
    for ipa in ("ˈeɪ dˈʌbəljuː ˈɛs", "vˈiː ˈɛs kˈoʊd", "dˈɑːt nˈɛt", "kˈeɪ ˈeɪt ˈɛs"):
        assert ipa in captured[2]


def test_context_preview_respects_uppercase_and_project_ipa(tmp_path):
    write_json(tmp_path / "translated.json", [row("Who?", "Ai biết?"),
               row("Use AI.", "Dùng AI.", id=2), row("AWS", "Dùng AWS.", id=3)])
    assert tts.affected_ipa_ids(tmp_path, cli.ROOT, {}, {"AI":"ˈɛ ˈaɪ"}) == [2]
    assert tts.affected_ipa_ids(tmp_path, cli.ROOT, {}, {"AWS":"ˈɛ wˈɪ zˈiː"}) == [3]


def test_editor_separates_meaning_from_qc_and_edits_delivery(tmp_path):
    w = tmp_path / "work/demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    line = row("Down 15%.", "Chi phí giảm 15%.")
    write_json(w / "translated.json", [line])
    write_json(w / "shortened.json", {"1": {"vi": "Giảm 50%.", "src": tts.text_hash(line["vi"])}})
    write_json(w / "timeline.json", [])
    write_json(w / "qc_report.json", {"segments": [{"id": 1, "passed": True, "source_tail_ms": 240}]})
    client = TestClient(web.create_app(config_path=cfg, root=tmp_path))
    url = "/api/project/demo"
    before = client.get(url).json()["rows"][0]
    assert before["passed"] and before["source_tail_ms"] == 240
    assert before["fidelity_issues"][0]["kind"] == "number"
    assert client.post(url + "/sentences", json={"deliveries":{"1":"unknown"}}).status_code == 400
    assert client.post(url + "/sentences", json={"deliveries":{"1":"calm"}}).json()["changed"] == 1
    after = client.get(url).json()["rows"][0]
    assert after["delivery"] == "calm" and after["spoken_vi"] == "Giảm 50%."
    assert after["edited"] and after["passed"] is None
    updates = {"updates":{"1":"Giảm 15%."}, "deliveries":{"1":""}}
    assert client.post(url + "/sentences", json=updates).json()["changed"] == 1
    fixed = client.get(url).json()["rows"][0]
    assert not fixed["fidelity_issues"] and not fixed["delivery"]


def test_partial_edit_can_update_delivery_without_touching_spoken_text(tmp_path):
    write_json(tmp_path / "translated.json", [row("One.", "Một.")])
    out = translate.apply_partial_reply(tmp_path, cli.ROOT, '[{"id":1,"vi":"Một.","delivery":"calm"}]')
    assert out["updated"] == 1
    assert read_json(tmp_path / "translated.json")[0]["delivery"] == "calm"


@pytest.mark.parametrize("en,vi", [
    ("1,234,567 tokens.", "1,234,567 token."),
    ("1,234.50 dollars.", "1.234,50 USD."),
    ("We have 1.2 million users.", "Có 1.200.000 người dùng."),
    ("It needs 1,000 MB.", "Cần 1.000 MB."),
    ("Run git pull.", "Chạy git pull."),
])
def test_fidelity_preserves_numeric_groups(en, vi):
    from dub.fidelity import check
    assert not check(en, vi)


def test_specific_commands_and_quantity_changes_are_not_silent():
    from dub.fidelity import check
    assert check("A million downloads.", "Một tỷ lượt tải.")
    assert check("Use the command `uv sync --locked`.", "Chạy pip sync --locked.")
    assert check("Use v2.4.", "Dùng v2.5.")


def test_qc_report_keeps_content_warnings_separate_and_does_not_double_credit_the_pause():
    rows = [row("Save 15%.", "Tiết kiệm 50%.", source_tail_ms=300),
            row("Next.", "Tiếp.", id=2, start=4, end=6)]
    tl = [{"id": 1, "start": 0, "duration": 3.1}, {"id": 2, "start": 4, "duration": 1.4}]
    report = qc.evaluate_timeline(tl, rows)
    assert report["segments"][0]["excess_silence_ms"] == 600
    assert report["fidelity_issues"][0]["id"] == 1
    tl[0]["duration"] = 3.9
    report = qc.evaluate_timeline(tl, rows)
    assert report["passed"] == 2
    assert "15%" in qc.format_qc_summary(report)


def test_early_next_sentence_limits_silence_credit_to_actual_intersection():
    rows = [row("Thanks.", "Cảm ơn.", source_tail_ms=600),
            row("Next.", "Tiếp.", id=2, start=4, end=6)]
    tl = [{"id": 1, "start": 0, "duration": 2.2}, {"id": 2, "start": 3.3, "duration": 1.4}]
    seg = qc.evaluate_timeline(tl, rows)["segments"][0]
    assert seg["excess_silence_ms"] == seg["raw_excess_silence_ms"] > 0
    tl[1]["start"] = 3.8
    seg = qc.evaluate_timeline(tl, rows)["segments"][0]
    assert seg["excess_silence_ms"] == 1200


def test_audit_uses_actual_context_without_counting_vietnamese_ai(tmp_path):
    write_json(tmp_path / "translated.json", [row("AI", "Ai dùng AI gặp chuyện gay go."),
                                            row("Go", "Ngôn ngữ Go.", id=2)])
    write_json(tmp_path / "phonemes.json", {"AI":"ˈeɪ ˈaɪ"})
    report = tts.audit_terms(tmp_path, cli.ROOT, {})
    items = {x["term"]:x for x in report["items"]}
    assert items["AI"]["count"] == 1
    assert items["Go"]["count"] == 1 and "bị Việt hóa" not in items["Go"]["flags"]


def test_manual_reimport_preserves_voice_direction_if_reply_has_no_label(tmp_path):
    write_json(tmp_path / "sentences.json", [{"id": 1,"start": 0,"end": 4,"text": "Example."}])
    write_json(tmp_path / "translated.json", [row("Example.", "Ví dụ.", delivery="explain")])
    write_json(tmp_path / "manual/reply.txt", {"source_id": sync.digest(read_json(tmp_path / "sentences.json")),
                                               "sentences": [{"id": 1, "vi": "Ví dụ."}]})
    translate.import_manual_reply(tmp_path, cli.ROOT)
    assert read_json(tmp_path / "translated.json")[0]["delivery"] == "explain"


def test_model_variants_and_case_sensitive_switches():
    from dub.fidelity import check
    assert check("Use Gemini 2.5 Flash.", "Dùng Gemini 2.5 Pro.")
    assert check("Launch with --dry-run.", "Chạy với --DRY-RUN.")
    assert not check("Use Gemini 2.5 Flash.", "Dùng Gemini 2.5 Flash.")


def test_pause_evidence_in_stage_inputs(tmp_path):
    from types import SimpleNamespace
    write_json(tmp_path / "vad.json", {"speech_segments": []})
    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace())
    stages = cli.build_stages("example", tmp_path, cfg)
    for stage in stages:
        if stage.name in ("tts", "align"):
            assert tmp_path / "vad.json" in stage.inputs
