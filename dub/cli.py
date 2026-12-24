"""Lệnh chạy chính.

    python -m dub <link YouTube hoặc file video>    chạy cả pipeline
    python -m dub check                            kiểm tra môi trường
    python -m dub measure-rate                     đo tốc độ đọc của giọng TTS

Mỗi khâu ghi "dấu vân tay" (cấu hình + file đầu vào) vào work/<id>/stages.json. Chạy lại thì
khâu nào đã có đầu ra và không đổi đầu vào sẽ được bỏ qua; sửa tay một file (ví dụ translated.json)
thì chỉ các khâu phía sau chạy lại.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import statistics
import sys
import sysconfig
import time
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import yaml

from dub.utils import (
    WorkLockError,
    delete_project,
    file_stamp,
    fmt_time,
    log,
    project_disk_usage,
    read_json,
    read_optional_json,
    require_json_type,
    resolve_project_dir,
    set_ffmpeg,
    work_lock,
    write_json,
)

ROOT = Path(__file__).resolve().parent.parent
QC_PAUSE_MARKER = "[VietDub:waiting_qc]"
PROGRESS_MARKER = "[VietDub:progress]"
STAGE_HELP = {
    "download": "1. tải video", "separate": "2. tách nhạc nền", "asr": "3. nhận dạng", "segment": "4. gom câu",
    "translate": "5. kiểm tra bản dịch", "tts": "6. đọc tiếng Việt",
    "align": "căn thời gian", "mix": "7. trộn và xuất",
}
STAGE_NAMES = list(STAGE_HELP)


@dataclass
class Stage:
    name: str
    inputs: list[Path]
    outputs: list[Path]
    fingerprint: object
    run: Callable[[], dict | None]
    enabled: bool = True
    backup: list[Path] = field(default_factory=list)


def _sig(path: Path) -> list | str:
    try:
        return file_stamp(path)
    except OSError:
        return "missing"


def _stamp(stage: Stage, root: Path) -> dict:
    cfg_hash = hashlib.sha256(json.dumps(stage.fingerprint, sort_keys=True, ensure_ascii=False,
                                         default=str).encode()).hexdigest()[:16]
    return {"config": cfg_hash, "inputs": {_rel(p, root): _sig(p) for p in stage.inputs}}


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


# ---------------------------------------------------------------- cấu hình

PROJECT_CFG_KEYS = ("mode", "voice", "original_volume", "background_volume", "weak_background_volume",
                    "style", "dynamic_timeline", "prosody_enabled", "natural_reading")


def _project_settings(work: Path) -> dict:
    data = read_optional_json(work / "project.json", {})
    return require_json_type(data, dict, "project.json phải chứa một đối tượng cấu hình.")


def _known_settings(data: dict) -> dict:
    return {k: data[k] for k in PROJECT_CFG_KEYS if data.get(k) is not None}


def load_project_config(work: Path) -> dict:
    """Đọc các thiết lập riêng mà phiên bản này hỗ trợ."""
    return _known_settings(_project_settings(work))


def save_project_config(work: Path, updates: dict) -> dict:
    """Lưu cấu hình riêng theo từng video vào work/<id>/project.json."""
    data = _project_settings(work)
    cur = _known_settings(data)
    for k in PROJECT_CFG_KEYS:
        if k in updates:
            if updates[k] is None or updates[k] == "":
                cur.pop(k, None)
            else:
                cur[k] = updates[k]
    extra = {k: v for k, v in data.items() if k not in PROJECT_CFG_KEYS}
    write_json(work / "project.json", {**extra, **cur})
    return cur


def apply_project_config(cfg: dict, work: Path, args=None, *, overrides: dict | None = None,
                         persist: bool = True) -> dict:
    """Ưu tiên cờ dòng lệnh rồi tới project.json. Các lệnh chỉ xem dùng persist=False."""
    proj = load_project_config(work) if overrides is None else overrides
    explicit_mode = bool(getattr(args, "mode", None))
    explicit_voice = bool(getattr(args, "voice", None))
    explicit_style = bool(getattr(args, "style", None))

    if not explicit_mode and proj.get("mode") in ("long_tieng", "thuyet_minh"):
        cfg["mode"] = proj["mode"]
    if not explicit_voice and proj.get("voice"):
        cfg.setdefault("tts", {}).setdefault("vieneu", {})["voice"] = str(proj["voice"])
    if not explicit_style and proj.get("style"):
        cfg.setdefault("translate", {})["style"] = proj["style"]
    if "dynamic_timeline" in proj:
        cfg.setdefault("align", {})["dynamic_timeline"] = proj["dynamic_timeline"]
    if "prosody_enabled" in proj:
        cfg.setdefault("prosody", {})["enabled"] = proj["prosody_enabled"]
    if "natural_reading" in proj:
        if proj["natural_reading"]:
            cfg.setdefault("tts", {})["natural_reading"] = True
        else:
            cfg.get("tts", {}).pop("natural_reading", None)
    mix_cfg = cfg.setdefault("mix", {})
    for key in ("original_volume", "background_volume", "weak_background_volume"):
        if proj.get(key) is not None:
            mix_cfg[key] = float(proj[key])

    to_save: dict = {}
    if explicit_mode:
        to_save["mode"] = cfg["mode"]
    if explicit_voice:
        to_save["voice"] = cfg["tts"]["vieneu"]["voice"]
    if explicit_style:
        to_save["style"] = cfg["translate"]["style"]
    if persist and to_save:
        save_project_config(work, to_save)
    return cfg


def _merge_config(base: dict, overrides: dict) -> dict:
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge_config(base[key], value)
        else:
            base[key] = value
    return base


def read_config(path: Path) -> dict:
    """Giữ tương thích với YAML đơn. Tệp nâng cao nằm cạnh cấu hình chính."""
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    advanced = cfg.pop("advanced_config", None)
    if advanced:
        defaults = yaml.safe_load((path.parent / advanced).read_text(encoding="utf-8")) or {}
        return _merge_config(defaults, cfg)
    return cfg


def load_config(path: Path, args) -> dict:
    cfg = read_config(path)
    for key in ("download", "asr", "segment", "translate", "tts", "align", "prosody", "separate", "mix"):
        cfg.setdefault(key, {})
    cfg.setdefault("mode", "long_tieng")
    if not cfg["tts"].get("natural_reading"):
        cfg["tts"].pop("natural_reading", None)  # Giữ cache cũ khi tính năng tắt.
    if getattr(args, "mode", None):
        cfg["mode"] = args.mode
    if getattr(args, "voice", None):
        cfg["tts"].setdefault("vieneu", {})["voice"] = args.voice
    if getattr(args, "style", None):
        cfg["translate"]["style"] = args.style
    if cfg["mode"] not in ("thuyet_minh", "long_tieng"):
        raise SystemExit(f"mode không hợp lệ: {cfg['mode']} (thuyet_minh | long_tieng)")
    return cfg


def setup_env(cfg: dict) -> None:
    # deno (cho yt-dlp) và các công cụ cài bằng pip nằm trong thư mục Scripts của venv
    scripts = sysconfig.get_path("scripts")
    if scripts and scripts not in os.environ.get("PATH", ""):
        os.environ["PATH"] = scripts + os.pathsep + os.environ.get("PATH", "")
    ff = cfg.get("ffmpeg")
    set_ffmpeg(str((ROOT / ff).resolve()) if ff and not Path(ff).is_absolute() and (ROOT / ff).exists() else ff)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def setup_logging(verbose: bool, logfile: Path | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    failed_closes = 0
    for old_h in list(log.handlers):
        try:
            old_h.close()
        except Exception:  # noqa: BLE001
            failed_closes += 1
    log.handlers.clear()
    log.setLevel(logging.DEBUG)  # file log luôn ghi đủ chi tiết lỗi; màn hình chỉ in chi tiết khi -v
    h = logging.StreamHandler(sys.stdout)
    h.setLevel(logging.DEBUG if verbose else logging.INFO)
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    log.addHandler(h)
    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        fh.setLevel(logging.DEBUG)
        log.addHandler(fh)
    log.propagate = False
    if failed_closes:
        log.debug("Không đóng được %d bộ ghi nhật ký trước đó.", failed_closes)


# ---------------------------------------------------------------- pipeline

def _require_manual_translation(work: Path) -> None:
    raise RuntimeError(
        f"Chưa có bản dịch thủ công ở {work / 'translated.json'}.\n"
        f"  1) Xuất prompt: python -m dub export-translate \"{work.name}\" --clip\n"
        f"  2) Dán sang ChatGPT rồi dán JSON trả về vào {work / 'manual' / 'reply.txt'}\n"
        f"  3) Nhập & chạy: python -m dub import-translate \"{work.name}\" --run"
    )


def _tts_fingerprint(cfg: dict) -> dict:
    from dub.tts import SEED_VERSION, voice_runtime

    pr = cfg.get("prosody") or {}
    keys = ("enabled", "adaptive_temperature", "temp_delta_excited", "temp_delta_calm")
    if "contextual" in pr:
        keys += ("contextual",)
    result = {"tts": cfg["tts"], "prosody_temp": {k: pr.get(k) for k in keys},
              "voice_runtime": voice_runtime(cfg["tts"])}
    if cfg["tts"].get("vieneu", {}).get("seed") is not None:
        result["seed_version"] = SEED_VERSION
    if cfg["tts"].get("natural_reading"):
        from dub.rhythm import VERSION
        result["rhythm"] = VERSION
        result["boundaries"] = {k: v for k, v in cfg.get("align", {}).items()
                                if k.startswith("scene_") or k in ("anchor_pause", "dynamic_timeline")}
    return result


@lru_cache(maxsize=128)
def _legacy_timing(directory: Path, tts_config: str, exact_match: bool,
                   file_stamps: str) -> tuple[int, float | None, list | None]:
    """Chỉ giữ số đo trong RAM. Khóa thay đổi khi một đầu vào của phép đối chiếu đổi."""
    from dub.timing import fit_timing, measured_rate, timing_samples
    from dub.tts import verified_legacy_samples

    idx = read_json(directory / "index.json")
    if not exact_match:
        idx = verified_legacy_samples(directory.parent, json.loads(tts_config), ROOT, idx)
    clean = timing_samples(idx)
    rate = measured_rate(clean)
    return len(clean), rate, fit_timing(clean.values(), rate) if rate else None


def translation_timing(work: Path, cfg: dict) -> dict:
    """Ước lượng trước khi đọc, chỉ học từ đúng giọng. Align vẫn đo lại trên audio mới."""
    from dub.timing import combine_profiles, fit_timing
    from dub.translate import IPA_FILE

    ac = cfg.get("align") or {}
    v = (cfg.get("tts") or {}).get("vieneu") or {}
    if ac.get("syllables_per_second") or not v.get("voice"):
        return ac
    voice = v["voice"]
    rates = []
    profiles = []
    legacy_config = _stamp(Stage("tts", [], [], _tts_fingerprint(cfg), lambda: None), work.parent)["config"]
    tts_config = json.dumps(cfg["tts"], sort_keys=True, default=str)
    for directory in work.parent.glob("*/tts"):
        path = directory / "rate.json"
        try:
            if path.is_file():
                profile = read_json(path)
                if (profile.get("voice"), profile.get("mode")) != (voice, "v3turbo"):
                    continue
                samples, rate = int(profile["samples"]), float(profile["rate"])
                timing = profile.get("timing")
                if "timing" not in profile and samples >= 20 and 2 <= rate <= 8 and (directory / "index.json").is_file():
                    timing = fit_timing(read_json(directory / "index.json").values(), rate)
            else:
                # Dự án cũ chưa có rate.json. Không đoán giọng dựa theo tên thư mục.
                stages = read_json(directory.parent / "stages.json")
                exact = stages.get("tts", {}).get("config") == legacy_config
                files = (directory / "index.json", directory / "legacy_ipa.json", ROOT / IPA_FILE,
                         directory.parent / "phonemes.json", directory.parent / "prosody.json")
                samples, rate, timing = _legacy_timing(directory, tts_config, exact, str([_sig(p) for p in files]))
            if samples >= 10 and rate and 2.0 <= rate <= 8.0:
                rates.append(rate)
                profiles.append(timing)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue  # Một dự án cũ bị lỗi không được ảnh hưởng dự án đang dịch.
    if rates:
        return {**ac, "syllables_per_second": round(statistics.median(rates), 3), **combine_profiles(profiles)}
    return ac


def _asr_ran_on_audio(work: Path) -> bool:
    """True khi khâu ASR đã hoàn thành trên audio.wav (trước khi tách stems/vocals.wav)."""
    if not (work / "asr.json").is_file():
        return False
    asr_data = read_optional_json(work / "asr.json", None)
    if isinstance(asr_data, dict) and asr_data.get("audio_source") == "audio.wav":
        return True
    if _vad_source(work) == "audio.wav":
        return True
    stamps = read_optional_json(work / "stages.json", None)
    if isinstance(stamps, dict) and isinstance(stamps.get("asr"), dict):
        inputs = stamps["asr"].get("inputs") or {}
        if inputs and not any(Path(k).name == "vocals.wav" for k in inputs):
            return True
    return False


def _vad_source(work: Path) -> str | None:
    vad_data = read_optional_json(work / "vad.json", None)
    return vad_data.get("source") if isinstance(vad_data, dict) else None


def build_stages(source: str, work: Path, cfg: dict) -> list[Stage]:
    from dub import (
        align,
        asr,
        download,
        exports,
        mix,
        segment,
        separate,
        subtitles,
        translate,
        tts,
    )

    t = cfg["tts"]
    pr = cfg.get("prosody") or {}
    align_fingerprint = {"align": cfg["align"], "tts": t, "prosody": pr}
    if cfg["align"].get("dynamic_timeline") and cfg["align"].get("smart_pause"):
        from dub.timeline import PAUSE_VERSION
        align_fingerprint["pause_version"] = PAUSE_VERSION
    if pr.get("enabled", True) and pr.get("contextual", True):
        from dub.prosody import CONTOUR_VERSION
        align_fingerprint["contour"] = CONTOUR_VERSION
    from dub import emphasis
    if t.get("natural_reading") or any(r.get("emphasis") for r in read_optional_json(work / "translated.json", [])):
        align_fingerprint["emphasis"] = emphasis.VERSION
    if t.get("natural_reading"):
        from dub.rhythm import VERSION
        align_fingerprint["rhythm"] = VERSION
    mode = cfg["mode"]
    from dub import bilingual
    tts_dict_files = [ROOT / translate.IPA_FILE, work / "phonemes.json", Path(bilingual.__file__)]
    spoken = [work / "shortened.json"] if (work / "shortened.json").is_file() else []
    stems = [work / "stems" / "vocals.wav", work / "stems" / "no_vocals.wav"]
    asr_inputs = [work / "audio.wav"]
    if cfg["asr"].get("use_vocals", True) and stems[0].exists() and not _asr_ran_on_audio(work):
        asr_inputs.append(stems[0])
    if cfg["asr"].get("use_human_subtitles", True) and (work / "subs_en.vtt").exists():
        asr_inputs.append(work / "subs_en.vtt")
    vad_inputs = [work / "vad.json"] if (work / "vad.json").is_file() else []
    seg_inputs = [work / "asr.json", *vad_inputs]
    timing_inputs = [work / "sentences.json"]
    if cfg["align"].get("dynamic_timeline") and cfg["align"].get("scene_detect", True):
        timing_inputs.append(work / "video.mp4")
    if pr and pr.get("enabled", True):
        timing_inputs.append(work / "audio.wav")
        if (mode == "long_tieng" or stems[0].is_file()) and _vad_source(work) != "audio.wav":
            timing_inputs.append(stems[0])
    tts_timing = timing_inputs if pr and pr.get("enabled", True) and pr.get("adaptive_temperature", True) else []
    # Cùng một video gọi bằng link đầy đủ, youtu.be hay mã video (Web UI) đều cho cùng dấu vân tay
    local = Path(source).expanduser().resolve() if download.is_local(source) else None
    src_key = str(local) if local else work.name
    return [
        Stage("download", [local] if local else [], [work / "video.mp4", work / "audio.wav", work / "meta.json"],
              {"src": src_key, "fmt": cfg["download"].get("format"), "subs": cfg["download"].get("subtitles")},
              lambda: download.run(source, work, cfg["download"])),
        Stage("separate", [work / "audio.wav"], stems, cfg["separate"],
              lambda: separate.run(work, cfg["separate"]), enabled=mode == "long_tieng"),
        Stage("asr", asr_inputs, [work / "asr.json"],
              {k: v for k, v in cfg["asr"].items() if k != "device"},
              lambda: asr.run(work, cfg["asr"])),
        Stage("segment", seg_inputs, [work / "sentences.json"], cfg["segment"],
              lambda: segment.run(work, cfg["segment"]), backup=[work / "sentences.json"]),
        Stage("translate", [work / "sentences.json"], [work / "translated.json"], {},
              lambda: _require_manual_translation(work)),
        Stage("tts", [work / "translated.json", *spoken, *tts_dict_files, *vad_inputs, *tts_timing], [work / "tts" / "index.json"],
              _tts_fingerprint(cfg),
              lambda: tts.run(work, t, ROOT, cfg_prosody=pr, cfg_align=cfg["align"])),
        Stage("align", [work / "translated.json", work / "tts" / "index.json", work / "meta.json",
                        *spoken, *vad_inputs, *timing_inputs],
              [work / "timeline.json", work / "qc_report.json"], align_fingerprint,
              lambda: align.run(work, cfg["align"], t, ROOT, cfg_prosody=pr)),
        Stage("mix", [work / "timeline.json", work / "video.mp4", work / "audio.wav", work / "translated.json"]
              + (stems[1:] if mode == "long_tieng" else []),
              exports.outputs(work, mode == "long_tieng" and cfg["mix"].get("export_background", True)),
              {"mix": cfg["mix"], "mode": mode, "subtitle_layout": subtitles.LAYOUT_VERSION,
               "background_version": mix.BACKGROUND_VERSION if mode == "long_tieng" else None,
               "prosody_energy": {k: pr.get(k) for k in ("enabled", "transfer_energy", "energy_strength", "max_energy_db")}},
              lambda: mix.run(work, cfg["mix"], mode, cfg_prosody=pr)),
    ]


def tts_changes(work: Path, cfg: dict, rows: list[dict], *, check_keys: bool = False) -> set[int]:
    """Kiểm tra WAV mà không nạp mô hình. Khóa chỉ tính các mục IPA dùng trong từng câu."""
    from dub import tts
    from dub.vad import with_pauses

    index_path = work / "tts/index.json"
    index = read_optional_json(index_path, {})
    index_time = index_path.stat().st_mtime_ns if index else 0
    short = read_optional_json(work / "shortened.json", {})
    if cfg["tts"].get("natural_reading") or check_keys:
        rows = with_pauses(work, rows)
    changed = set()
    for row in rows:
        sid = row["id"]
        item = index.get(str(sid), {})
        # Các dự án cũ chưa ghi phiên bản chuẩn hóa số. Chỉ đọc lại câu thực sự đổi.
        spoken = tts.speech_input(row, short, cfg["tts"])
        if any(c.isdecimal() for c in spoken) and item.get("text") != tts.normalize_bilingual(spoken):
            changed.add(sid)
        if (not tts.qc_complete(item, cfg["tts"].get("qc", {}))
                or not tts.current_wav(work / "tts" / f"{sid:04d}.wav", item, index_time)):
            changed.add(sid)
    if check_keys:
        synth = tts.Synth(cfg["tts"], ROOT, work)
        pr = cfg.get("prosody", {})
        segments = {}
        if pr and pr.get("enabled", True) and pr.get("adaptive_temperature", True):
            saved = read_optional_json(work / "prosody.json", {})
            segments = saved.get("segments", {})
            if cfg["tts"].get("natural_reading") or saved.get("sig", {}).get("natural_reading"):
                from dub.timeline import prepare_timing_rows
                prepared = prepare_timing_rows(work, rows, cfg["align"], save=False, cached_only=True)
                segments = tts.prosody_segments(work, prepared, short, cfg["tts"], pr,
                                                 save=False, cached_only=True) or segments
        for job in tts.build_jobs(synth, rows, short, segments):
            item = index.get(str(job["id"]), {})
            if (item.get("key") != synth._key(job["text"], 1.0, job.get("temperature"))
                    or item.get("qc_key", synth.qc_key) != synth.qc_key):
                changed.add(job["id"])
    return changed


def _legacy_timing_inputs(stage: Stage, work: Path, stored: dict, stamp: dict) -> bool:
    """Nhận diện đúng bộ đầu vào trước khi bổ sung phụ thuộc nhịp và ngữ điệu."""
    if stage.name not in ("tts", "align") or stored.get("config") != stamp["config"]:
        return False
    names = {"sentences.json", "video.mp4", "audio.wav", "stems/vocals.wav"}
    if stage.name == "align":
        names.add("meta.json")
    extra = {_rel(work / name, work.parent) for name in names} & stamp["inputs"].keys()
    if not extra or stored.get("inputs") != {k: v for k, v in stamp["inputs"].items() if k not in extra}:
        return False
    # Không nâng cấp dấu vân tay trên đĩa. Tệp thêm vào sau lần dựng vẫn phải chạy lại.
    oldest_output = min(p.stat().st_mtime_ns for p in stage.outputs)
    return all(isinstance(sig := stamp["inputs"][k], list) and sig[1] <= oldest_output for k in extra)


def stage_problem(stage: Stage, work: Path, cfg: dict, stored: dict | None,
                  stamp: dict) -> tuple[str, set[int]]:
    """Cùng phép đối chiếu khi xem dự án và khi chạy CLI. Không ghi lại dấu vân tay."""
    from dub import exports, sync

    if not all(p.is_file() for p in stage.outputs):
        return "Thiếu tệp kết quả", set()
    if not stored:
        return "Chưa có thông tin đối chiếu", set()
    reason = ""
    if stamp["config"] != stored.get("config"):
        reason = "Thiết lập đã thay đổi"
    elif stamp != stored:
        reason = "Dữ liệu đầu vào đã thay đổi"
    legacy_timing = bool(reason) and _legacy_timing_inputs(stage, work, stored, stamp)
    if stage.name == "tts":
        rows = read_json(work / "translated.json")
        changed = tts_changes(work, cfg, rows, check_keys=bool(reason))
        if changed:
            return f"Cần đọc hoặc kiểm tra lại {len(changed)} câu", changed
        if legacy_timing:
            reason = ""
        if reason and stamp["config"] == stored.get("config"):
            def without_ipa(s):
                return {k: v for k, v in s.get("inputs", {}).items()
                        if Path(k).name not in ("phonemes.json", "phonemes_en.csv", "bilingual.py")}
            if without_ipa(stamp) == without_ipa(stored):
                reason = ""
    elif stage.name == "align" and (not reason or legacy_timing):
        try:
            sync.validate_timeline(work, read_json(work / "translated.json"), read_json(work / "timeline.json"),
                                   float(read_json(work / "meta.json")["duration"]), True)
            reason = ""
        except (ValueError, KeyError, OSError) as exc:
            reason = str(exc)
    elif stage.name == "mix" and not reason and not exports.current(work, stage.outputs):
        reason = "Bộ tệp xuất đã thay đổi"
    return reason, set()


def _legacy_download_ok(stored: dict | None, stage: Stage, work_root: Path, source: str, work: Path) -> bool:
    """Dấu vân tay khâu tải kiểu cũ chứa nguyên chuỗi nguồn người dùng gõ (link hoặc mã video).

    Chấp nhận nếu nó khớp với một cách gọi khác của cùng video, để dự án cũ không phải tải,
    tách nhạc và nhận dạng lại chỉ vì đổi cách gọi nguồn."""
    from dub import download

    if not stored or stage.inputs or download.is_local(source) or len(work.name) != 11:
        return False
    cands = {source, work.name, f"https://www.youtube.com/watch?v={work.name}", f"https://youtu.be/{work.name}"}
    meta_p = work / "meta.json"
    if meta_p.exists():
        try:
            meta = read_json(meta_p)
            url = meta.get("url")
        except (OSError, ValueError, AttributeError):
            return False
        if download.local_origin(meta):
            return False
        if url and (match := download.YT_ID.search(str(url))) and match[1] == work.name:
            cands.add(str(url))
    return any(
        _stamp(replace(stage, fingerprint={**stage.fingerprint, "src": src}), work_root) == stored
        for src in cands
    )


def _project_work(cfg: dict, source: str) -> Path:
    from dub.download import video_id
    from dub.utils import PROJECT_ID_RE

    root = (ROOT / cfg.get("work_dir", "work")).resolve()
    source = str(source)
    if PROJECT_ID_RE.fullmatch(source) and not source.startswith("_") and (root / source).is_dir():
        return resolve_project_dir(root, source)
    target = root / video_id(source)
    if target.is_symlink() or target.resolve().parent != root:
        raise ValueError("Thư mục dự án không hợp lệ.")
    if not PROJECT_ID_RE.fullmatch(target.name) or target.name.startswith(("_", "-")):
        raise ValueError(f"Mã dự án không hợp lệ: {target.name!r}")
    if target.exists():
        return resolve_project_dir(root, target.name)
    return target


@contextmanager
def _project_lock(work: Path, source: str):
    from dub.download import check_source
    from dub.sync import recover_project

    with work_lock(work):
        recover_project(work)
        check_source(source, work)
        yield


def _command_project(args) -> tuple[dict, Path]:
    """Chuẩn bị lệnh. Chỉ áp dụng và lưu tùy chọn riêng sau khi lấy khóa ghi."""
    cfg = load_config(Path(args.config).resolve(), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    return cfg, _project_work(cfg, args.source)


def run_pipeline(args) -> int:
    try:
        cfg, work = _command_project(args)
        work_root = (ROOT / cfg.get("work_dir", "work")).resolve()
        with _project_lock(work, args.source):
            apply_project_config(cfg, work, args, persist=False)
            return _run_pipeline_locked(args, cfg, work_root, work)
    except (WorkLockError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 1


def _studio_progress(work: Path, stage: str, *, exported: bool = False) -> None:
    if os.environ.get("VIETDUB_STUDIO") == "1":
        print(PROGRESS_MARKER + json.dumps({"project_id": work.name, "stage": stage, "exported": exported}),
              flush=True)


def _run_pipeline_locked(args, cfg: dict, work_root: Path, work: Path) -> int:
    setup_logging(args.verbose, work / "run.log")
    log.info("Thư mục làm việc: %s | chế độ: %s | TTS: VieNeu | dịch: thủ công", work, cfg["mode"])

    stamps_path = work / "stages.json"
    stamps = require_json_type(read_optional_json(stamps_path, {}), dict, "stages.json không hợp lệ.")
    redo = set(args.redo or [])
    if args.redo_from:
        redo |= set(STAGE_NAMES[STAGE_NAMES.index(args.redo_from):])
    from dub import download, exports

    source = args.source
    use_copy = False
    if source == work.name and not download.is_local(source):
        meta = read_optional_json(work / "meta.json", {})
        origin = download.local_origin(meta)
        if origin or (not meta.get("url") and (work / "video.mp4").is_file()):
            # Mở theo mã không phụ thuộc vị trí tệp gốc hay cấu hình yt-dlp.
            use_copy = "download" not in redo
            if not use_copy:
                if not origin or not origin.is_file():
                    raise ValueError("Không tìm thấy tệp gốc để nhập lại. Hãy dùng mã dự án để chạy tiếp.")
                source = str(origin)
                download.check_source(source, work)
    stages = build_stages(source, work, cfg)
    alignment_review = None
    t0 = time.time()
    for stage in stages:
        if not stage.enabled:
            continue
        _studio_progress(work, stage.name)
        if stage.name == "mix" and getattr(args, "review_qc", False):
            from dub.translate import export_qc_fix_prompt

            try:
                # Căn giờ vừa chạy đã tạo yêu cầu. Nếu dùng cache, kiểm tra lại dữ liệu hiện tại.
                fixes = alignment_review if alignment_review is not None else export_qc_fix_prompt(work, ROOT, cfg["align"])
            except (OSError, ValueError) as exc:
                log.error("%s", exc)
                return 1
            if fixes["count"]:
                if os.environ.get("VIETDUB_STUDIO") == "1":
                    print(QC_PAUSE_MARKER, flush=True)
                log.info('Tạm dừng trước khi trộn. Còn %d câu cần biên tập. Chạy python -m dub fix-qc "%s" --clip '
                         'để sửa lời. Chỉ có thể xuất khi lời đọc nằm trong thời lượng video.', fixes["count"], work.name)
                return 0
        if stage.name == "asr":
            if cfg["asr"].get("use_vocals", True) and ("asr" in redo or not _asr_ran_on_audio(work)):
                voc = work / "stems" / "vocals.wav"
                if voc.exists() and voc not in stage.inputs:
                    stage.inputs.append(voc)
            if cfg["asr"].get("use_human_subtitles", True):
                vtt = work / "subs_en.vtt"
                if vtt.exists() and vtt not in stage.inputs:
                    stage.inputs.append(vtt)
        if stage.name in ("segment", "tts", "align"):
            vad_p = work / "vad.json"
            if vad_p.exists() and vad_p not in stage.inputs:
                stage.inputs.append(vad_p)
        if stage.name in ("tts", "align"):
            pr = cfg.get("prosody") or {}
            voc = work / "stems" / "vocals.wav"
            need_voc = (pr.get("enabled", True) and _vad_source(work) != "audio.wav"
                        and (stage.name == "align" or pr.get("adaptive_temperature", True)))
            if need_voc and voc.is_file() and voc not in stage.inputs:
                stage.inputs.append(voc)
        stamp = _stamp(stage, work_root)
        have = all(p.exists() for p in stage.outputs)
        fresh = have and stamps.get(stage.name) == stamp
        if stage.name == "download" and use_copy:
            if not have:
                raise ValueError("Bản sao của dự án chưa đầy đủ. Hãy kiểm tra video.mp4, audio.wav và meta.json.")
            fresh = True
        if (not fresh and have and stage.name == "download"
                and _legacy_download_ok(stamps.get("download"), stage, work_root, source, work)):
            stamps["download"] = stamp  # nâng cấp dấu vân tay sang dạng mới, không tải lại
            write_json(stamps_path, stamps)
            fresh = True
        if stage.name in redo:
            fresh = False
        elif stage.name == "segment" and have and not fresh:
            from dub.source_review import protected_source

            if protected_source(work, read_json(work / "sentences.json")):
                log.warning("Giữ lời gốc đã sửa hoặc duyệt. Dùng --redo segment nếu muốn chia lại từ ASR.")
                fresh = True
        if stage.name == "translate" and have:
            from dub.translate import sync_manual

            try:
                sync_manual(work, ROOT, translation_timing(work, cfg), style=cfg["translate"].get("style"))
                fresh = True
            except (ValueError, KeyError, OSError) as exc:
                log.error("Chưa thể đọc bản dịch thủ công: %s", exc)
                return 1
        if stage.name in ("tts", "align", "mix") and stage.name not in redo:
            reason, _ = stage_problem(stage, work, cfg, stamps.get(stage.name), stamp)
            fresh = not reason
            if reason:
                log.info("Cần chạy %s. %s", STAGE_HELP[stage.name], reason)
        if fresh:
            log.info("— %s: đã có, bỏ qua", STAGE_HELP[stage.name])
        else:
            optional_names = {"phonemes.json"}
            missing = [p for p in stage.inputs
                       if not p.exists() and p.suffix not in (".csv", ".vtt") and p.name not in optional_names]
            if missing:
                log.error("Thiếu đầu vào cho khâu %s: %s", stage.name, ", ".join(map(str, missing)))
                return 1
            if stage.name == "segment" and have and (stage.name in redo or (work / "translated.json").is_file()):
                from dub.source_review import backup_edits
                backup_edits(work)
            for b in stage.backup:
                if b.exists():
                    shutil.copyfile(b, b.with_name(b.stem + ".prev" + b.suffix))
            log.info("▶ %s", STAGE_HELP[stage.name])
            ts = time.time()
            try:
                result = stage.run()
                if stage.name == "align":
                    alignment_review = result
                if stage.name == "mix" and result:
                    stage.outputs = list(result.values())
                    if not exports.current(work, stage.outputs):
                        raise ValueError("Chưa xác nhận được bộ tệp vừa xuất.")
            except KeyboardInterrupt:
                log.error("Đã dừng. Chạy lại cùng lệnh để tiếp tục từ khâu %s.", stage.name)
                return 130
            except Exception as exc:  # noqa: BLE001
                log.debug("Chi tiết lỗi", exc_info=True)
                log.error("Khâu %s lỗi: %s", stage.name, exc)
                log.error("Sửa lỗi rồi chạy lại cùng lệnh; các khâu đã xong sẽ được bỏ qua. Chi tiết: %s",
                          work / "run.log")
                return 1
            if stage.name == "asr" and cfg["asr"].get("use_vocals", True) and not _asr_ran_on_audio(work):
                voc = work / "stems" / "vocals.wav"
                if voc.exists() and voc not in stage.inputs:
                    stage.inputs.append(voc)
            stamps[stage.name] = _stamp(stage, work_root)
            write_json(stamps_path, stamps)
            log.info("  xong %s sau %s", stage.name, fmt_time(time.time() - ts))
        if stage.name == "download":
            # Chỉ lưu các cờ riêng khi đã có bộ nguồn dùng được.
            apply_project_config(cfg, work, args)
        if stage.name == "mix":
            video = exports.video_path(work)
            if video.is_file() and video.stat().st_size:
                _studio_progress(work, "mix", exported=True)
        if args.until and stage.name == args.until:
            log.info("Dừng sau khâu %s theo --until.", stage.name)
            return 0
    log.info("Hoàn tất sau %s. Kết quả: %s", fmt_time(time.time() - t0), work / "out")
    return 0


# ---------------------------------------------------------------- lệnh phụ

def cmd_check(args) -> int:
    cfg = load_config(Path(args.config), args)
    setup_env(cfg)
    setup_logging(False)
    ok = True

    def line(name: str, good: bool, detail: str) -> None:
        nonlocal ok
        ok &= good
        print(f"  [{'OK' if good else '!!'}] {name}: {detail}")

    print(f"Python {sys.version.split()[0]} ({sys.executable})")
    try:
        import torch

        cuda = torch.cuda.is_available()
        detail = f"torch {torch.__version__}"
        if cuda:
            p = torch.cuda.get_device_properties(0)
            detail += f", {p.name}, {p.total_memory / 2**30:.1f} GB VRAM"
        line("PyTorch CUDA", cuda, detail if cuda else detail + ", KHÔNG thấy GPU")
    except ImportError:
        line("PyTorch", False, "chưa cài")
    try:
        from dub.utils import ffmpeg_exe

        line("ffmpeg", True, ffmpeg_exe())
    except RuntimeError as exc:
        line("ffmpeg", False, str(exc))
    for mod in ("yt_dlp", "faster_whisper", "vieneu", "demucs", "fastapi", "uvicorn"):
        try:
            __import__(mod)
            line(mod, True, "đã cài")
        except Exception as exc:  # noqa: BLE001
            line(mod, False, f"lỗi import: {exc}")
    try:
        from faster_whisper.vad import get_speech_timestamps  # noqa: F401

        line("Silero VAD (faster_whisper.vad)", True, "sẵn sàng (ONNX)")
    except Exception as exc:  # noqa: BLE001
        line("Silero VAD", False, f"lỗi import: {exc}")
    try:
        from dub.prosody import has_rubberband

        rb = has_rubberband()
        if rb:
            line("FFmpeg rubberband (GĐ 7 cao độ bảo toàn formant)", True, "sẵn sàng")
        else:
            print("  [--] FFmpeg rubberband (GĐ 7 cao độ bảo toàn formant): không có (tùy chọn — sẽ fallback atempo)")
    except Exception as exc:  # noqa: BLE001
        print(f"  [--] FFmpeg rubberband: {exc} (tùy chọn — sẽ fallback atempo)")
    line("deno (yt-dlp cần để tải YouTube)", bool(shutil.which("deno")), shutil.which("deno") or "chưa có")
    try:
        from dub.utils import setup_cuda_dlls

        setup_cuda_dlls()
        import ctranslate2

        n = ctranslate2.get_cuda_device_count()
        line("CTranslate2 (Whisper) thấy GPU", n > 0, f"{n} GPU, ctranslate2 {ctranslate2.__version__}")
    except Exception as exc:  # noqa: BLE001
        line("CTranslate2", False, str(exc))
    line("Dịch thuật", True, "thủ công (export-translate / import-translate)")
    voice = cfg["tts"].get("vieneu", {}).get("voice") or "Hải Đăng"
    line("Giọng VieNeu", True, f"v3turbo — {voice} (xem tất cả: python -m dub voices)")
    print("Mọi thứ sẵn sàng." if ok else "Còn mục cần xử lý (đánh dấu !!).")
    return 0 if ok else 1


def cmd_voices(args) -> int:
    from dub.tts import list_vieneu_voices

    setup_logging(False)
    voices = list_vieneu_voices()
    if voices:
        print(f"VieNeu-TTS (v3turbo) — {len(voices)} giọng có sẵn (dùng --voice \"<Tên>\"):")
        for name, desc in voices:
            print(f"  - {name:<16} {desc}")
    else:
        print("VieNeu-TTS chưa cài hoặc không tìm thấy danh sách giọng.")
    return 0


def cmd_measure_rate(args) -> int:
    from dub.tts import measure_rate

    cfg = load_config(Path(args.config), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    rate = measure_rate(cfg["tts"], ROOT)
    log.info("Tốc độ đọc: %.2f âm tiết/giây. Điền %.2f vào align.syllables_per_second trong cấu hình.", rate, rate)
    return 0


def _copy_clipboard(text: str) -> bool:
    import subprocess

    try:
        if sys.platform == "win32":
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ("[Console]::InputEncoding=[Text.UTF8Encoding]::new($false); "
                 "Set-Clipboard -Value ([Console]::In.ReadToEnd())")],
                check=False, input=text, text=True, encoding="utf-8", capture_output=True,
            )
            return res.returncode == 0
        for cmd in (["pbcopy"], ["xclip", "-selection", "clipboard"], ["wl-copy"]):
            if shutil.which(cmd[0]):
                res = subprocess.run(cmd, check=False, input=text, text=True, encoding="utf-8", capture_output=True)
                return res.returncode == 0
    except OSError:
        return False
    return False


def cmd_review_source(args) -> int:
    from dub import source_review, translation_transaction
    from dub.translate import export_manual_prompt

    cfg, work = _command_project(args)
    if not (work / "sentences.json").exists():
        if args.preview or args.apply:
            log.error("Chưa có lời gốc. Chạy review-source trước.")
            return 1
        prep = argparse.Namespace(**vars(args), redo=[], redo_from=None, until="segment")
        if run_pipeline(prep):
            return 1
    try:
        with _project_lock(work, args.source):
            _studio_progress(work, "review-source")
            apply_project_config(cfg, work, args, persist=not args.preview)
            if not (args.preview or args.apply):
                result = source_review.export_prompt(work, cfg["align"])
                if args.clip:
                    _copy_clipboard(result["prompt_text"])
                log.info("① Dán %s vào ChatGPT/Claude. Lưu JSON vào %s rồi chạy review-source với --preview.",
                         result["prompt_path"], result["reply_path"])
                return 0
            reply = Path(args.reply) if args.reply else work / "manual/source_reply.txt"
            with translation_transaction.writing(work, group="source") if args.apply else nullcontext():
                result = source_review.review(work, reply.read_text(encoding="utf-8-sig"),
                                              apply=args.apply, selected=args.ids)
                if args.apply:
                    prompt, _ = export_manual_prompt(work, ROOT, translation_timing(work, cfg),
                                                     style=cfg["translate"].get("style"))
            log.info("Ngữ cảnh · %s", result["context"])
            for e in result["edits"]:
                log.info("#%s [%s] %s %s · %s → %s · %s", e["id"], fmt_time(e["start"]),
                         "Cần nghe lại" if e["listen"] else "", e["action"], e["original"],
                         e.get("text", "—"), e["reason"])
            if args.apply:
                if args.clip:
                    _copy_clipboard(prompt.read_text(encoding="utf-8"))
                log.info("Đã duyệt các ID %s. Prompt ② nằm ở %s.", result["selected"], prompt)
            else:
                log.info("Chưa ghi thay đổi. --apply chỉ nhận sửa chữ có căn cứ. Dùng --apply --ids 1 3 để tự chọn.")
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    return 0


def cmd_export_translate(args) -> int:
    from dub.translate import export_manual_prompt, pending_translation, prompt_parts
    from dub.translation_parts import remaining

    if getattr(args, "part_size", None) is not None and not 1 <= args.part_size <= 500:
        setup_logging(False)
        log.error("Số câu mỗi phần phải từ 1 đến 500.")
        return 1

    prep = argparse.Namespace(**vars(args), redo=[], redo_from=None, until="segment")
    rc = run_pipeline(prep)
    if rc != 0:
        return rc
    cfg = load_config(Path(args.config).resolve(), prep)
    work = _project_work(cfg, args.source)
    try:
        from dub import translation_transaction

        with _project_lock(work, args.source):
            _studio_progress(work, "export-translate")
            apply_project_config(cfg, work)
            timing = translation_timing(work, cfg)
            style = cfg["translate"].get("style")
            with translation_transaction.writing(work, group="prompt"):
                prompt_path, reply_path = export_manual_prompt(work, ROOT, timing, style=style)
            pending = read_json(work / "manual/source.json").get("pending", [])
            sentences = read_json(work / "sentences.json")
            saved = pending_translation(work, sentences)
            n_sents = len(remaining(saved)) if saved else len(pending) or len(sentences)
            if getattr(args, "part_size", None) is not None:
                parts = prompt_parts(work, ROOT, timing, style, args.part_size)
                folder = work / "manual/parts" / str(time.time_ns())
                folder.mkdir(parents=True)
                for i, part in enumerate(parts, 1):
                    (folder / f"{i:03d}.txt").write_text(part["prompt_text"], encoding="utf-8")
                prompt_path = folder / "001.txt"
                log.info("Đã chia %d câu thành %d phần tại %s. Gửi từng tệp riêng.", n_sents, len(parts), folder)
                n_sents = len(parts[0]["ids"])
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    copied = _copy_clipboard(prompt_path.read_text(encoding="utf-8")) if args.clip else False
    fmt_lbl = "IPA cho VieNeu-TTS"
    log.info("Đã xuất prompt thủ công (%d câu, định dạng %s): %s%s", n_sents, fmt_lbl, prompt_path,
             " (đã copy vào clipboard!)" if copied else "")
    log.info("Bước tiếp theo:")
    log.info("  1) Dán (hoặc đính kèm) %s vào ChatGPT.", prompt_path)
    log.info("  2) Thay nội dung %s bằng JSON trả về.", reply_path)
    log.info("  3) Chạy tiếp: python -m dub import-translate \"%s\" --run", args.source)
    return 0


def _confirm_legacy_translation(sentences, got, delivery, phonemes):
    print("Phản hồi cũ thiếu source_id. Hãy kiểm tra từng cặp lời gốc và lời Việt trước khi nhập.")
    for row in sentences:
        sid = row["id"]
        if sid in got:
            tone = delivery.get(str(sid))
            print(f"#{sid}  {row['text']}\n    {got[sid]}" + (f" [{tone}]" if tone else ""))
    for term, ipa in phonemes.items():
        print(f"IPA  {term} → {ipa}")
    try:
        return input("Gõ NHAP để xác nhận đúng video và bản dịch, hoặc Enter để hủy. ").strip() == "NHAP"
    except EOFError:
        return False


def _run_after_import(args, *, redo=()) -> int:
    """Cả lượt ② và ③ đều phải kiểm tra QC trước khi trộn."""
    return run_pipeline(argparse.Namespace(
        config=args.config, verbose=args.verbose, voice=args.voice, mode=args.mode,
        source=args.source, redo=list(redo), redo_from=None, until=None, review_qc=True,
    ))


def cmd_import_translate(args) -> int:
    from dub.translate import import_manual_reply

    cfg, work = _command_project(args)
    if not (work / "sentences.json").exists():
        log.error("Chưa thấy %s. Hãy chạy 'python -m dub export-translate \"%s\"' trước.",
                  work / "sentences.json", args.source)
        return 1
    try:
        with _project_lock(work, args.source):
            apply_project_config(cfg, work, args, persist=False)
            res = import_manual_reply(
                work, ROOT,
                reply_path=Path(args.reply) if args.reply else None,
                confirm_legacy=_confirm_legacy_translation if args.legacy else None,
                tts_cfg=cfg["tts"],
                align_cfg=translation_timing(work, cfg),
                style=cfg["translate"].get("style"),
            )
            apply_project_config(cfg, work, args)
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1

    if res.get("duplicate"):
        log.info("Phần này đã được nhập. Giữ nguyên bản dịch và IPA hiện tại.")
        return 0
    if not res["ok"]:
        miss = res["missing"]
        log.error("Thiếu %d/%d câu trong reply (id: %s%s).", len(miss), res["total"],
                  ", ".join(map(str, miss[:20])), "..." if len(miss) > 20 else "")
        log.error("Đã xuất riêng các câu thiếu vào: %s", res["missing_file"])
        log.error("Đã lưu phần hợp lệ. Hãy hỏi bổ sung, dán JSON mới vào %s rồi chạy lại.",
                  Path(args.reply) if args.reply else (work / "manual" / "reply.txt"))
        return 1

    log.info("Đã nhập đủ %d câu dịch -> %s (xem nhanh: %s).",
             res["total"], res["translated_path"], work / "out" / "vi_nhap.srt")
    if res.get("phonemes_count"):
        log.info("Đã lưu %d phiên âm IPA tiếng Anh riêng cho video -> %s.",
                 res["phonemes_count"], res["phonemes_path"])
    lf = res.get("length_fix") or {}
    if lf.get("short") or lf.get("long"):
        log.info("Dự báo trước khi đọc có %d câu ngắn và %d câu dài. Chờ QC trên WAV để quyết định sửa.",
                 len(lf["short"]), len(lf["long"]))
        if lf["short"]:
            log.info("Câu có nguy cơ dư khoảng lặng: %s", ", ".join(f"#{i}" for i in lf["short"]))
        if res["over_budget"]:
            log.debug("Các câu có thể vượt tốc độ tối đa: %s", [r["id"] for r in res["over_budget"]])
    val = res.get("validation") or {}
    if val.get("summary"):
        log.warning("Kiểm tra tự động (Python) phát hiện %d cảnh báo:", int(val.get("warning_count", 0)))
        for line in val["summary"]:
            log.warning("  - %s", line)
    if args.run:
        return _run_after_import(args)
    log.info("Kiểm tra phát âm thuật ngữ: python -m dub audit-terms \"%s\"", args.source)
    log.info("Chạy tiếp để xuất video: python -m dub \"%s\"", args.source)
    return 0


def cmd_audit_terms(args) -> int:
    from dub.tts import audit_terms

    cfg, work = _command_project(args)
    try:
        with _project_lock(work, args.source):
            apply_project_config(cfg, work, args, persist=False)
            report = audit_terms(work, ROOT, cfg["tts"], preview=bool(args.preview))
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1

    items = report["items"]
    print(f"Kiểm toán thuật ngữ tiếng Anh ({work.name}): {report['total_terms']} thuật ngữ, {report['flagged']} mục cần chú ý.")
    for it in items:
        mark = "!!" if it["flags"] else ("OK" if it["in_dict"] else "--")
        ipa_str = " | ".join(it["ipas"]) if it["ipas"] else "(chưa có sea-g2p)"
        note = f"  <-- {', '.join(it['flags'])}" if it["flags"] else ""
        forms_str = "/".join(it["forms"]) if len(it["forms"]) > 1 else it["term"]
        print(f"  [{mark}] {forms_str:<24} (x{it['count']:<2}) -> {ipa_str}{note}")
    print(f"Chi tiết đã lưu: {work / 'terms_audit.json'}")
    if report.get("preview_path"):
        print(f"File nghe thử thuật ngữ: {report['preview_path']}")
    elif items and report["flagged"]:
        print(f"Gợi ý: sửa IPA cho các mục [!!] trong {work / 'phonemes.json'} (hoặc dub/assets/phonemes_en.csv), "
              f"hoặc chạy thêm --preview để nghe thử.")
    return 0


def cmd_qc_report(args) -> int:
    cfg, work = _command_project(args)
    try:
        if not args.recompute and (work / "qc_report.json").is_file():
            from dub.download import check_source
            check_source(args.source, work)
            return _qc_report(args, cfg, work, cached=True)
        with _project_lock(work, args.source):
            return _qc_report(args, cfg, work, cached=False)
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1


def _qc_report(args, cfg: dict, work: Path, *, cached: bool) -> int:
    from dub.qc import build_report, format_qc_summary

    apply_project_config(cfg, work, args, persist=False)
    qc_path = work / "qc_report.json"
    tl_path = work / "timeline.json"
    tr_path = work / "translated.json"
    if not tr_path.exists() or not tl_path.exists():
        log.error("Chưa có dữ liệu timeline/bản dịch tại %s. Hãy chạy pipeline ít nhất tới khâu align.", work)
        return 1
    rows = read_json(tr_path)
    from dub.sync import require_current_qc
    require_current_qc(work, cfg, recompute=not cached)
    by_id = {r["id"]: r for r in rows}
    if cached:
        report = read_json(qc_path)
    else:
        from dub.tts import effective_text
        from dub.vad import with_pauses

        tl = read_json(tl_path)
        idx = read_optional_json(work / "tts/index.json", {})
        shortened = read_optional_json(work / "shortened.json", {})
        spoken = [{**r, "vi": effective_text(r, shortened)} for r in rows]
        meta = read_optional_json(work / "meta.json", {})
        report = build_report(work, tl, with_pauses(work, spoken), idx, float(meta.get("duration") or 0),
                              cfg["align"], cfg["tts"], cfg.get("prosody"))
        write_json(qc_path, report)
        if not (work / "manual/qc_request.json").exists():
            from dub.translate import export_qc_fix_prompt
            try:
                export_qc_fix_prompt(work, ROOT, cfg["align"])
            except (ValueError, OSError) as exc:
                log.warning("Chưa có yêu cầu biên tập mới. %s", exc)
    print(f"Báo cáo QC tự động ({work.name}):")
    print(format_qc_summary(report, by_id=by_id, limit=10000 if args.all else 20))
    if (work / "anchors.json").exists():
        anc = read_json(work / "anchors.json")
        print(f"GĐ 6 (Dynamic Timeline): {len(anc.get('scene_times', []))} chuyển cảnh, "
              f"{len(anc.get('anchor_ids', []))} mốc anchor, {report.get('borrowed_count', 0)} câu mượn thời gian.")
    if (work / "prosody.json").exists():
        pr = read_json(work / "prosody.json")
        base = pr.get("baseline", {})
        sc = pr.get("style_counts", {})
        print(f"GĐ 7 (Prosody Transfer): F0 chuẩn {base.get('median_f0_hz', 0)} Hz, năng lượng {base.get('median_energy_db', 0)} dBFS | "
              f"nhấn mạnh: {sc.get('excited', 0)}, hỏi: {sc.get('question', 0)}, trầm: {sc.get('calm', 0)}, thường: {sc.get('neutral', 0)}.")
    print(f"Chi tiết đầy đủ: {qc_path}")
    if report.get("failed"):
        print(f'Để lọc riêng các câu cần biên tập, chạy python -m dub fix-qc "{args.source}" --clip')
    return 0


def cmd_fix_qc(args) -> int:
    from dub.sync import require_current_qc
    from dub.translate import apply_partial_reply, export_qc_fix_prompt

    cfg, work = _command_project(args)
    if args.apply:
        reply_p = Path(args.reply) if args.reply else (work / "manual" / "qc_fix_reply.txt")
        if not reply_p.exists():
            log.error("Không tìm thấy file JSON sửa QC: %s. Hãy dán JSON trả về từ ChatGPT vào đó trước.", reply_p)
            return 1
    try:
        with _project_lock(work, args.source):
            apply_project_config(cfg, work, args, persist=False)
            require_current_qc(work, cfg)
            if args.apply:
                res = apply_partial_reply(work, ROOT, reply_p.read_text(encoding="utf-8-sig"), tts_cfg=cfg["tts"])
            else:
                res = export_qc_fix_prompt(work, ROOT, align_cfg=cfg["align"],
                                           content_ids=getattr(args, "content", ()),
                                           natural_ids=getattr(args, "natural", ()),
                                           pronunciation_ids=getattr(args, "pronunciation", ()))
    except (WorkLockError, OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1

    if args.apply:
        log.info("Đã gộp %d/%d câu sửa QC vào translated.json (IDs: %s%s).",
                 res["updated"], res["matched"],
                 ", ".join(map(str, res["updated_ids"][:20])),
                 "..." if len(res["updated_ids"]) > 20 else "")
        if res.get("phonemes_added"):
            log.info("Đã cập nhật thêm %d mục IPA vào phonemes.json.", res["phonemes_added"])
        if res.get("ignored_ids"):
            log.warning("Bỏ qua %d ID không có trong dự án: %s", len(res["ignored_ids"]), res["ignored_ids"][:10])
        if args.run:
            return _run_after_import(args, redo=("tts", "align", "mix"))
        log.info("Chạy tiếp để đọc lại đúng các câu vừa sửa & xuất MP4: python -m dub \"%s\" --redo tts align mix",
                 args.source)
        return 0

    if res["source_review_ids"]:
        log.warning("Cần nghe và kiểm tra mốc hoặc lời gốc các câu %s.", res["source_review_ids"])
        if not res["count"]:
            return 0
    if res["count"] == 0:
        log.info("Không có câu cần biên tập sau QC trong %s.", work.name)
        return 0
    copied = _copy_clipboard(res["prompt_text"]) if args.clip else False
    log.info("Đã tạo prompt ③ để biên tập %d câu tại %s%s.",
             res["count"], res["prompt_path"], " (đã copy vào clipboard!)" if copied else "")
    log.info("Bước tiếp theo:")
    log.info("  1) Dán %s vào ChatGPT / Claude.", res["prompt_path"])
    log.info("  2) Dán JSON kết quả gồm request_id vào: %s", res["reply_path"])
    log.info("  3) Gộp và kiểm tra lại trước khi xuất MP4: python -m dub fix-qc \"%s\" --apply --run", args.source)
    return 0


def cmd_delete(args) -> int:
    from dub.download import is_local, video_id

    cfg = load_config(Path(args.config), args)
    setup_logging(args.verbose)
    work_root = (ROOT / cfg.get("work_dir", "work")).resolve()
    raw = str(args.source or "").strip()
    if raw.startswith(("http://", "https://")) or is_local(raw):
        vid = video_id(raw)
    else:
        vid = raw
    try:
        target = resolve_project_dir(work_root, vid)
        from dub.download import check_source
        check_source(raw, target)
    except (ValueError, FileNotFoundError) as exc:
        log.error("%s", exc)
        return 1
    meta = read_json(target / "meta.json") if (target / "meta.json").exists() else {}
    title = str(meta.get("title") or vid)
    size_bytes, n_files = project_disk_usage(target)
    size_mb = size_bytes / (1024 * 1024)
    if not getattr(args, "yes", False):
        print(f"Dự án sẽ xóa: {title}")
        print(f"  Thư mục: {target} ({n_files} tệp, {size_mb:.1f} MB — gồm video gốc đã tải và toàn bộ output)")
        print("  Các dự án khác trong work/ hoàn toàn không bị ảnh hưởng.")
        try:
            ans = input("Xác nhận xóa vĩnh viễn? [y/N]: ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            print("Đã hủy, chưa xóa tệp nào.")
            return 0
    try:
        res = delete_project(work_root, vid)
    except (WorkLockError, PermissionError, ValueError, FileNotFoundError, RuntimeError) as exc:
        log.error("%s", exc)
        return 1
    freed_mb = res["freed_bytes"] / (1024 * 1024)
    print(f"Đã xóa sạch dự án {vid} ({res['removed_files']} tệp, giải phóng {freed_mb:.1f} MB).")
    return 0


def cmd_web(args) -> int:
    from dub.web import serve

    cfg_path = Path(args.config).resolve()
    cfg = load_config(cfg_path, args)
    setup_env(cfg)
    setup_logging(args.verbose)
    serve(cfg_path, host=args.host, port=int(args.port), open_browser=not bool(args.no_open))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=str(ROOT / "config.yaml"), help="file cấu hình")
    common.add_argument("-v", "--verbose", action="store_true", help="in chi tiết")
    common.add_argument("--voice", help="chọn giọng VieNeu có sẵn (vd 'Trúc Ly', 'Hải Đăng'; xem: python -m dub voices)")
    common.add_argument("--mode", choices=["thuyet_minh", "long_tieng"], help="ghi đè chế độ trộn")
    # Hỗ trợ lệnh cũ khi chuyển sang --mode.
    common.add_argument("--keep-music", action=argparse.BooleanOptionalAction, help=argparse.SUPPRESS)
    common.add_argument("--style", help="phong cách dịch (auto, technical_explainer, tutorial, ted_talk, podcast, lecture, interview, conference_talk)")

    def parse_options(parser, values):
        options = parser.parse_args(values)
        if options.mode is None and options.keep_music is not None:
            options.mode = "long_tieng" if options.keep_music else "thuyet_minh"
        return options

    commands = {
        "check": cmd_check, "voices": cmd_voices, "audit-terms": cmd_audit_terms,
        "qc-report": cmd_qc_report, "fix-qc": cmd_fix_qc, "delete": cmd_delete,
        "web": cmd_web, "measure-rate": cmd_measure_rate, "review-source": cmd_review_source,
        "export-translate": cmd_export_translate, "import-translate": cmd_import_translate,
    }
    command = argv[0] if argv else None
    if command in commands:
        p = argparse.ArgumentParser(prog="python -m dub " + command, parents=[common])
        if command in ("audit-terms", "qc-report", "fix-qc", "export-translate", "import-translate"):
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
        if command == "audit-terms":
            p.add_argument("--preview", action="store_true", help="đọc thử danh sách thuật ngữ ra out/terms_preview.wav bằng VieNeu-TTS")
        elif command == "qc-report":
            p.add_argument("--all", action="store_true", help="in tất cả các câu gắn cờ thay vì giới hạn 20 câu")
            p.add_argument("--recompute", action="store_true", help="tính lại qc_report.json từ timeline.json hiện tại")
        elif command == "fix-qc":
            p.add_argument("reply", nargs="?", help="file JSON sửa từng phần (mặc định: work/<id>/manual/qc_fix_reply.txt)")
            p.add_argument("--clip", action="store_true", help="copy prompt sửa QC vào clipboard")
            p.add_argument("--apply", action="store_true", help="gộp JSON đã sửa từ reply vào translated.json")
            p.add_argument("--content", type=int, nargs="+", default=[], help="ID xác nhận sai nghĩa")
            p.add_argument("--natural", type=int, nargs="+", default=[], help="ID cần biên tập văn nói")
            p.add_argument("--pronunciation", type=int, nargs="+", default=[], help="ID nghe thấy lỗi phát âm")
            p.add_argument("--run", action="store_true", help="dùng kèm --apply để đọc lại, kiểm tra QC và xuất nếu không còn câu cần sửa")
        elif command == "delete":
            p.add_argument("source", help="mã video_id hoặc link YouTube của dự án cần xóa sạch trong work/")
            p.add_argument("-y", "--yes", action="store_true", help="xóa ngay không hỏi xác nhận")
        elif command == "web":
            p.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe (mặc định: 127.0.0.1)")
            p.add_argument("--port", type=int, default=8765, help="cổng Web UI (mặc định: 8765)")
            p.add_argument("--no-open", action="store_true", help="không tự mở trình duyệt")
        elif command == "review-source":
            p.add_argument("source", help="link, tệp video hoặc mã dự án")
            p.add_argument("reply", nargs="?", help="file JSON, mặc định manual/source_reply.txt")
            p.add_argument("--clip", action="store_true", help="sao chép prompt vừa tạo")
            action = p.add_mutually_exclusive_group()
            action.add_argument("--preview", action="store_true", help="xem đề xuất trước khi duyệt")
            action.add_argument("--apply", action="store_true", help="duyệt sửa có căn cứ và tạo prompt dịch")
            p.add_argument("--ids", type=int, nargs="*", help="chỉ áp dụng ID đã chọn, kể cả đề xuất cần nghe lại")
        elif command == "export-translate":
            p.add_argument("--part-size", type=int, help="chia prompt theo cụm ý, tối đa 1–500 câu mỗi phần")
            p.add_argument("--clip", action="store_true", help="copy luôn nội dung prompt.txt vào clipboard")
        elif command == "import-translate":
            p.add_argument("reply", nargs="?", help="file chứa JSON từ ChatGPT (mặc định: work/<id>/manual/reply.txt)")
            p.add_argument("--legacy", action="store_true", help="xem và xác nhận JSON của dự án cũ chưa có source_id")
            p.add_argument("--run", action="store_true", help="chạy TTS và QC, dừng trước khi trộn nếu cần biên tập lượt ③")
        return commands[command](parse_options(p, argv[1:]))

    p = argparse.ArgumentParser(
        prog="python -m dub", parents=[common],
        description="Lồng tiếng Việt cho video YouTube tiếng Anh. Lệnh phụ: " + ", ".join(commands) + ".",
    )
    p.add_argument("source", help="link YouTube hoặc đường dẫn file video")
    p.add_argument("--review-qc", action="store_true", help="dừng trước khi trộn nếu cần biên tập lượt ③")
    p.add_argument("--redo", nargs="+", choices=STAGE_NAMES, metavar="KHÂU",
                   help=f"buộc chạy lại các khâu này ({', '.join(STAGE_NAMES)})")
    p.add_argument("--redo-from", choices=STAGE_NAMES, metavar="KHÂU", help="buộc chạy lại từ khâu này trở đi")
    p.add_argument("--until", choices=STAGE_NAMES, metavar="KHÂU",
                   help="dừng sau khâu này (ví dụ --until segment để dừng sau khi gom câu)")
    args = parse_options(p, argv)
    return run_pipeline(args)
