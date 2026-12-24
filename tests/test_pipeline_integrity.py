"""Hồi quy cho thời lượng, lọc ASR, cache và đồng bộ bản dịch."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dub import align, asr, cli, mix, segment, source_review, sync, translate, tts, web
from dub.utils import read_json, write_json, write_wav


def test_prompt_and_import_respect_spill_and_smart_pause(tmp_path):
    sentences = [
        {"id": 1, "start": 0, "end": 2, "text": "It works."},
        {"id": 2, "start": 2.5, "end": 2.64, "text": "We'll see you next time."},
    ]
    write_json(tmp_path / "sentences.json", sentences)
    write_json(tmp_path / "meta.json", {"duration": 24})
    ac = {"max_spill": 0.3, "smart_pause": True, "min_gap": 0.18,
          "syllables_per_second": 5, "shorten_target_speed": 1}
    prompt, reply = translate.export_manual_prompt(tmp_path, cli.ROOT, ac)
    lines = [json.loads(line) for line in prompt.read_text(encoding="utf8").splitlines()
             if line.startswith('{"id":')]
    assert [s["max_syllables"] for s in lines] == [11, 2]
    assert lines[1]["min_syllables"] <= lines[1]["target_syllables"] <= 2
    write_json(reply, {"source_id": sync.digest(sentences), "sentences": [
        {"id": 1, "vi": "Nó chạy."}, {"id": 2, "vi": "Hẹn gặp lần sau!"}]})
    res = translate.import_manual_reply(tmp_path, cli.ROOT, align_cfg=ac)
    assert res["length_fix"]["long"] == [2]
    assert res["over_budget"][0]["max_syllables"] == 2


def test_preflight_uses_only_matching_voice_history_and_respects_fixed_rate(tmp_path):
    old = tmp_path / "old" / "tts"
    write_json(old / "rate.json", {"voice": "A", "mode": "v3turbo", "rate": 5.1, "samples": 32})
    write_json(tmp_path / "other" / "tts" / "rate.json",
               {"voice": "B", "mode": "v3turbo", "rate": 3.8, "samples": 45})
    cfg = {"align": {}, "tts": {"vieneu": {"voice": "A"}}}
    assert cli.translation_timing(tmp_path / "new", cfg)["syllables_per_second"] == 5.1
    cfg["align"]["syllables_per_second"] = 4.0
    assert cli.translation_timing(tmp_path / "new", cfg)["syllables_per_second"] == 4.0


def test_suspect_tail_quarantined_but_normal_repetition_kept(tmp_path):
    def part(start, end, text, collapsed=False):
        parts = text.split()
        step = (end - start) / len(parts)
        words = [{"word": " " + token, "start": start if collapsed else start + i * step,
                  "end": end if i == len(parts)-1 else start if collapsed else start + (i+1)*step,
                  "p": 0.96} for i, token in enumerate(parts)]
        return {"start": start, "end": end, "words": words, "text": text}
    segs = [part(0, 1, "Good morning."), part(1, 2, "Good morning."),
            part(2, 3, "Thanks everyone."), part(3, 3.178, "We'll see you next time.", True),
            part(3.36, 3.5, "We'll see you next time.", True)]
    write_json(tmp_path / "asr.json", {"model": "large-v3-turbo", "segments": segs})
    write_json(tmp_path / "vad.json", {"speech_segments": [{"start": 0, "end": 3.178}]})
    segment.run(tmp_path, {})
    assert [s["text"] for s in read_json(tmp_path / "sentences.json")] == [
        "Good morning.", "Good morning.", "Thanks everyone."]
    assert len(read_json(tmp_path / "asr.json")["segments"]) == 5
    assert len(read_json(tmp_path / "asr_review.json")["quarantined"]) == 2
    segment.run(tmp_path, {"review_asr": False})
    assert len(read_json(tmp_path / "sentences.json")) == 5


def test_ipa_cache_is_scoped_to_words_phrases_and_aliases(tmp_path):
    def keys(ipa):
        write_json(tmp_path / "phonemes.json", ipa)
        synth = tts.Synth({"vieneu": {}}, tmp_path, tmp_path)
        return [synth._key(synth.normalize(t), 1.0)
                for t in ["Carbon!", "Carbonate", "Không thay đổi.", "DeepMind", "Deep Mind."]]
    old = keys({"Carbon": "kˈɑːbən", "DeepMind": "dˈiːp mˈaɪnd"})
    new = keys({"Carbon": "kˈɪbən", "DeepMind": "dˈɛp mˈaɪnd"})
    assert [a != b for a, b in zip(old, new)] == [True, False, False, True, True]
    assert keys({})[1:3] == new[1:3]


def test_cached_wave_is_checked_after_interrupted_whisper(tmp_path, monkeypatch):
    cfg = {"qc": {"whisper": True, "duration_check": False, "retries": 0}}
    synth = tts.Synth(cfg, tmp_path, tmp_path)
    job = {"id": 1, "text": "Xin chào các bạn"}
    path = tmp_path / "tts" / "0001.wav"
    path.parent.mkdir()
    write_wav(path, np.ones(48000, dtype=np.float32)*0.1, 48000)
    write_json(path.parent / "index.json", {"1": {"key": synth._key(job["text"], 1.0),
               "text": job["text"], "duration": 1, "syllables": 4}})
    stamp = path.stat().st_mtime_ns
    monkeypatch.setattr(synth.listener, "load", lambda: None)
    monkeypatch.setattr(synth.listener, "transcribe", lambda path: "Xin chào các bạn")
    assert synth.ensure([job])["1"]["cer"] == 0
    assert path.stat().st_mtime_ns == stamp
    monkeypatch.setattr(synth.listener, "transcribe", lambda path: pytest.fail("QC chạy lại"))
    assert synth.ensure([job])["1"]["cer"] == 0


def test_manual_reconcile_preserves_good_lines_and_only_requests_changed_ones(tmp_path):
    old = [{"id": 1, "start": 0, "end": 2, "en": "A.", "vi": "Câu một đã sửa."},
           {"id": 2, "start": 2, "end": 4, "en": "B.", "vi": "Câu hai đã sửa."}]
    write_json(tmp_path / "translated.json", old)
    new = [{"id": 1, "start": 0, "end": 1.8, "text": "A."},
           {"id": 2, "start": 1.8, "end": 2, "text": "Added."},
           {"id": 3, "start": 2, "end": 4, "text": "B."}]
    write_json(tmp_path / "sentences.json", new)
    with pytest.raises(ValueError, match="missing.txt"):
        translate.sync_manual(tmp_path, cli.ROOT)
    assert read_json(tmp_path / "translated.json") == old
    prompt = (tmp_path / "manual" / "missing.txt").read_text(encoding="utf8")
    assert "Added." in prompt and '"en": "B."' not in prompt
    write_json(tmp_path / "manual" / "reply.txt", {"source_id": sync.digest(new),
                                                   "sentences": [{"id": 2, "vi": "Mới."}]})
    result = translate.import_manual_reply(tmp_path, cli.ROOT)
    assert result["ok"]
    rows = read_json(tmp_path / "translated.json")
    assert [r["vi"] for r in rows] == ["Câu một đã sửa.", "Mới.", "Câu hai đã sửa."]
    assert rows[0]["end"] == 1.8
    assert read_json(tmp_path / "translated.prev.json") == old


def test_mix_rejects_missing_or_outdated_rows_before_touching_output(tmp_path):
    write_json(tmp_path / "meta.json", {"duration": 5})
    write_json(tmp_path / "translated.json", [{"id": 1, "start": 0, "end": 2, "en": "A", "vi": "Một"}])
    write_json(tmp_path / "timeline.json", [])
    with pytest.raises(ValueError, match="timeline"):
        mix.run(tmp_path, {}, "thuyet_minh")
    assert not (tmp_path / "vi_voice.wav").exists()


def test_web_stale_audio_and_qc_are_not_current_after_edit(tmp_path):
    w = tmp_path / "work" / "abc123"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    old = [{"id": 1, "start": 0, "end": 2, "en": "One.", "vi": "Một."}]
    write_json(w / "translated.json", old)
    client = TestClient(web.create_app(config_path=cfg, root=tmp_path))
    url = "/api/project/abc123"
    assert client.get(url).json()["rows"][0]["passed"] is None
    write_json(w / "timeline.json", [{"id": 1, "file": "tts/0001.wav", "start": 0, "duration": 1}])
    write_json(w / "qc_report.json", {"pass_rate": 100, "segments": [{"id": 1, "passed": True}]})
    (w / "tts").mkdir()
    (w / "tts" / "0001.wav").write_bytes(b"old")
    (w / "out").mkdir()
    (w / "out" / "dubbed.mp4").write_bytes(b"old")
    assert client.post(url + "/sentences", json={"updates":{"1":"Số một."}}).is_success
    info = client.get(url).json()
    assert info["rows"][0]["passed"] is None and not info["rows"][0]["play_file"]
    assert not info["flags"]["has_dubbed"] and info["qc"] is None
    assert (w / "out" / "dubbed.mp4").read_bytes() == b"old"
    assert client.post(url + "/sentences", json={"updates":{}}).is_success
    assert read_json(w / "translated.prev.json") == old
    assert "Số một." in (w / "out" / "vi_nhap.srt").read_text(encoding="utf8")


def test_asr_retries_dense_segment_without_replacing_raw_words(tmp_path, monkeypatch):
    write_json(tmp_path / "meta.json", {"duration": 6.0})
    write_wav(tmp_path / "audio.wav", np.zeros(96000, dtype=np.float32), 16000)
    def fake_transcribe(model, audio, cfg, initial_prompt=None):
        if audio.name == "audio.wav":
            words = [{"start": 3, "end": 3.01, "word": " " + word, "p": .1} for word in ["These", "are", "bogus", "words."]]
            return {"duration": 6, "segments": [{"start": 3, "end": 3.01, "words": words, "text": "These are bogus words."}]}
        assert not cfg["condition_on_previous_text"] and initial_prompt is None
        return {"segments": [{"start": 0.1, "end": .6, "text": "Hello.",
                             "words": [{"start": .1, "end": .6, "word": " Hello.", "p": .95}]}]}
    monkeypatch.setattr(asr, "load_whisper", lambda *a: object())
    monkeypatch.setattr(asr, "_transcribe", fake_transcribe)
    asr.run(tmp_path, {"vad": {"enabled": False}})
    segment.run(tmp_path, {})
    assert read_json(tmp_path / "asr.json")["segments"][0]["text"] == "These are bogus words."
    kept = read_json(tmp_path / "sentences.json")[0]
    assert kept["text"] == "Hello." and 2 <= kept["start"] < kept["end"] <= 4


def test_recover_words_within_one_filtered_segment(tmp_path, monkeypatch):
    path = tmp_path / "stems/vocals.wav"
    audio = np.zeros(20 * 16000, dtype=np.float32)
    audio[5*16000:9*16000] = np.tile([.1, -.1], 2 * 16000)
    write_wav(path, audio, 16000)
    raw = [{"start": 1, "end": 2, "word": " First."}, {"start": 18, "end": 19, "word": " Last."}]
    result = {"duration": 20, "language": "en", "segments": [{"start": 1, "end": 19, "words": raw}]}

    def transcribe(model, clip, cfg, initial_prompt=None):
        assert not cfg["vad_filter"] and not cfg["condition_on_previous_text"] and initial_prompt is None
        words = [{"start": i + .55, "end": i + 1.05, "word": " " + text, "p": .93}
                 for i, text in enumerate(["We", "heard", "you."])]
        words[1]["p"] = .4
        return {"segments": [{"words": words}]}

    monkeypatch.setattr(asr, "_transcribe", transcribe)
    asr._retry_suspects(None, path, {}, result, [])
    assert result["segments"][0]["words"] == raw and len(raw) == 2
    write_json(tmp_path / "asr.json", result)
    segment.run(tmp_path, {})
    rows = read_json(tmp_path / "sentences.json")
    assert [r["text"] for r in rows] == ["First.", "We heard you.", "Last."]
    assert rows[1]["start"] == 5.0 and rows[1]["end"] == 7.5
    review = segment.review_source(tmp_path)
    assert review["warnings"][0]["source_ids"] == [2]
    assert review["uncertain_terms"] == [{"term": "heard", "start": 6, "p": .4}]
    assert source_review._split_points(tmp_path, rows)[2][1] == ("We", "heard you.", 5.5, 6.0)
    assert segment._review_words(result, [], False)[0] == raw


def test_repeated_phrase_in_a_gap_is_not_added_as_speech():
    words = [{"word": t, "start": i, "end": i + .5, "p": .99}
             for i, t in enumerate(["Thank", "you", "for", "watching."] * 3)]
    assert not asr._reliable_gap(words, 0, 12)
    assert asr._reliable_gap(words[:4], 0, 4)
    sentence = ["They", "have", "really", "really", "really", "long", "trunks", "and", "they", "look", "so", "cool"]
    for word, token in zip(words, sentence, strict=True):
        word["word"] = token
    assert asr._reliable_gap(words, 0, 12)


def test_gap_scan_is_bounded_and_ignores_constant_offset(tmp_path):
    path = tmp_path / "vocals.wav"
    write_wav(path, np.full(80 * 16000, .1, dtype=np.float32), 16000)
    result = {"duration": 80, "segments": []}
    assert not asr._gap_windows(path, result)
    write_wav(path, np.tile([.1, -.1], 40 * 16000), 16000)
    windows = sorted(asr._gap_windows(path, result), key=lambda item: item[1])
    assert len(windows) > 1
    end = 0
    for _, a, b in windows:
        assert end <= a < b <= 80 and b - a <= 27
        end = b


@pytest.mark.parametrize("problem", ["weak", "repeat", "overlap", "outside", "error"])
def test_untrusted_gap_is_only_a_review_warning(tmp_path, monkeypatch, problem):
    def probe(*args):
        words = [{"word": " " + t, "start": 4 + i, "end": 4.5 + i, "p": .9}
                 for i, t in enumerate(["Look", "over", "there!"])]
        if problem == "error":
            raise RuntimeError("Lỗi thử lại")
        if problem == "weak":
            words[1]["p"] = 0
        if problem == "repeat":
            words[2]["word"] = " look."
        if problem == "overlap":
            words[1]["start"] = 4.2
        if problem == "outside":
            words[2]["end"] = 12
        return words

    def windows(*args):
        return [(55, 2, 9), (40, 15, 21)]

    result = {"segments": []}
    path = tmp_path / "vocals.wav"
    monkeypatch.setattr(asr, "_gap_windows", windows)
    monkeypatch.setattr(asr, "_retry_clip", probe)
    asr._retry_suspects(None, path, {"review_retries": 0}, result, [])
    asr._retry_suspects(None, path, {"vad_filter": False}, result, [])
    asr._retry_suspects(None, tmp_path / "audio.wav", {}, result, [])
    assert "gap_reviews" not in result
    asr._retry_suspects(None, path, {"review_retries": 1}, result, [])
    assert result["gap_reviews"] == [{"start": 2, "end": 9, "words": []}]
    words, report = segment._review_words(result, [], True)
    assert not words and report["warnings"][0]["start"] == 2


def test_human_captions_untouched_by_review(tmp_path):
    words = [{"start": 0, "end": 0.01, "word": " " + word} for word in ["One", "two", "three."]]
    write_json(tmp_path / "asr.json", {"model": "human_subtitles", "segments": [
        {"start": 0, "end": .01, "text": "One two three.", "words": words}]})
    segment.run(tmp_path, {})
    assert read_json(tmp_path / "asr_review.json")["quarantined"] == []
    assert read_json(tmp_path / "sentences.json")[0]["text"] == "One two three."


def test_legacy_cache_can_be_reused_after_ipa_change(tmp_path, monkeypatch):
    import hashlib

    cfg = {"qc": {"whisper": False, "duration_check": False}}
    write_json(tmp_path / "phonemes.json", {"Carbon": "kˈɑːbən"})
    original = tts.Synth(cfg, tmp_path, tmp_path)
    text = "Một câu không có từ này."
    key = hashlib.sha256(f"{original.engine.signature()}|{text}|1.000".encode()).hexdigest()[:16]
    write_json(tmp_path / "tts/index.json", {"1": {"text": text, "duration": 1, "syllables": 6, "key": key}})
    write_json(tmp_path / "translated.json", [{"id":1, "start":0, "end":1, "en":"Line.", "vi":text}])
    write_wav(tmp_path / "tts/0001.wav", np.ones(48000, dtype=np.float32) * .1, 48000)
    translate.apply_partial_reply(tmp_path, tmp_path, '{"phonemes": {"Carbon": "kˈɪbən"}}')
    synth = tts.Synth(cfg, tmp_path, tmp_path)
    monkeypatch.setattr(synth, "_gen", lambda *a, **kw: pytest.fail("Reread unchanged line"))
    assert synth.ensure([{"id": 1, "text": text}])["1"]["duration"] == 1


def test_web_ipa_preview_does_not_modify_project(tmp_path):
    w = tmp_path / "work" / "demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    write_json(w / "translated.json", [{"id":1, "vi":"Dùng Carbon."}, {"id":2, "vi":"Carbonate."}])
    client = TestClient(web.create_app(config_path=cfg, root=tmp_path))
    result = client.post("/api/project/demo/phonemes", json={
        "preview": True, "phonemes": {"Carbon":"kˈɑːbən"}})
    assert result.json()["affected_ids"] == [1]
    assert not (w / "phonemes.json").exists()


def test_pipeline_does_not_skip_manual_sync_when_translated_exists(tmp_path, monkeypatch):
    work = tmp_path / "sample"
    write_json(work / "sentences.json", [{"id": 1, "text": "New.", "start": 0, "end": 2}])
    write_json(work / "translated.json", [{"id": 1, "en": "Old.", "vi": "Cũ.", "start": 0, "end": 2}])
    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace())
    args = SimpleNamespace(source="sample", verbose=False, redo=[], redo_from=None, until="translate")
    stages = cli.build_stages("sample", work, cfg)
    monkeypatch.setattr(cli, "build_stages", lambda *a: [s for s in stages if s.name == "translate"])
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    assert cli._run_pipeline_locked(args, cfg, tmp_path, work) == 1
    assert (work / "manual/missing.txt").is_file()
    assert read_json(work / "translated.json")[0]["vi"] == "Cũ."


def test_old_reply_not_reused_after_source_edit(tmp_path):
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "Old."}])
    _prompt, reply = translate.export_manual_prompt(tmp_path, cli.ROOT)
    write_json(reply, [{"id": 1, "vi": "Cũ."}])
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "New."}])
    with pytest.raises(ValueError, match="prompt"):
        translate.import_manual_reply(tmp_path, cli.ROOT)
    assert not (tmp_path / "translated.json").exists()


def test_auto_remap_preserves_edits_on_timing_change_or_removal(tmp_path):
    old = [{"id": 1, "start": 0, "end": 2, "en": "Oops.", "vi": "Lỗi."},
           {"id": 2, "start": 2, "end": 4, "en": "B.", "vi": "Sửa tay."}]
    write_json(tmp_path / "translated.json", old)
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 2.1, "end": 4, "text": "B."}])
    translate.sync_manual(tmp_path, cli.ROOT)
    rows = read_json(tmp_path / "translated.json")
    assert len(rows) == 1 and rows[0]["vi"] == "Sửa tay." and rows[0]["start"] == 2.1
    assert read_json(tmp_path / "translated.prev.json") == old


def test_web_can_correct_transcript_and_prepare_incremental_prompt(tmp_path):
    w = tmp_path / "work" / "demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    write_json(w / "sentences.json", [{"id": 1, "start": 0, "end": 2, "text": "Cloud."},
                                      {"id": 2, "start": 2, "end": 4, "text": "Hi."}])
    write_json(w / "translated.json", [{"id": 1, "start": 0, "end": 2, "en": "Cloud.", "vi": "Mây."},
                                       {"id": 2, "start": 2, "end": 4, "en": "Hi.", "vi": "Chào."}])
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts/manual_translate.txt").write_text("{sentences}", encoding="utf8")
    client = TestClient(web.create_app(config_path=cfg, root=tmp_path))
    url = "/api/project/demo"
    res = client.post(url + "/source", json={"updates":{"1":"Claude."}})
    assert res.is_success
    data = client.get(url).json()
    assert data["pending_ids"] == [1]
    assert "Claude." in data["prompt_text"] and "Hi." not in data["prompt_text"]
    assert read_json(w / "sentences.prev.json")[0]["text"] == "Cloud."
    raw = json.dumps({"source_id": data["source_revision"], "sentences": [{"id": 1, "vi": "Claude."}]})
    response = client.post(url + "/import-reply", json={"reply_text": raw})
    assert response.is_success and response.json()["ok"], response.text
    assert (w / "manual/partial_reply.txt").read_text(encoding="utf8") == raw
    assert [s["vi"] for s in read_json(w / "manual/reply.txt")["sentences"]] == ["Claude.", "Chào."]
    assert [x["vi"] for x in read_json(w / "translated.json")] == ["Claude.", "Chào."]
    data = client.get(url).json()
    assert "Claude." in data["prompt_text"] and "Hi." in data["prompt_text"]
    assert not any(r["edited"] for r in data["rows"])


def test_ipa_syllables_and_numbers_used_for_length_and_synthesis(tmp_path):
    synth = tts.Synth({"vieneu": {}}, cli.ROOT, tmp_path)
    assert synth._syllables(synth.normalize("2 JWT")) == 6  # hai + J + double-u + T
    assert synth._syllables(synth.normalize("CRUD")) == 1
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 1, "text": "Two JWT."}])
    write_json(tmp_path / "manual/reply.txt", {"source_id": sync.digest(read_json(tmp_path / "sentences.json")),
                                               "sentences": [{"id": 1, "vi": "2 JWT"}]})
    res = translate.import_manual_reply(tmp_path, cli.ROOT,
                                        align_cfg={"syllables_per_second": 4.7, "max_spill": 0})
    assert res["length_fix"]["long"] == [1]


def test_cached_mix_rejects_stale_legacy_audio_even_with_same_ids(tmp_path):
    row = {"id": 1, "start": 0, "end": 1, "en": "Hi.", "vi": "Lời mới."}
    write_json(tmp_path / "meta.json", {"duration": 1.0})
    write_json(tmp_path / "translated.json", [row])
    write_json(tmp_path / "tts/index.json", {"1": {"text": "Lời cũ.", "key": "abc"}})
    write_json(tmp_path / "timeline.json", [{"id": 1, "start": 0, "orig_start": 0, "orig_end": 1,
                                                  "duration": .8, "file": "tts/0001.wav"}])
    write_wav(tmp_path / "tts/0001.wav", np.ones(38400, dtype=np.float32)*.1, 48000)
    with pytest.raises(ValueError, match="TTS"):
        mix.run(tmp_path, {}, "thuyet_minh")
    assert not (tmp_path / "vi_voice.wav").is_file()


def test_library_flags_mismatched_transcript_and_ignores_unused_ipa(tmp_path):
    w = tmp_path / "work/demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text("work_dir: work", encoding="utf8")
    row = {"id": 1, "start": 0, "end": 1, "en": "Hi.", "vi": "Chào."}
    write_json(w / "meta.json", {"duration": 1})
    write_json(w / "translated.json", [row])
    write_json(w / "timeline.json", [])
    write_json(w / "qc_report.json", {"pass_rate": 100})
    (w / "out").mkdir()
    (w / "out/dubbed.mp4").write_bytes(b"old")
    client = TestClient(web.create_app(config_path=cfg, root=tmp_path))
    data = client.post("/api/project/demo/phonemes", json={"phonemes": {"Carbon": "kˈɑːbən"}})
    assert data.json()["affected_ids"] == []
    assert web.list_projects(w.parent)[0]["has_dubbed"]
    write_json(w / "sentences.json", [{"id": 1, "start": 0, "end": 1, "text": "Bye."}])
    project = web.list_projects(w.parent)[0]
    assert project["needs_export"] and not project["has_dubbed"] and project["qc_pass_rate"] is None


def test_timeline_rejects_changes_to_effective_speech(tmp_path):
    row = {"id": 1, "start": 0, "end": 1, "en": "Hi.", "vi": "Chào."}
    line = {"id": 1, "start": 0, "orig_start": 0, "orig_end": 1, "file": "tts/0001.wav", "duration": .8,
            "row_digest": sync.digest(row), "spoken_digest": sync.digest(row["vi"]), "tts_key": "k"}
    write_json(tmp_path / "tts/index.json", {"1": {"text": "Chào.", "key": "k"}})
    write_wav(tmp_path / line["file"], np.ones(38400, dtype=np.float32) * .1, 48000)
    sync.validate_timeline(tmp_path, [row], [line], 1)
    write_json(tmp_path / "shortened.json", {"1": {"src": tts.text_hash(row["vi"]), "vi": "Xin chào."}})
    with pytest.raises(ValueError):
        sync.validate_timeline(tmp_path, [row], [line], 1)


def test_old_allcaps_must_match_exact_legacy_normalization(tmp_path):
    row = {"id": 1, "start": 0, "end": 1, "en": "File.", "vi": "Mở AGENTS chấm md."}
    line = {"id": 1, "start": 0, "orig_start": 0, "orig_end": 1, "file": "tts/0001.wav", "duration": .8}
    write_wav(tmp_path / line["file"], np.ones(38400, dtype=np.float32) * .1, 48000)
    path = tmp_path / "tts/index.json"
    write_json(path, {"1": {"text": row["vi"]}})
    sync.validate_timeline(tmp_path, [row], [line], 1)
    for invalid in ({"text": "Mở Agents chấm md."}, {"text": row["vi"], "qc_key": "modern"}):
        write_json(path, {"1": invalid})
        with pytest.raises(ValueError, match="TTS"):
            sync.validate_timeline(tmp_path, [row], [line], 1)


def test_smart_pause_budget_is_stable_when_translation_changes_punctuation():
    cfg = {"smart_pause": True, "min_gap": 0.18, "max_spill": 0.3,
           "syllables_per_second": 5, "shorten_target_speed": 1.05}
    source = [{"id": 1, "start": 0, "end": 3.96, "text": "Twenty minutes."}]
    translated = [{"id": 1, "start": 0, "end": 3.96, "en": "Twenty minutes.", "vi": "Hai mươi phút,"}]
    assert align.windows(source, 4.46, .18, cfg) == align.windows(translated, 4.46, .18, cfg)
    assert align.windows(source, 4.46, .18, {"max_spill": 1}) == align.windows(source, 4.46, .18)


def test_changed_slots_discard_only_their_obsolete_spoken_variants(tmp_path):
    old = [{"id": 1, "start": 0, "end": 2, "en": "Hello.", "vi": "Xin chào."},
           {"id": 2, "start": 2, "end": 4, "en": "Bye.", "vi": "Tạm biệt."}]
    write_json(tmp_path / "translated.json", old)
    write_json(tmp_path / "shortened.json",
               {str(r["id"]): {"src": tts.text_hash(r["vi"]), "vi": "Chào."} for r in old})
    translate.save_rows(tmp_path, [{**old[0], "end": 1}, old[1]])
    assert list(read_json(tmp_path / "shortened.json")) == ["2"]


def test_legacy_prompt_refresh_does_not_reject_current_reply(tmp_path):
    write_json(tmp_path / "sentences.json", [{"id": 1, "start": 0, "end": 1, "text": "Hello."}])
    write_json(tmp_path / "translated.json", [{"id": 1, "start": 0, "end": 1, "en": "Hello.", "vi": "Xin chào."}])
    write_json(tmp_path / "manual/reply.txt", [{"id": 1, "vi": "Xin chào."}])
    translate.export_manual_prompt(tmp_path, cli.ROOT)
    assert translate.import_manual_reply(tmp_path, cli.ROOT)["ok"]


def test_pending_ipa_change_invalidates_export_and_qc_prompt(tmp_path):
    row = {"id": 1, "start": 0, "end": 1, "en": "Carbon.", "vi": "Carbon."}
    line = {"id": 1, "start": 0, "orig_start": 0, "orig_end": 1, "file": "tts/0001.wav", "duration": .8,
            "row_digest": sync.digest(row), "spoken_digest": sync.digest(row["vi"]), "tts_key": "k"}
    write_json(tmp_path / "translated.json", [row])
    write_json(tmp_path / "tts/index.json", {"1": {"text": "Carbon.", "key": "k", "duration": .8}})
    (tmp_path / line["file"]).write_bytes(b"old")
    write_json(tmp_path / "timeline.json", [line])
    write_json(tmp_path / "phonemes.json", {"Carbon": "kˈɑːbən"})
    sync.mark_edited(tmp_path, [1], checked_ipa=True)
    with pytest.raises(ValueError):
        sync.validate_timeline(tmp_path, [row], [line], 1)
    with pytest.raises(ValueError):
        translate.export_qc_fix_prompt(tmp_path, cli.ROOT)


def test_review_qc_reuses_fresh_alignment_and_rechecks_cached_timeline(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("VIETDUB_STUDIO", raising=False)
    work = tmp_path / "sample"
    write_json(work / "translated.json", [])
    write_json(work / "timeline.json", [])
    write_json(work / "meta.json", {"duration": 2})
    args = SimpleNamespace(source="sample", verbose=False, redo=[], redo_from=None, until=None, review_qc=True)
    cfg = {"mode": "long_tieng", "align": {}}
    calls = []

    def review(*args):
        calls.append("export")
        return {"count": 1}

    def align_and_review():
        calls.append("align")
        return review()

    stages = [cli.Stage("align", [], [work / "timeline.json"], {}, align_and_review),
              cli.Stage("mix", [], [], {}, lambda: pytest.fail("Chưa được trộn khi còn câu cần sửa"))]
    monkeypatch.setattr(cli, "build_stages", lambda *a: stages)
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    monkeypatch.setattr(sync, "validate_timeline", lambda *a: calls.append("validate"))
    monkeypatch.setattr(translate, "export_qc_fix_prompt", review)
    assert cli._run_pipeline_locked(args, cfg, tmp_path, work) == 0
    assert calls == ["align", "export"]
    assert cli.QC_PAUSE_MARKER not in capsys.readouterr().out
    monkeypatch.setenv("VIETDUB_STUDIO", "1")
    calls.clear()
    assert cli._run_pipeline_locked(args, cfg, tmp_path, work) == 0
    assert calls == ["validate", "export"]
    assert cli.QC_PAUSE_MARKER in capsys.readouterr().out.splitlines()


def test_cached_stage_rechecks_unfinished_legacy_qc(tmp_path, monkeypatch):
    work = tmp_path / "sample"
    write_json(work / "translated.json", [{"id": 1, "en": "Welcome.", "vi": "Xin chào các bạn.", "start": 0, "end": 2}])
    write_json(work / "tts/index.json", {"1": {"text": "Xin chào các bạn.", "key": "k", "syllables": 4}})
    (work / "tts/0001.wav").write_bytes(b"old")
    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace())
    args = SimpleNamespace(source="sample", verbose=False, redo=[], redo_from=None, until="tts")
    ran = []
    stage = cli.Stage("tts", [work / "translated.json"], [work / "tts/index.json"], {}, lambda: ran.append(1))
    write_json(work / "stages.json", {"tts": cli._stamp(stage, tmp_path)})
    monkeypatch.setattr(cli, "build_stages", lambda *a: [stage])
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    assert cli._run_pipeline_locked(args, cfg, tmp_path, work) == 0
    assert ran == [1]


def test_partial_qc_edits_only_offer_outstanding_lines(tmp_path):
    rows = [{"id": i, "start": i, "end": i+1, "en": f"Hello {i}.", "vi": f"Chào {i}."} for i in [1, 2]]
    write_json(tmp_path / "translated.json", rows)
    write_json(tmp_path / "timeline.json", [])
    write_json(tmp_path / "qc_report.json", {"segments":[{"id":i, "manual_review":True} for i in [1,2]]})
    translate.apply_partial_reply(tmp_path, cli.ROOT, '[{"id":1,"vi":"Chào bạn."}]')
    assert translate.export_qc_fix_prompt(tmp_path, cli.ROOT)["flagged_ids"] == [2]


@pytest.mark.parametrize("change", ["none", "source", "redo", "incomplete"])
def test_pipeline_protects_existing_translation_from_legacy_project(tmp_path, monkeypatch, change):
    work = tmp_path / "sample"
    write_json(work / "sentences.json", [{"id": 1, "text": "Hi.", "start": 0, "end": 2}])
    write_json(work / "profile.json", {"tone": "casual"})
    dst = work / "translated.json"
    write_json(dst, [{"id": 1, "en": "Hi.", "vi": "Chào bạn.", "start": 0, "end": 2}])
    cfg = cli.load_config(cli.ROOT / "config.yaml", SimpleNamespace())
    stage = next(s for s in cli.build_stages("sample", work, cfg) if s.name == "translate")
    stored = cli._stamp(stage, tmp_path)
    stored["inputs"]["glossary.csv"] = [40, 123]
    stored["config"] = "previous"
    write_json(work / "stages.json", {"translate": stored})
    if change == "source":
        write_json(work / "sentences.json", [{"id": 1, "text": "Bye.", "start": 0, "end": 2}])
    if change == "incomplete":
        write_json(dst, [])
    monkeypatch.setattr(cli, "build_stages", lambda *a: [stage])
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    args = SimpleNamespace(source="sample", verbose=False, redo=["translate"] if change == "redo" else [],
                           redo_from=None, until="translate")
    rc = cli._run_pipeline_locked(args, cfg, tmp_path, work)
    assert rc == (1 if change in {"source", "incomplete"} else 0)
    assert read_json(dst) == ([] if change == "incomplete" else [{"id": 1, "en": "Hi.", "vi": "Chào bạn.", "start": 0, "end": 2}])
