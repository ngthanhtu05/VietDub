"""Nghe thử và xem phụ đề từ bản nháp. Không ghi vào thư mục dự án."""
from __future__ import annotations

import io
import json
import math
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
import soundfile as sf

from dub import bilingual, emphasis, mix, prosody, sync, timeline, tts, visual_review
from dub.subtitles import CPS_LIMIT, srt_span_ms, srt_time
from dub.vad import with_pauses
from dub.utils import ffmpeg_exe, read_json, read_optional_json, read_wav, wav_stamp


def apply_edits(rows: list[dict], body: dict) -> int:
    """Dùng chung khi lưu và khi xem trước. rows là bản sao trong bộ nhớ."""
    updates, tones = body.get("updates") or {}, body.get("deliveries") or {}
    focuses = body.get("focuses", {})
    if not all(isinstance(v, dict) for v in (updates, tones, focuses)):
        raise ValueError("Danh sách sửa câu không hợp lệ.")
    if (set(updates) | set(tones) | set(focuses)) - {str(r["id"]) for r in rows}:
        raise ValueError("ID câu đã thay đổi. Hãy tải lại dự án.")
    changed = 0
    for row in rows:
        key = str(row["id"])
        before = dict(row)
        if key in updates:
            text = updates[key]
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"Lời Việt câu {key} đang trống. Hãy nhập lời trước khi lưu.")
            row["vi"] = text.strip()
        if key in focuses:
            phrase = focuses[key]
            if phrase == "":
                row.pop("emphasis", None)
            elif phrase == emphasis.OFF or emphasis.valid_phrase(row["vi"], phrase):
                row["emphasis"] = phrase
            else:
                raise ValueError(f"Chọn 1–8 từ liền nhau, xuất hiện đúng một lần trong câu {key}.")
        elif row.get("emphasis") and row["emphasis"] != emphasis.OFF:
            if not emphasis.valid_phrase(row["vi"], row["emphasis"]):
                row.pop("emphasis")
        if key in tones:
            tone = tones[key]
            if tone == "":
                row.pop("delivery", None)
            elif isinstance(tone, str) and tone in prosody.DELIVERY_BIAS:
                row["delivery"] = tone
            else:
                raise ValueError(f"Nhãn ngữ điệu của câu {key} không hợp lệ.")
        changed += row != before
    return changed


def draft(work: Path, body: dict) -> tuple[list, dict, bool]:
    rows = read_json(work / "translated.json")
    sync.validate_translation(work, rows)
    if body.get("revision") != sync.digest(rows):
        raise ValueError("Bản dịch đã thay đổi. Hãy làm mới và đối chiếu bản nháp.")
    changed = apply_edits(rows, body)
    rows.sort(key=lambda r: r["start"])
    return rows, read_optional_json(work / "shortened.json", {}), bool(changed)


def _cue_speed(parts: dict[str, str], duration_ms: int) -> dict[str, float]:
    """Đếm ký tự hiển thị, tính một dấu cách giữa các từ kể cả khi xuống dòng."""
    if duration_ms <= 0:
        return {}
    return {lang: len(" ".join(text.split())) * 1000 / duration_ms for lang, text in parts.items()}


def subtitles(work: Path, cfg: dict, body: dict) -> dict:
    rows, short, edited = draft(work, body)
    layout = cfg["mix"]
    width = int(layout.get("subtitle_max_chars", 42))
    minimum = round(1000 * float(layout.get("subtitle_min_duration", 1.2)))
    duration = float(read_optional_json(work / "meta.json", {}).get("duration") or 0)
    by_id = {r["id"]: r for r in rows}
    texts = {i: tts.effective_text(r, short) for i, r in by_id.items()}
    aligned = False
    if not edited and not body.get("ipa_dirty") and (work / "timeline.json").is_file():
        tl = read_json(work / "timeline.json")
        if not sync.render_state(work, cfg=cfg)["stale"]:
            try:
                sync.validate_timeline(work, rows, tl, duration, for_review=True)
                aligned = True
            except (ValueError, KeyError, OSError):
                pass
    if aligned:
        subs = mix.subtitle_entries(tl, by_id, texts)
        ids = [t["id"] for t in tl if t.get("file")]
    else:
        subs = [(r["start"], r["end"], texts[r["id"]], r["en"], r["end"]) for r in rows]
        ids = list(by_id)

    tracks = {}
    for name, cues in mix.subtitle_parts(subs, by_id, layout, ids).items():
        frames = []
        last_end = 0
        for sid, start, end, parts in cues:
            if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
                raise ValueError(f"Mốc thời gian phụ đề không hợp lệ ở câu {sid}.")
            text = "\n".join(parts.values())
            a, b = srt_span_ms(start, end)
            cps = _cue_speed(parts, b - a)
            fast = [lang for lang, speed in cps.items() if speed > CPS_LIMIT]
            issues = []
            size = max(map(len, text.splitlines()))
            if size > width:
                issues.append(f"Dòng dài {size}/{width} ký tự")
            if b - a < minimum:
                row = by_id[sid]
                source_short = round((row["end"] - row["start"]) * 1000) < minimum
                issues.append(("Câu gốc ngắn" if source_short else "Khung ngắn") + f" {(b - a) / 1000:g} giây")
            if duration and b > round(duration * 1000) + 10:
                issues.append("Vượt cuối video")
            if a < last_end:
                issues.append(f"Chồng {min(last_end, b) - a} ms")
            last_end = max(last_end, b)
            frames.append(dict(id=sid, start=srt_time(a / 1000), end=srt_time(b / 1000),
                               text=text, issues=issues, cps=cps, fast_languages=fast))
        tracks[name] = frames
    return {"aligned": aligned, "tracks": tracks, "cps_limit": CPS_LIMIT}


def _section(rows: list, body: dict) -> list:
    sid = body.get("id")
    index = next((i for i, row in enumerate(rows) if row["id"] == sid), None)
    if type(sid) is not int or index is None:
        raise ValueError("Không tìm thấy câu cần nghe.")
    return rows[max(0, index - 1):index + 2] if body.get("context") else [rows[index]]


def _wav(samples, rate) -> bytes:
    if not len(samples):
        raise ValueError("Đoạn nghe thử không có âm thanh.")
    buf = io.BytesIO()
    sf.write(buf, samples, rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _source(work: Path, section: list) -> bytes:
    audio = (work / "audio.wav").resolve()
    if audio.parent != work.resolve() or not audio.is_file():
        raise ValueError("Không tìm thấy âm thanh gốc.")
    start, end = section[0]["start"], section[-1]["end"]
    if end - start > 90:
        raise ValueError("Đoạn gốc dài hơn 90 giây. Hãy chọn nghe một câu.")
    with sf.SoundFile(str(audio)) as src:
        rate = src.samplerate
        src.seek(min(len(src), round(start * rate)))
        return _wav(src.read(round((end - start) * rate), dtype="float32"), rate)


def _join(section: list, waves: dict, timing: dict | None = None) -> bytes:
    output = []
    previous = None
    for r in section:
        sid = r["id"]
        start = timing[sid]["start"] if timing else r["start"]
        if previous is not None:
            gap = max(0., start - previous)
            if not timing:
                gap = min(.85, max(.08, gap))
            if gap > 90:
                raise ValueError("Khoảng nghỉ quá dài. Hãy chọn nghe một câu.")
            output.append(np.zeros(round(gap * tts.SR), dtype=np.float32))
        output.append(waves[sid])
        previous = start + timing[sid]["duration"] if timing else r["end"]
    return _wav(np.concatenate(output), tts.SR)


def _read_clip(work: Path, relative: str) -> np.ndarray:
    path = (work / relative).resolve()
    if path.parent not in (work.resolve() / "tts", work.resolve() / "tts_fit") or path.suffix != ".wav":
        raise ValueError("Đường dẫn WAV không hợp lệ.")
    data, sr = read_wav(path)
    if sr != tts.SR:
        import soxr
        data = soxr.resample(data, sr, tts.SR)
    return data


def _saved(work: Path, cfg: dict, rows: list, section: list) -> bytes:
    if sync.render_state(work, cfg=cfg)["stale"]:
        raise ValueError("Bản đã căn không còn khớp. Hãy nghe thử bản nháp.")
    tl = read_json(work / "timeline.json")
    sync.validate_timeline(work, rows, tl, float(read_json(work / "meta.json")["duration"]), for_review=True)
    timing = {t["id"]: t for t in tl}
    waves = {r["id"]: _read_clip(work, timing[r["id"]]["file"]) for r in section}
    return _join(section, waves, timing)


def visual_clip(work: Path, cfg: dict, body: dict) -> tuple[bytes, int, int]:
    """Xem hình gốc và WAV đã căn, không phụ thuộc vào bản MP4 đã trộn."""
    rows = read_json(work / "translated.json")
    aligned = read_json(work / "timeline.json")
    total = float(read_json(work / "meta.json")["duration"])
    status = sync.render_state(work, cfg=cfg)
    revision = visual_review.validate(work, rows, aligned, total, status, cfg["align"])
    if body.get("revision") != revision:
        raise ValueError("Mốc đối chiếu đã đổi. Hãy làm mới dự án.")
    start, end, section = visual_review.window(rows, aligned, body.get("id"), total)
    voice = np.zeros(round((end - start) * tts.SR / 1000), dtype=np.float32)
    for item in section:
        offset = round((item["start"] - start / 1000) * tts.SR)
        if offset >= len(voice) or offset + round(item["duration"] * tts.SR) <= 0:
            continue
        samples = _read_clip(work, item["file"])
        a, b = max(0, offset), min(len(voice), offset + len(samples))
        if b > a:
            voice[a:b] += samples[a-offset:b-offset]

    with tempfile.TemporaryDirectory(prefix="vietdub-hinh-") as folder:
        clip = Path(folder) / "preview.mp4"
        cmd = [
            ffmpeg_exe(), "-nostdin", "-v", "error", "-ss", f"{start/1000:.3f}", "-i", str(work / "video.mp4"),
            "-f", "wav", "-i", "pipe:0", "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
            "-t", f"{(end-start)/1000:.3f}",
            "-vf", "scale='min(960,iw)':'min(540,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-movflags", "+faststart", str(clip),
        ]
        try:
            process = subprocess.run(cmd, input=_wav(voice, tts.SR), capture_output=True, timeout=45)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Tạo đoạn xem quá lâu. Hãy thử lại.") from exc
        if process.returncode or not clip.is_file() or not clip.stat().st_size:
            raise ValueError("Không tạo được đoạn đối chiếu. Hãy kiểm tra hình và giọng đã căn.")
        return clip.read_bytes(), start, end


class Audition(bytes):
    """WAV cùng trạng thái áp dụng nhấn cụm cho lần nghe này."""

    focus: dict


class VoicePreview:
    """Một tiến trình VieNeu tạm. Chỉ giữ các câu thử gần nhất trong RAM của Studio."""

    def __init__(self):
        self._lock = threading.Lock()
        self._token = None
        self._proc = None
        self._cancelled = False
        self._finished = threading.Event()
        self._cache = OrderedDict()
        self._words = {}

    @property
    def busy(self):
        with self._lock:
            return self._token is not None

    def cancel(self, token):
        with self._lock:
            if not token or token != self._token:
                return False
            self._cancelled = True
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
            finished = self._finished
        finished.wait(timeout=3)
        return True

    def _generate(self, cfg: dict, dictionary: dict, jobs: list) -> dict:
        with tempfile.TemporaryDirectory(prefix="vietdub-voice-") as tmp:
            from dub.utils import write_wav
            for i, job in enumerate(jobs):
                if "wave" in job:
                    write_wav(Path(tmp) / f"{i}.wav", job.pop("wave"), tts.SR)
            payload = json.dumps(dict(cfg=cfg, dictionary=dictionary, jobs=jobs, tmp=tmp))
            with self._lock:
                if self._cancelled:
                    raise ValueError("Đã hủy nghe thử.")
                self._proc = subprocess.Popen(
                    [sys.executable, "-m", "dub.preview"], cwd=Path(__file__).resolve().parent.parent,
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    encoding="utf8", errors="replace",
                )
            with self._proc as proc:
                try:
                    _, error = proc.communicate(payload, timeout=300)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise ValueError("Tạo giọng thử quá lâu. Hãy thử lại với một câu.") from None
                if self._cancelled:
                    raise ValueError("Đã hủy nghe thử.")
                if proc.returncode:
                    raise RuntimeError("Không tạo được giọng thử. " + error[-500:].strip())
            for i, job in enumerate(jobs):
                if job.get("focus"):
                    job["words"] = read_optional_json(Path(tmp) / f"{i}.json", [])
            return {job["id"]: read_wav(Path(tmp) / f"{i}.wav")[0] for i, job in enumerate(jobs)}

    def _voice(self, work, cfg, synth, rows, section, short):
        pr = cfg.get("prosody") or {}
        segments = {}
        if pr and pr.get("enabled", True) and pr.get("adaptive_temperature", True):
            prepared = timeline.prepare_timing_rows(work, rows, cfg["align"], save=False)
            segments = tts.prosody_segments(work, prepared, short, cfg["tts"], pr, save=False)
        index_path = work / "tts/index.json"
        index = read_optional_json(index_path, {})
        stamp = index_path.stat().st_mtime_ns if index else 0
        waves, keys, missing, planned = {}, {}, [], {}
        by_id = {row["id"]: row for row in section}
        for job in tts.build_jobs(synth, section, short, segments):
            sid = job["id"]
            key = synth._key(job["text"], 1., job.get("temperature"))
            keys[sid] = sync.digest([str(work), key, cfg["tts"].get("vieneu")])
            entry = index.get(str(sid), {})
            rel = f"tts/{sid:04d}.wav"
            if (entry.get("key") == key and tts.qc_complete(entry, cfg["tts"].get("qc", {}))
                    and tts.current_wav(work / rel, entry, stamp)):
                waves[sid] = _read_clip(work, rel)
                keys[sid] = sync.digest([keys[sid], wav_stamp(work / rel)])
            elif keys[sid] in self._cache:
                waves[sid] = self._cache[keys[sid]]
                self._cache.move_to_end(keys[sid])
            row = by_id[sid]
            target = emphasis.choose(row, tts.effective_text(row, short), cfg["tts"].get("natural_reading"))
            if target:
                planned[sid] = target
                if keys[sid] not in self._words or sid not in waves:
                    job["focus"] = True
                    if sid in waves:
                        job["wave"] = waves[sid]
            if sid not in waves or job.get("focus"):
                missing.append(job)
        if missing:
            generated = self._generate(cfg["tts"], synth.engine.phoneme_dict, missing)
            for job in missing:
                if "words" in job:
                    self._words[keys[job["id"]]] = job["words"]
            for sid, wave in generated.items():
                if not len(wave):
                    raise ValueError(f"Giọng thử câu {sid} trống. Hãy kiểm tra lời đọc.")
                self._cache[keys[sid]] = waves[sid] = wave
            while sum(w.nbytes for w in self._cache.values()) > 48 * 1024 * 1024:
                removed, _ = self._cache.popitem(last=False)
                self._words.pop(removed, None)
        applied = {}
        for sid, phrase in planned.items():
            wave = waves[sid]
            span = emphasis.locate(self._words.get(keys[sid], []), phrase, len(wave) / tts.SR)
            if span:
                waves[sid] = emphasis.shape(wave, tts.SR, span)
            applied[sid] = not np.array_equal(wave, waves[sid])
        result = Audition(_join(section, waves))
        result.focus = applied
        return result

    def render(self, work: Path, root: Path, cfg: dict, body: dict) -> bytes | dict:
        if body.get("kind") != "draft":
            return self._render(work, root, cfg, body)
        token = body.get("token")
        if not isinstance(token, str) or not token:
            raise ValueError("Thiếu mã nghe thử.")
        with self._lock:
            if self._token is not None:
                raise ValueError("Đang tạo giọng thử. Hãy đợi hoặc dừng lần nghe trước.")
            self._token, self._cancelled = token, False
            self._finished = threading.Event()
        try:
            return self._render(work, root, cfg, body)
        finally:
            with self._lock:
                self._proc = self._token = None
                self._finished.set()

    def _render(self, work, root, cfg, body):
        kind = body.get("kind")
        rows, short, _ = draft(work, body if kind in ("draft", "text") else {"revision": body.get("revision")})
        if kind in ("draft", "text"):
            rows = with_pauses(work, rows)
        section = _section(rows, body)
        if kind == "original":
            return _source(work, section)
        if kind == "aligned":
            return _saved(work, cfg, rows, section)
        if kind not in ("draft", "text"):
            raise ValueError("Chọn bản gốc, bản thử hoặc bản đã căn.")
        if any(len(r["vi"]) > 2000 for r in section):
            raise ValueError("Câu nghe thử quá dài. Hãy kiểm tra lại lời dịch.")
        ipa = body.get("phonemes")
        if ipa is not None and (not isinstance(ipa, dict) or any(not isinstance(v, str) for v in ipa.values())):
            raise ValueError("Bảng IPA không hợp lệ.")
        if type(body.get("natural_reading")) is bool:
            cfg = {**cfg, "tts": {**cfg["tts"], "natural_reading": body["natural_reading"]}}
        synth = tts.Synth(cfg["tts"], root, work, ipa=ipa)
        edges = [(r.get("source_head_ms"), r.get("voice_active_ms"), r.get("voice_tail_ms")) for r in rows]
        voice_revision = sync.digest([cfg["tts"], synth.engine.runtime, cfg.get("prosody"), cfg["align"],
                                      synth.engine.phoneme_dict, short, edges])
        if body.get("voice_revision") and body["voice_revision"] != voice_revision:
            raise ValueError("Giọng hoặc cách đọc đã thay đổi. Đóng rồi mở lại bảng nghe thử.")
        if kind == "text":
            lines = []
            for row in section:
                spoken, notes = tts.reading_plan(row, short, cfg["tts"])
                text = synth.normalize(spoken)
                engine_text = tts.voice_text(text, synth.engine.phoneme_dict)
                vi = tts.effective_text(row, short)
                lines.append(dict(id=row["id"], en=row["en"], vi=vi,
                                  tts=engine_text, pauses=notes,
                                  emphasis=emphasis.choose(row, vi, cfg["tts"].get("natural_reading")),
                                  ipa=bilingual.readings(engine_text, synth.engine.phoneme_dict)))
            return dict(voice=synth.engine.voice, lines=lines, voice_revision=voice_revision)
        return self._voice(work, cfg, synth, rows, section, short)


def _worker():
    """Tạo WAV thử trong thư mục tạm, không mở chỉ mục TTS của dự án."""
    from dub.utils import write_json
    payload = json.load(sys.stdin)
    folder = Path(payload["tmp"])
    synth = tts.Synth(payload["cfg"], Path(__file__).resolve().parent.parent, folder)
    synth.engine.phoneme_dict = payload["dictionary"]
    try:
        for i, job in enumerate(payload["jobs"]):
            if not (folder / f"{i}.wav").exists():
                synth._gen(job["text"], synth.seed, folder / f"{i}.wav", job.get("temperature"))
    finally:
        synth.engine.unload()
    locator = emphasis.Locator(payload["cfg"])
    try:
        for i, job in enumerate(payload["jobs"]):
            if job.get("focus"):
                try:
                    words = locator.words(folder / f"{i}.wav")
                except (RuntimeError, OSError, ValueError):
                    words = []
                write_json(folder / f"{i}.json", words)
    finally:
        locator.close()


if __name__ == "__main__":
    _worker()
