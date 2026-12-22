"""Kiểm tra seed tại đầu vào suy diễn, ở WAV lưu và khi dùng lại từng câu."""
import numpy as np
import pytest

from dub import cli, tts
from dub.utils import read_json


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
