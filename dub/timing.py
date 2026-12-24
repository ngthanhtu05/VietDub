"""Ước lượng thời lượng VieNeu từ văn bản đã chuẩn hóa giống đầu vào TTS."""
from __future__ import annotations

import math
import re
from collections.abc import Iterable
from statistics import median

import numpy as np


def timing_samples(index: dict) -> dict:
    """Lọc cùng một nhóm mẫu khi đo giọng mới và đọc chỉ mục của dự án cũ."""
    return {k: e for k, e in index.items() if not e.get("qc_warning") and e.get("syllables", 0) >= 5
            and e.get("duration", 0) > 0}


def measured_rate(index: dict, *, min_samples: int = 3) -> float | None:
    """Tốc độ trung vị đã bù hệ số đọc. TTS cần 5 mẫu, căn giờ cần 3."""
    rates = [
        e["syllables"] / (e["duration"] * e.get("speed", 1.0))
        for e in index.values()
        if e.get("duration") and e.get("syllables", 0) >= 5 and 0.5 <= e.get("speed", 1.0) <= 1.5
    ]
    return median(rates) if len(rates) >= min_samples else None


def _features(text: str, syllables: int) -> list[float]:
    # Số đã chuyển thành chữ. IPA và chữ viết tắt đã được tính trong syllables.
    words = re.findall(r"[^\W\d_]+", text)
    return [
        1.0, syllables / 10,
        len(re.findall(r"[,;:…!?—.]+(?=\s+\S)", text)),
        sum(w.isascii() and len(w) >= 5 for w in words),
        sum(w.isascii() and w.isupper() and len(w) >= 2 for w in words),
        sum(w.lower() in {"mươi", "trăm", "nghìn", "triệu", "tỷ"} for w in words),
    ]


def fit_timing(entries: Iterable[dict], rate: float) -> list[float] | None:
    """Học phần chênh lệch so với số âm tiết / tốc độ. Không lưu nội dung câu."""
    x, y = [], []
    for e in entries:
        n = e.get("syllables", 0)
        duration = e.get("duration", 0) * e.get("speed", 1)
        if (not e.get("text") or e.get("qc_warning") or n < 5 or duration <= 0
                or not 2 <= n / duration <= 8):
            continue
        x.append(_features(e["text"], n))
        y.append(duration - n / rate)
    if len(x) < 20:
        return None
    # Hồi quy có điều chuẩn để các đặc trưng hiếm không chi phối dự đoán.
    matrix = np.asarray(x)
    fit = np.linalg.solve(matrix.T @ matrix + 4 * np.eye(matrix.shape[1]),
                          matrix.T @ np.clip(y, -1, 1))
    return fit.round(5).tolist()


def combine_profiles(profiles: list) -> dict:
    valid = [p for p in profiles if isinstance(p, list) and len(p) == len(_features("", 0))
             and all(isinstance(v, (float, int)) and math.isfinite(v) for v in p)]
    return {"timing": [median(col) for col in zip(*valid)]} if valid else {}


def predict_seconds(text: str, syllables: int, cfg: dict) -> float:
    baseline = syllables / float(cfg.get("syllables_per_second") or 4.7)
    if not cfg.get("timing"):
        return baseline
    residual = sum(w * f for w, f in zip(cfg["timing"], _features(text, syllables)))
    limit = min(0.75, baseline * .20)
    return baseline + max(-limit, min(limit, residual))
