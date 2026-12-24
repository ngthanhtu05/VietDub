"""Khâu 2 — tách giọng gốc khỏi nhạc nền bằng Demucs (chỉ cần ở chế độ lồng tiếng)."""

from __future__ import annotations

from pathlib import Path

from dub.utils import (
    atomic_output,
    cuda_available,
    decode_audio,
    free_gpu,
    is_oom,
    log,
    write_wav,
)


def _separate(model, mix, device: str, segment: float, shifts: int):
    from demucs.apply import apply_model

    return apply_model(model, mix[None], device=device, shifts=shifts, split=True,
                       overlap=0.25, progress=True, segment=segment)[0]


def run(work: Path, cfg: dict) -> None:
    import torch
    from demucs.pretrained import get_model

    model_name = cfg.get("model", "htdemucs")
    model = get_model(model_name)
    model.eval()
    sr = model.samplerate
    wav = decode_audio(work / "audio.wav", sr, mono=False)
    mix = torch.from_numpy(wav.T.copy())
    ref = mix.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    mix = (mix - mean) / std
    device = "cuda" if cfg.get("device", "cuda") == "cuda" and cuda_available() else "cpu"
    seg = float(cfg.get("segment", 7))
    shifts = int(cfg.get("shifts", 0))
    log.info("Tách giọng và giữ nhạc nền bằng Demucs %s trên %s (đoạn %.1fs)...", model_name, device, seg)
    try:
        with torch.no_grad():
            sources = _separate(model, mix, device, seg, shifts)
    except RuntimeError as exc:
        if device != "cuda" or not is_oom(exc):
            raise
        free_gpu()
        smaller = max(2.0, round(seg / 2, 1))
        if smaller < seg:
            log.warning("Hết VRAM ở đoạn %.1fs; thử lại trên GPU với đoạn %.1fs...", seg, smaller)
            try:
                with torch.no_grad():
                    sources = _separate(model, mix, "cuda", smaller, shifts)
            except RuntimeError as exc2:
                if not is_oom(exc2):
                    raise
                log.warning("Vẫn hết VRAM trên GPU; chạy lại trên CPU (chậm hơn).")
                free_gpu()
                with torch.no_grad():
                    sources = _separate(model, mix, "cpu", seg, shifts)
        else:
            log.warning("Hết VRAM khi tách nhạc; chạy lại trên CPU (chậm hơn).")
            with torch.no_grad():
                sources = _separate(model, mix, "cpu", seg, shifts)
    # Chỉ khôi phục biên độ. Cộng lại độ lệch DC của bản gốc vào từng nguồn
    # khiến VAD nhầm khoảng nghỉ là lời nói và nhân độ lệch khi gộp nền.
    sources = sources.cpu() * std
    vocals = sources[model.sources.index("vocals")]
    rest = sources.sum(0) - vocals
    stems = work / "stems"
    for name, track in (("vocals.wav", vocals), ("no_vocals.wav", rest)):
        with atomic_output(stems / name) as output:
            write_wav(output, track.T.numpy(), sr)
    del model, sources, track
    free_gpu()
    log.info("Đã tách nhạc nền: %s, %s", stems / "vocals.wav", stems / "no_vocals.wav")
