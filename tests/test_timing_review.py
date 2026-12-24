import json

import pytest

from dub import cli, sync, translate
from dub.utils import read_json, write_json


def prompt_rows(text):
    return [json.loads(line) for line in text.splitlines() if line.startswith('{"id":')]


def test_learning_accounts_for_pauses_and_only_matching_voice(tmp_path):
    from dub.timing import fit_timing, predict_seconds

    samples = [{'text': "Tôi biết, bạn cũng biết." if i % 2 else "Tôi biết bạn cũng biết.",
                    'syllables': 5, 'duration': 1.3 if i % 2 else 1.0} for i in range(60)]
    samples += [{'text': "Tôi biết, bạn cũng biết.", 'syllables': 5, 'duration': 0.7, 'qc_warning': True}] * 50
    weights = fit_timing(samples, 5)
    write_json(tmp_path / "old/tts/rate.json", {'voice': "A", 'mode': "v3turbo", 'samples': 60,
                                                    'rate': 5, 'timing': weights})
    cfg = {"tts": {"vieneu": {"voice": "A"}}, "align": {}}
    ac = cli.translation_timing(tmp_path / "new", cfg)
    assert predict_seconds(samples[1]["text"], 5, ac) > 1.18
    assert predict_seconds(samples[0]["text"], 5, ac) < 1.08
    cfg["tts"]["vieneu"]["voice"] = "B"
    assert "timing" not in cli.translation_timing(tmp_path / "new", cfg)
    assert fit_timing(samples[:4], 5) is None


def test_legacy_project_learns_only_verified_audio_keys_without_writing(tmp_path):
    from dub.tts import Synth

    w = tmp_path / "old"
    cfg = {"tts": {"vieneu": {"voice": "A"}}, "align": {}}
    synth = Synth(cfg["tts"], cli.ROOT, w)
    text = "Chúng mình cùng thử nhé."
    key = synth._key(text, 1., legacy_signature=synth.engine.signature())
    write_json(w / "stages.json", {"tts": {"config": "older-version"}})
    write_json(w / "tts/index.json", {str(i): {'text': text, 'duration': 1 if i < 30 else 2, 'syllables': 5,
               'key': key if i < 30 else "unrelated"} for i in range(70)})
    ac = cli.translation_timing(tmp_path / "new", cfg)
    assert ac["syllables_per_second"] == 5 and ac["timing"]
    cfg["tts"]["vieneu"]["voice"] = "B"
    assert not cli.translation_timing(tmp_path / "new", cfg)
    assert not (w / "tts/rate.json").exists()


def test_preflight_correction_changes_advice_without_changing_syllable_count(tmp_path):
    from dub.timing import fit_timing

    text = "Xin chào, chúng ta cùng xem ví dụ này nhé."
    samples = [{'text': text, 'syllables': 10, 'duration': 2.4}] * 40
    ac = {'syllables_per_second': 5, 'timing': fit_timing(samples, 5), 'max_spill': 0}
    write_json(tmp_path / "sentences.json", [{'id': 1, 'start': 0, 'end': 2, 'text': "Let's look at this."}])
    write_json(tmp_path / "manual/reply.txt", {"source_id": sync.digest(read_json(tmp_path / "sentences.json")),
                                               "sentences": [{"id": 1, "vi": text}]})
    res = translate.import_manual_reply(tmp_path, cli.ROOT, align_cfg=ac)
    assert res["length_fix"]["long"] == [1]
    row, = res["length_fix"]["items"]
    assert row["syl_now"] == 10 and row["delta_syllables"] < 0
    assert row["estimated_sec"] > 2.25 and row["delta_sec"] < 0


def test_qc_distinguishes_source_pause_from_short_translation(tmp_path):
    write_json(tmp_path / "translated.json", [{'id': 1, 'start': 0, 'end': 5,
               'en': "Now we can test this new approach together.", 'vi': "Hãy thử cách này nhé."}])
    write_json(tmp_path / "vad.json", {"speech_segments": [{'start': 0, 'end': 1.5}, {'start': 2, 'end': 4}]})
    write_json(tmp_path / "tts/index.json", {"1": {'duration': 1.3, 'syllables': 5}})
    write_json(tmp_path / "qc_report.json", {"segments": [{'id': 1, 'manual_review': True,
               'issues': ["im lặng dư thừa 1550ms"], 'excess_silence_ms': 1550}]})
    res = translate.export_qc_fix_prompt(tmp_path, cli.ROOT, {'syllables_per_second': 5})
    row, = prompt_rows(res["prompt_text"])
    assert row["target_sec"] == 3.5 and row["delta_sec"] == 2.2
    assert row["syl_now"] == 5 and row["delta_syllables"] == row["target_syllables"] - 5 > 0
    assert row["source_pause_sec"] == 1.5 and row["excess_silence_sec"] == 1.55


def fast_block(work):
    from dub import qc, timeline

    rows = [{'id': i, 'start': 2*i-2, 'end': 2*i, 'en': "Now we can test this together.",
                 'vi': "Chúng ta cùng thử xem nhé."} for i in (1, 2, 3)]
    ac = {'dynamic_timeline': True, 'max_speed': 1.15, 'min_gap': 0, 'syllables_per_second': 5}
    durs = {1: 3.4, 2: 2.2, 3: 1.7}
    idx = {str(i): {'duration': d, 'syllables': round(d*5)} for i, d in durs.items()}
    placed = timeline.dynamic_place(rows, durs, 6, ac, anchors={1})
    tl = [{**p, "duration": p["end"] - p["start"]} for p in placed]
    report = qc.evaluate_timeline(tl, rows, idx)
    assert report["speed_out_of_range"] == 3
    write_json(work / "meta.json", {"duration": 6})
    write_json(work / "translated.json", rows)
    write_json(work / "tts/index.json", idx)
    write_json(work / "timeline.json", tl)
    write_json(work / "qc_report.json", report)
    return ac


def test_shorten_only_cause_of_fast_block_and_simulate_result(tmp_path):
    from dub.timeline import dynamic_place

    ac = fast_block(tmp_path)
    res = translate.export_qc_fix_prompt(tmp_path, cli.ROOT, ac)
    row, = prompt_rows(res["prompt_text"])
    assert row["id"] == 1 and row["action"] == "shorten"
    assert row["target_syllables"] == 15 and row["delta_syllables"] == -2
    placed = dynamic_place(read_json(tmp_path / "translated.json"),
                           {1: row["target_sec"], 2: 2.2, 3: 1.7}, 6, ac, anchors={1})
    assert max(p["speed"] for p in placed) <= 1.15


def test_fast_neighbor_retains_independent_pronunciation_warning(tmp_path):
    ac = fast_block(tmp_path)
    report = read_json(tmp_path / "qc_report.json")
    report["segments"][2]["issues"].append("CER 0.6 > 0.35")
    write_json(tmp_path / "qc_report.json", report)
    res = translate.export_qc_fix_prompt(tmp_path, cli.ROOT, ac)
    assert [(r["id"], r["action"]) for r in prompt_rows(res["prompt_text"])] == [
        (1, "shorten"), (3, "rewrite_pronounce")]


@pytest.fixture
def source_project(tmp_path):
    from fastapi.testclient import TestClient

    from dub.web import create_app

    w = tmp_path / "work/demo"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"work_dir: {w.parent.as_posix()}\nalign: {{}}\n", encoding="utf8")
    rows = [{'id': i, 'start': a, 'end': b, 'text': t} for i, (a, b, t) in enumerate([
        (0, 2, "Before."), (2, 3, "Good night."), (3, 4, "Good night!"), (4, 4.13, "Bye.")
    ], 1)]
    write_json(w / "sentences.json", rows)
    write_json(w / "asr.json", {"model": "large-v3", "segments": [
        {**s, "words": [{'start': s["start"], 'end': s["end"], 'word': s["text"]}]} for s in rows]})
    write_json(w / "translated.json", [{'id': s["id"], 'start': s["start"], 'end': s["end"],
               'en': s["text"], 'vi': f"Dịch {s['id']}"} for s in rows])
    return w, TestClient(create_app(config_path=cfg, root=cli.ROOT)), "/api/project/demo"


def test_rescan_finds_repeated_end_and_single_word_without_writes(source_project):
    w, client, url = source_project
    before = {f: f.read_bytes() for f in w.rglob("*") if f.is_file()}
    r = client.get(url + "/asr-review")
    assert r.status_code == 200, r.text
    report = r.json()
    assert {i for item in report["warnings"] for i in item["source_ids"]} == {2, 3, 4}
    assert not report["quarantined"]
    assert {f: f.read_bytes() for f in w.rglob("*") if f.is_file()} == before


def test_preview_bounded_original_clip(source_project):
    import io

    import numpy as np
    import soundfile as sf

    from dub.utils import write_wav

    w, client, url = source_project
    write_wav(w / "audio.wav", np.zeros(80000), 16000)
    clip = client.get(url + "/source-clip?start=2&end=3")
    assert clip.status_code == 200
    assert sf.info(io.BytesIO(clip.content)).duration == pytest.approx(2.5)
    assert client.get(url + "/source-clip?start=0&end=300").status_code == 400
    assert client.get(url + "/source-clip?start=10&end=11").status_code == 400


def test_confirm_merge_and_drop_preserve_other_ids_and_require_revision(source_project):
    from dub import sync

    w, client, url = source_project
    rows = read_json(w / "sentences.json")
    payload = {"updates": {}, "actions": {"3": "drop", "2": "merge"}}
    assert client.post(url + "/source", json=payload).status_code == 400
    payload["revision"] = sync.digest(rows)
    r = client.post(url + "/source", json=payload)
    assert r.status_code == 200, r.text
    assert read_json(w / "sentences.prev.json") == rows
    new = read_json(w / "sentences.json")
    assert [s["id"] for s in new] == [1, 4]
    assert (new[0]["text"], new[0]["end"]) == ("Before. Good night.", 3)
    assert read_json(w / "manual/source.json")["pending"] == [1]
    assert client.post(url + "/source", json=payload).status_code == 400
    assert read_json(w / "sentences.json") == new


def test_tts_rejects_outdated_translation_before_loading_engine(tmp_path):
    from dub import tts
    write_json(tmp_path / "sentences.json", [{'id': 1, 'start': 0, 'end': 2, 'text': "Edited."}])
    write_json(tmp_path / "translated.json", [{'id': 1, 'start': 0, 'end': 2, 'en': "Old.", 'vi': "Cũ."}])
    with pytest.raises(ValueError, match="lệch câu gốc"):
        tts.run(tmp_path, {}, cli.ROOT)


def test_preflight_simulates_block_before_exporting_rewrite(tmp_path):
    rows = [{'id': i, 'start': 2*i-2, 'end': 2*i, 'text': "We can test this together."} for i in (1, 2, 3)]
    write_json(tmp_path / "sentences.json", rows)
    write_json(tmp_path / "meta.json", {"duration": 6})
    write_json(tmp_path / "manual/reply.txt", {"source_id": sync.digest(rows), "sentences": [
        {'id': i, 'vi': " ".join(["đây"] * n)} for i, n in enumerate([17, 11, 8], 1)]})
    ac = {'dynamic_timeline': True, 'min_gap': 0, 'syllables_per_second': 5}
    res = translate.import_manual_reply(tmp_path, cli.ROOT, align_cfg=ac)
    assert res["length_fix"]["long"] == [1]
    row, = res["length_fix"]["items"]
    assert row["delta_syllables"] == -2
    assert res["over_budget"][0]["max_syllables"] == row["target_syllables"]


def test_qc_does_not_shorten_single_word_on_cer_alone(tmp_path):
    write_json(tmp_path / "translated.json", [{'id': 1, 'start': 0, 'end': .3, 'en': "So...", 'vi': "Vậy..."}])
    write_json(tmp_path / "tts/index.json", {"1": {'syllables': 1, 'duration': .54, 'heard': "Bye!"}})
    write_json(tmp_path / "qc_report.json", {"segments": [
        {'id': 1, 'ratio': 1.8, 'manual_review': True, 'issues': ["CER 1.00 > 0.35"]}]})
    row, = prompt_rows(translate.export_qc_fix_prompt(tmp_path, cli.ROOT)["prompt_text"])
    assert row["action"] == "rewrite_pronounce" and row["tts_heard"] == "Bye!"


def test_impossible_short_slot_points_to_asr_instead_of_forcing_one_syllable(tmp_path):
    write_json(tmp_path / "translated.json", [{'id': 1, 'start': 0, 'end': .14,
               'en': "We'll see you next time.", 'vi': "Hẹn gặp!"}])
    write_json(tmp_path / "tts/index.json", {"1": {'duration': .6, 'syllables': 2}})
    write_json(tmp_path / "qc_report.json", {"segments": [
        {'id': 1, 'speed': 1.45, 'manual_review': True, 'issues': ["tốc độ x1.45"]}]})
    res = translate.export_qc_fix_prompt(tmp_path, cli.ROOT)
    assert res["source_review_ids"] == [1] and res["count"] == 0


def test_cannot_drop_all_or_merge_first_row(source_project):
    from dub import sync
    w, client, url = source_project
    rows = read_json(w / "sentences.json")
    for actions in ({"1": "merge"}, {str(i): "drop" for i in range(1, 5)}, {"8": "drop"}):
        r = client.post(url + "/source", json={"revision": sync.digest(rows), "updates": {}, "actions": actions})
        assert r.status_code == 400
        assert read_json(w / "sentences.json") == rows
    assert not (w / "sentences.prev.json").exists()
