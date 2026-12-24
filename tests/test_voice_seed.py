"""Kiểm tra seed tại đầu vào suy diễn, ở WAV lưu và khi dùng lại từng câu."""
import numpy as np
import pytest

from dub import cli, preview, tts
from dub.utils import read_json, write_json


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def infer(self, texts, seed, temperature=None):
        seen.append((texts, seed))
        n = int(tts.SR * (0.04 if seed == 7 else 1.0))
        return [np.sin(np.arange(n) * .05).astype(np.float32) * .1 for _ in texts]

    monkeypatch.setattr(tts.VieNeuEngine, "load", lambda self: None)
    monkeypatch.setattr(tts.VieNeuEngine, "_infer_batch", infer)
    return seen


def synth(work, seed=None, batch=8, qc=False):
    cfg = {"vieneu": {"batch_size": batch}, "qc": {"whisper": False, "duration_check": qc}}
    if seed is not None:
        cfg["vieneu"]["seed"] = seed
    return tts.Synth(cfg, cli.ROOT, work)


JOBS = [{"id": 9, "text": "Câu đầu."}, {"id": 2, "text": "Câu sau."}]


@pytest.mark.parametrize("seed", [None, 42])
def test_engine_switch_rebuilds_and_reuses_only_matching_wavs(tmp_path, calls, seed):
    cfg = synth(tmp_path, seed).cfg
    rows = [{"id": j["id"], "vi": j["text"]} for j in JOBS]
    keys = set()
    for backend, precision in [("pytorch", "fp32"), ("onnx", "fp32"), ("onnx", "int8")]:
        cfg["vieneu"].update(backend=backend, precision=precision)
        engine = tts.Synth(cfg, cli.ROOT, tmp_path)
        if keys:
            assert cli.tts_changes(tmp_path, {"tts": cfg}, rows, check_keys=True) == {2, 9}
        index = engine.ensure(JOBS)
        assert [text for texts, _ in calls for text in texts] == ["Câu đầu.", "Câu sau."]
        assert not keys.intersection(e["key"] for e in index.values())
        keys.update(e["key"] for e in index.values())
        calls.clear()
        assert engine.ensure(JOBS[::-1]) == index
        assert not cli.tts_changes(tmp_path, {"tts": cfg}, rows, check_keys=True)
        assert not calls


def test_legacy_ipa_migration_and_preview_do_not_cross_backends(tmp_path, calls, monkeypatch):
    cfg = synth(tmp_path, 42).cfg
    cfg["vieneu"]["backend"] = "pytorch"
    old = tts.Synth(cfg, cli.ROOT, tmp_path)
    job = JOBS[0]
    index = old.ensure([job])
    calls.clear()
    cfg["vieneu"]["backend"] = "onnx"
    new = tts.Synth(cfg, cli.ROOT, tmp_path)
    row = {"id": 9, "start": 0., "end": 2., "vi": job["text"], "en": "First."}
    generated = []

    def generate(cfg, dictionary, jobs):
        generated.extend(jobs)
        return {9: np.zeros(tts.SR)}

    viewer = preview.VoicePreview()
    monkeypatch.setattr(viewer, "_generate", generate)
    viewer._voice(tmp_path, {"tts": cfg}, new, [row], [row], {})
    assert [j["id"] for j in generated] == [9]
    index["9"].pop("qc_key")
    index["9"]["key"] = old._key(job["text"], 1., legacy_signature=old.engine.signature())
    write_json(tmp_path / "tts/index.json", index)
    new.ensure([job])
    assert calls == [([job["text"]], 42)]


def test_auto_runtime_changes_stage_and_wav_key_without_loading_model(tmp_path, monkeypatch):
    cfg = {"tts": {"vieneu": {"backend": "auto", "device": "auto", "precision": "fp32"}}}
    monkeypatch.setattr(tts, "cuda_available", lambda: True)
    gpu = cli._tts_fingerprint(cfg)
    first = tts.Synth(cfg["tts"], cli.ROOT, tmp_path)
    monkeypatch.setattr(tts, "cuda_available", lambda: False)
    cpu = cli._tts_fingerprint(cfg)
    second = tts.Synth(cfg["tts"], cli.ROOT, tmp_path)
    assert gpu != cpu
    assert first._key("Thử.", 1.) != second._key("Thử.", 1.)
    assert first.engine.tts is second.engine.tts is None


def test_unidentified_backend_requires_one_rebuild(tmp_path, calls):
    engine = synth(tmp_path)
    index = engine.ensure(JOBS)
    calls.clear()
    job = JOBS[0]
    previous = engine.engine.signature(job["text"]).removesuffix("|" + engine.engine.runtime)
    index["9"]["key"] = engine._key(job["text"], 1., legacy_signature=previous)
    write_json(tmp_path / "tts/index.json", index)
    engine.ensure(JOBS)
    engine.ensure(JOBS)
    assert calls == [([job["text"]], None)]


def test_seed_change_rebuilds_only_when_needed(tmp_path, calls):
    first = synth(tmp_path, 42).ensure(JOBS)
    assert calls == [(["Câu đầu."], 42), (["Câu sau."], 42)]
    assert {e["seed"] for e in first.values()} == {42}
    calls.clear()
    assert synth(tmp_path, 42, batch=1).ensure(JOBS[::-1]) == first
    assert not calls
    second = synth(tmp_path, 43).ensure(JOBS[::-1])
    assert calls == [(["Câu sau."], 43), (["Câu đầu."], 43)]
    assert all(second[k]["key"] != e["key"] and second[k]["seed"] == 43 for k, e in first.items())
    calls.clear()
    synth(tmp_path, 43).ensure([JOBS[0], dict(JOBS[1], text="Đã sửa.")])
    assert calls == [(["Đã sửa."], 43)]


def test_unseeded_batch_and_fingerprint_are_compatible(tmp_path, calls):
    engine = synth(tmp_path)
    engine.ensure(JOBS)
    assert calls == [(["Câu đầu.", "Câu sau."], None)]
    assert engine._key("Câu đầu.", 1.) != synth(tmp_path, 0)._key("Câu đầu.", 1.)
    assert "seed_version" not in cli._tts_fingerprint({"tts": engine.cfg})
    assert cli._tts_fingerprint({"tts": synth(tmp_path, 0).cfg})["seed_version"]


def test_retry_records_seed_of_selected_audio(tmp_path, calls):
    synth(tmp_path, 7, qc=True).ensure(JOBS)
    assert [seed for _, seed in calls] == [7, 7, 1007, 1007]
    index = read_json(tmp_path / "tts/index.json")
    assert all(row["seed"] == 1007 for row in index.values())
    calls.clear()
    synth(tmp_path, 7, qc=True).ensure(JOBS)
    assert not calls


def test_seed_reapplied_after_first_cuda_capture(tmp_path, monkeypatch):
    import torch

    class Model:
        backend = "pytorch"
        cold = True

        def infer(self, text, **kwargs):
            if self.cold:
                torch.rand(4)
                self.cold = False
            return torch.rand(64).numpy()

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    engine = synth(tmp_path, 42).engine
    engine.tts = Model()
    with torch.random.fork_rng(devices=[]):
        first = engine.synth("Thử giọng.", 42)
        assert np.array_equal(first, engine.synth("Thử giọng.", 42))
        assert not np.array_equal(first, engine.synth("Thử giọng.", 43))


def test_onnx_sampling_uses_numpy(tmp_path):
    class Model:
        backend = "onnx"

        def infer(self, text, **kwargs):
            return np.random.random(64)

    engine = synth(tmp_path, 0).engine
    engine.tts = Model()
    state = np.random.get_state()
    try:
        first = engine.synth("Câu này.", 0)
        assert np.array_equal(first, engine.synth("Câu này.", 0))
        assert not np.array_equal(first, engine.synth("Câu này.", 1))
    finally:
        np.random.set_state(state)
