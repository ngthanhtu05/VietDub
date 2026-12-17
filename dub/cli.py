"""Lệnh chạy chính.

    python -m dub <link YouTube hoặc file video>    chạy cả pipeline
    python -m dub check                            kiểm tra môi trường
    python -m dub prepare-voice <file ghi âm>      chuẩn bị giọng mẫu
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
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

import yaml

from dub.utils import (WorkLockError, delete_project, fmt_time, log, project_disk_usage, read_json,
                       resolve_project_dir, set_ffmpeg, work_lock, write_json)

ROOT = Path(__file__).resolve().parent.parent
STAGE_NAMES = ["download", "separate", "asr", "segment", "profile", "translate", "tts", "align", "mix"]
STAGE_HELP = {
    "download": "1. tải video", "separate": "2. tách nhạc nền", "asr": "3. nhận dạng", "segment": "4. gom câu",
    "profile": "5a. hồ sơ video", "translate": "5b. dịch + biên tập", "tts": "6. đọc tiếng Việt",
    "align": "căn thời gian", "mix": "7. trộn và xuất",
}


@dataclass
class Stage:
    name: str
    inputs: list[Path]
    outputs: list[Path]
    fingerprint: object
    run: Callable[[], None]
    enabled: bool = True
    sticky: bool = False  # đầu ra có thể đã được sửa tay: không tự chạy lại khi đã có
    backup: list[Path] = field(default_factory=list)


def _sig(path: Path) -> list | str:
    try:
        st = path.stat()
        return [st.st_size, st.st_mtime_ns]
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

PROJECT_CFG_KEYS = ("mode", "voice", "original_volume", "background_volume", "weak_background_volume", "style", "topic")


def load_project_config(work: Path) -> dict:
    """Đọc cấu hình riêng của từng dự án video (work/<id>/project.json) nếu có."""
    p = work / "project.json"
    if not p.exists():
        return {}
    try:
        data = read_json(p)
        return {k: data[k] for k in PROJECT_CFG_KEYS if k in data and data[k] is not None} if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_project_config(work: Path, updates: dict) -> dict:
    """Lưu cấu hình riêng theo từng video vào work/<id>/project.json (giọng, chế độ trộn, âm lượng, phong cách, chủ đề)."""
    cur = load_project_config(work)
    for k in PROJECT_CFG_KEYS:
        if k in updates:
            if updates[k] is None or updates[k] == "":
                cur.pop(k, None)
            else:
                cur[k] = updates[k]
    write_json(work / "project.json", cur)
    return cur


def apply_project_config(cfg: dict, work: Path, args=None) -> dict:
    """Áp dụng cấu hình riêng của dự án (project.json); cờ dòng lệnh (--voice, --mode, --style, --topic) luôn được ưu tiên và tự lưu lại."""
    proj = load_project_config(work)
    explicit_mode = bool(getattr(args, "mode", None)) or (getattr(args, "keep_music", None) is not None)
    explicit_voice = bool(getattr(args, "voice", None))
    explicit_style = bool(getattr(args, "style", None))
    explicit_topic = bool(getattr(args, "topic", None))

    if not explicit_mode and proj.get("mode") in ("long_tieng", "thuyet_minh"):
        cfg["mode"] = proj["mode"]
    if not explicit_voice and proj.get("voice"):
        cfg.setdefault("tts", {}).setdefault("vieneu", {})["voice"] = str(proj["voice"])
        cfg["tts"]["vieneu"]["use_ref_audio"] = False
    if not explicit_style and proj.get("style"):
        cfg.setdefault("translate", {})["style"] = proj["style"]
    if not explicit_topic and proj.get("topic"):
        cfg["topic"] = str(proj["topic"])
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
    if explicit_topic:
        to_save["topic"] = cfg["topic"]
    if to_save:
        save_project_config(work, to_save)
    return cfg


def load_config(path: Path, args) -> dict:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for key in ("download", "asr", "segment", "translate", "tts", "align", "prosody", "separate", "mix"):
        cfg.setdefault(key, {})
    cfg.setdefault("mode", "long_tieng")
    if getattr(args, "keep_music", None) is True:
        cfg["mode"] = "long_tieng"
    elif getattr(args, "keep_music", None) is False:
        cfg["mode"] = "thuyet_minh"
    if getattr(args, "mode", None):
        cfg["mode"] = args.mode
    if getattr(args, "engine", None):
        cfg["tts"]["engine"] = args.engine
    if cfg["tts"].get("engine", "vieneu") != "vieneu":
        raise SystemExit(f"tts.engine không hợp lệ: {cfg['tts'].get('engine')} (chỉ còn hỗ trợ vieneu)")
    if getattr(args, "voice", None):
        cfg["tts"].setdefault("vieneu", {})["voice"] = args.voice
        cfg["tts"]["vieneu"]["use_ref_audio"] = False
    if getattr(args, "provider", None):
        cfg["translate"]["provider"] = args.provider
    if getattr(args, "topic", None):
        cfg["topic"] = args.topic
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
    for old_h in list(log.handlers):
        try:
            old_h.close()
        except Exception:  # noqa: BLE001
            pass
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


# ---------------------------------------------------------------- pipeline

def _require_manual_translation(work: Path) -> None:
    raise RuntimeError(
        f"Chưa có bản dịch thủ công ở {work / 'translated.json'}.\n"
        f"  1) Xuất prompt: python -m dub export-translate \"{work.name}\" --clip\n"
        f"  2) Dán sang ChatGPT rồi dán JSON trả về vào {work / 'manual' / 'reply.txt'}\n"
        f"  3) Nhập & chạy: python -m dub import-translate \"{work.name}\" --run"
    )


def _tts_fingerprint(cfg: dict) -> dict:
    pr = cfg.get("prosody") or {}
    keys = ("enabled", "adaptive_temperature", "temp_delta_excited", "temp_delta_calm")
    if "contextual" in pr:
        keys += ("contextual",)
    return {"tts": cfg["tts"], "prosody_temp": {k: pr.get(k) for k in keys}}


def translation_timing(work: Path, cfg: dict) -> dict:
    """Ước lượng trước khi đọc, chỉ học từ đúng giọng. Align vẫn đo lại trên audio mới."""
    from dub.align import measured_rate

    ac = cfg.get("align") or {}
    v = (cfg.get("tts") or {}).get("vieneu") or {}
    if ac.get("syllables_per_second") or v.get("use_ref_audio") or not v.get("voice"):
        return ac
    voice, mode = v["voice"], v.get("mode", "v3turbo")
    rates = []
    legacy_config = _stamp(Stage("tts", [], [], _tts_fingerprint(cfg), lambda: None), work.parent)["config"]
    for directory in work.parent.glob("*/tts"):
        path = directory / "rate.json"
        try:
            if path.is_file():
                profile = read_json(path)
                if (profile.get("voice"), profile.get("mode")) != (voice, mode):
                    continue
                samples, rate = int(profile["samples"]), float(profile["rate"])
            else:
                # Dự án cũ chưa có rate.json. Không đoán giọng dựa theo tên thư mục.
                stages = read_json(directory.parent / "stages.json")
                if stages.get("tts", {}).get("config") != legacy_config:
                    continue
                idx = read_json(directory / "index.json")
                samples, rate = len(idx), measured_rate(idx)
            if samples >= 10 and rate and 2.0 <= rate <= 8.0:
                rates.append(rate)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue  # Một dự án cũ bị lỗi không được ảnh hưởng dự án đang dịch.
    if rates:
        return {**ac, "syllables_per_second": round(statistics.median(rates), 3)}
    return ac


def build_stages(source: str, work: Path, cfg: dict) -> list[Stage]:
    from dub import align, asr, download, mix, segment, separate, translate, tts

    t, tr = cfg["tts"], cfg["translate"]
    pr = cfg.get("prosody") or {}
    prompts = ROOT / "prompts"
    provider = tr.get("provider", "gemini")
    llm = translate.uses_llm(tr)
    llm_fp = {"provider": provider, "model": (tr.get(provider) or {}).get("model"),
              "temperature": (tr.get(provider) or {}).get("temperature")}
    tr_inputs = [work / "profile.json", prompts / "translate.md", prompts / "edit.md"]
    tr_fp = {**llm_fp, **{k: tr.get(k) for k in ("block_size", "context_sentences", "lookahead_sentences", "edit_pass")}}
    mode = cfg["mode"]
    topic = cfg.get("topic")
    g_files = translate.glossary_paths(ROOT, topic)
    tts_dict_files = [*g_files, ROOT / "pronunciation.csv", ROOT / "phonemes_en.csv",
                      work / "readings.json", work / "phonemes.json"]
    tts_ref_files = [ROOT / t.get("ref_audio", "voices/ref_vi.wav")] if t.get("vieneu", {}).get("use_ref_audio") else []
    stems = [work / "stems" / "vocals.wav", work / "stems" / "no_vocals.wav"]
    asr_inputs = [work / "audio.wav"]
    if mode == "long_tieng" and cfg["asr"].get("use_vocals", True) and stems[0].exists():
        asr_inputs.append(stems[0])
    if cfg["asr"].get("use_human_subtitles", True) and (work / "subs_en.vtt").exists():
        asr_inputs.append(work / "subs_en.vtt")
    vad_inputs = [work / "vad.json"] if (work / "vad.json").is_file() else []
    seg_inputs = [work / "asr.json", *vad_inputs]
    translate_stage = (
        Stage("translate", [work / "sentences.json", *g_files, *tr_inputs], [work / "translated.json"],
              {**tr_fp, "topic": topic},
              lambda: translate.run_translate(work, tr, ROOT, align_cfg=translation_timing(work, cfg), topic=topic,
                                              reuse="translate" not in cfg.get("_redo", ())),
              backup=[work / "translated.json"])
        if llm else
        Stage("translate", [work / "sentences.json"], [work / "translated.json"], {"provider": "manual"},
              lambda: _require_manual_translation(work), sticky=True)
    )
    # Cùng một video gọi bằng link đầy đủ, youtu.be hay mã video (Web UI) đều cho cùng dấu vân tay
    src_key = str(Path(source).expanduser().resolve()) if download.is_local(source) else work.name
    return [
        Stage("download", [], [work / "video.mp4", work / "audio.wav", work / "meta.json"],
              {"src": src_key, "fmt": cfg["download"].get("format"), "subs": cfg["download"].get("subtitles")},
              lambda: download.run(source, work, cfg["download"])),
        Stage("separate", [work / "audio.wav"], stems, cfg["separate"],
              lambda: separate.run(work, cfg["separate"]), enabled=mode == "long_tieng"),
        Stage("asr", asr_inputs, [work / "asr.json"],
              {k: v for k, v in cfg["asr"].items() if k != "device"},
              lambda: asr.run(work, cfg["asr"], ROOT, topic=topic)),
        Stage("segment", seg_inputs, [work / "sentences.json"], cfg["segment"],
              lambda: segment.run(work, cfg["segment"]), backup=[work / "sentences.json"]),
        Stage("profile", [work / "sentences.json", *g_files, prompts / "profile.md"],
              [work / "profile.json"], {**llm_fp, "topic": topic},
              lambda: translate.run_profile(work, tr, ROOT, topic=topic), sticky=True, enabled=llm),
        translate_stage,
        Stage("tts", [work / "translated.json", *tts_dict_files, *tts_ref_files, *vad_inputs], [work / "tts" / "index.json"],
              _tts_fingerprint(cfg),
              lambda: tts.run(work, t, ROOT, translation_timing(work, cfg), tr, topic=topic, cfg_prosody=pr)),
        Stage("align", [work / "translated.json", work / "tts" / "index.json", prompts / "shorten.md", prompts / "expand.md", *vad_inputs],
              [work / "timeline.json", work / "qc_report.json"], {"align": cfg["align"], "tts": t, "prosody": pr},
              lambda: align.run(work, cfg["align"], t, tr, ROOT, topic=topic, cfg_prosody=pr)),
        Stage("mix", [work / "timeline.json", work / "video.mp4", work / "audio.wav", work / "translated.json"]
              + (stems[1:] if mode == "long_tieng" else []),
              [work / "out" / "dubbed.mp4", work / "out" / "vi.srt", work / "out" / "song_ngu.srt"]
              + ([work / "out" / "nhac_nen.m4a"] if mode == "long_tieng" and cfg["mix"].get("export_background", True) else []),
              {"mix": cfg["mix"], "mode": mode, "prosody_energy": {k: pr.get(k) for k in ("enabled", "transfer_energy", "energy_strength", "max_energy_db")}},
              lambda: mix.run(work, cfg["mix"], mode, cfg_prosody=pr)),
    ]


def _legacy_download_ok(stored: dict | None, stage: Stage, work_root: Path, source: str, work: Path) -> bool:
    """Dấu vân tay khâu tải kiểu cũ chứa nguyên chuỗi nguồn người dùng gõ (link hoặc mã video).

    Chấp nhận nếu nó khớp với một cách gọi khác của cùng video, để dự án cũ không phải tải,
    tách nhạc và nhận dạng lại chỉ vì đổi cách gọi nguồn."""
    if not stored:
        return False
    cands = {source, work.name, f"https://www.youtube.com/watch?v={work.name}", f"https://youtu.be/{work.name}"}
    meta_p = work / "meta.json"
    if meta_p.exists():
        try:
            url = read_json(meta_p).get("url")
        except (OSError, ValueError, AttributeError):
            url = None
        if url:
            cands.add(str(url))
    return any(
        _stamp(replace(stage, fingerprint={**stage.fingerprint, "src": src}), work_root) == stored
        for src in cands
    )


def run_pipeline(args) -> int:
    from dub.download import video_id

    cfg_path = Path(args.config).resolve()
    cfg = load_config(cfg_path, args)
    setup_env(cfg)
    work_root = (ROOT / cfg.get("work_dir", "work")).resolve()
    setup_logging(args.verbose)
    vid = video_id(args.source)
    work = work_root / vid
    work.mkdir(parents=True, exist_ok=True)
    try:
        lock_cm = work_lock(work)
        lock_cm.__enter__()
    except WorkLockError as exc:
        log.error("%s", exc)
        return 1
    try:
        apply_project_config(cfg, work, args)
        return _run_pipeline_locked(args, cfg, work_root, work)
    finally:
        lock_cm.__exit__(None, None, None)


def _run_pipeline_locked(args, cfg: dict, work_root: Path, work: Path) -> int:
    setup_logging(args.verbose, work / "run.log")
    log.info("Thư mục làm việc: %s | chế độ: %s | TTS: %s | dịch: %s", work, cfg["mode"], cfg["tts"].get("engine"),
             cfg["translate"].get("provider"))

    stamps_path = work / "stages.json"
    stamps = read_json(stamps_path) if stamps_path.exists() else {}
    redo = set(args.redo or [])
    if args.redo_from:
        redo |= set(STAGE_NAMES[STAGE_NAMES.index(args.redo_from):])
    stages = build_stages(args.source, work, {**cfg, "_redo": redo})
    t0 = time.time()
    for stage in stages:
        if not stage.enabled:
            continue
        if stage.name == "asr":
            if cfg["mode"] == "long_tieng" and cfg["asr"].get("use_vocals", True):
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
        stamp = _stamp(stage, work_root)
        have = all(p.exists() for p in stage.outputs)
        fresh = have and stamps.get(stage.name) == stamp
        if (not fresh and have and stage.name == "download"
                and _legacy_download_ok(stamps.get("download"), stage, work_root, args.source, work)):
            stamps["download"] = stamp  # nâng cấp dấu vân tay sang dạng mới, không tải lại
            write_json(stamps_path, stamps)
            fresh = True
        if stage.name in redo:
            fresh = False
        elif have and stage.sticky:
            fresh = True  # không ghi đè file người dùng có thể đã sửa; dùng --redo để làm lại
        if stage.name == "translate" and have and stage.sticky:
            from dub.translate import sync_manual

            try:
                sync_manual(work, ROOT, translation_timing(work, cfg), cfg.get("topic"),
                            cfg["translate"].get("style"))
                fresh = True
            except (ValueError, KeyError, OSError) as exc:
                log.error("Chưa thể đọc bản dịch thủ công: %s", exc)
                return 1
        if stage.name == "tts" and fresh:
            from dub.tts import qc_complete

            idx = read_json(work / "tts/index.json")
            rows = read_json(work / "translated.json")
            fresh = all(str(r["id"]) in idx and qc_complete(idx[str(r["id"])], cfg["tts"].get("qc", {}))
                        and (work / "tts" / f"{r['id']:04d}.wav").is_file() for r in rows)
        if stage.name == "align" and fresh:
            from dub.sync import validate_timeline

            try:
                validate_timeline(work, read_json(work / "translated.json"), read_json(work / "timeline.json"),
                                  float(read_json(work / "meta.json")["duration"]))
            except (ValueError, KeyError, OSError) as exc:
                log.warning("Cần căn lại thời gian: %s", exc)
                fresh = False
        if fresh:
            log.info("— %s: đã có, bỏ qua", STAGE_HELP[stage.name])
        else:
            optional_names = {"readings.json", "phonemes.json"}
            missing = [p for p in stage.inputs
                       if not p.exists() and p.suffix not in (".csv", ".vtt") and p.name not in optional_names]
            if missing:
                log.error("Thiếu đầu vào cho khâu %s: %s", stage.name, ", ".join(map(str, missing)))
                return 1
            for b in stage.backup:
                if b.exists():
                    shutil.copyfile(b, b.with_name(b.stem + ".prev" + b.suffix))
            if stage.name == "translate" and "translate" in redo:
                (work / "translate_cache.json").unlink(missing_ok=True)
            log.info("▶ %s", STAGE_HELP[stage.name])
            ts = time.time()
            try:
                stage.run()
            except KeyboardInterrupt:
                log.error("Đã dừng. Chạy lại cùng lệnh để tiếp tục từ khâu %s.", stage.name)
                return 130
            except Exception as exc:  # noqa: BLE001
                log.debug("Chi tiết lỗi", exc_info=True)
                log.error("Khâu %s lỗi: %s", stage.name, exc)
                log.error("Sửa lỗi rồi chạy lại cùng lệnh; các khâu đã xong sẽ được bỏ qua. Chi tiết: %s",
                          work / "run.log")
                return 1
            stamps[stage.name] = _stamp(stage, work_root)
            write_json(stamps_path, stamps)
            log.info("  xong %s sau %s", stage.name, fmt_time(time.time() - ts))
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
    for mod in ("yt_dlp", "faster_whisper", "vieneu", "demucs", "google.genai", "fastapi", "uvicorn"):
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
    tr = cfg["translate"]
    if tr.get("provider", "gemini") == "manual":
        line("Dịch thuật", True, "thủ công (manual — dùng export-translate / import-translate, không cần API key)")
    elif tr.get("provider", "gemini") == "gemini":
        env = tr.get("gemini", {}).get("api_key_env", "GEMINI_API_KEY")
        active = env if os.environ.get(env) else ("GOOGLE_API_KEY" if os.environ.get("GOOGLE_API_KEY") else None)
        line("API key Gemini", bool(active),
             f"biến môi trường {active} đã đặt" if active else f"biến môi trường {env} CHƯA đặt")
    else:
        import urllib.request

        host = tr.get("ollama", {}).get("host", "http://localhost:11434")
        try:
            with urllib.request.urlopen(host + "/api/tags", timeout=3):
                pass
            line("Ollama", True, host)
        except Exception as exc:  # noqa: BLE001
            line("Ollama", False, f"{host}: {exc}")
    t = cfg["tts"]
    v = t.get("vieneu", {})
    if v.get("use_ref_audio"):
        ra = ROOT / t.get("ref_audio", "voices/ref_vi.wav")
        line("Giọng mẫu VieNeu", ra.exists(), ra.name if ra.exists() else f"chưa có {ra}")
    else:
        line("Giọng VieNeu", True, f"{v.get('mode', 'v3turbo')} — {v.get('voice') or 'Hải Đăng'} (xem tất cả: python -m dub voices)")
    print("Mọi thứ sẵn sàng." if ok else "Còn mục cần xử lý (đánh dấu !!).")
    return 0 if ok else 1


def cmd_voices(args) -> int:
    from dub.tts import list_vieneu_voices

    cfg = load_config(Path(args.config), args)
    setup_logging(False)
    v_mode = cfg["tts"].get("vieneu", {}).get("mode", "v3turbo")
    voices = list_vieneu_voices(v_mode)
    if voices:
        print(f"VieNeu-TTS ({v_mode}) — {len(voices)} giọng có sẵn (dùng --engine vieneu --voice \"<Tên>\"):")
        for name, desc in voices:
            print(f"  - {name:<16} {desc}")
    else:
        print("VieNeu-TTS chưa cài hoặc không tìm thấy danh sách giọng.")
    vdir = ROOT / "voices"
    wavs = sorted(vdir.glob("*.wav")) if vdir.exists() else []
    if wavs:
        print("\nGiọng mẫu riêng trong voices/ (dùng với tts.vieneu.use_ref_audio: true):")
        for w in wavs:
            print(f"  - {w.name}")
    return 0


def cmd_prepare_voice(args) -> int:
    from dub.tts import prepare_voice

    cfg = load_config(Path(args.config), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    prepare_voice(Path(args.audio), ROOT, cfg["tts"], args.start, args.end)
    return 0


def cmd_measure_rate(args) -> int:
    from dub.tts import measure_rate

    cfg = load_config(Path(args.config), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    rate = measure_rate(cfg["tts"], ROOT)
    log.info("Tốc độ đọc: %.2f âm tiết/giây. Điền vào config.yaml: align.syllables_per_second: %.2f", rate, rate)
    return 0


def _copy_clipboard(text: str) -> bool:
    import subprocess

    try:
        if sys.platform == "win32":
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                input=text, text=True, encoding="utf-8", capture_output=True,
            )
            return res.returncode == 0
        for cmd in (["pbcopy"], ["xclip", "-selection", "clipboard"], ["wl-copy"]):
            if shutil.which(cmd[0]):
                res = subprocess.run(cmd, input=text, text=True, encoding="utf-8", capture_output=True)
                return res.returncode == 0
    except OSError:
        return False
    return False


def cmd_export_translate(args) -> int:
    from dub.download import video_id
    from dub.translate import export_manual_prompt

    prep = argparse.Namespace(
        config=args.config, verbose=args.verbose, engine=args.engine, voice=args.voice, provider="manual",
        mode=args.mode, keep_music=args.keep_music, topic=args.topic, style=getattr(args, "style", None),
        source=args.source, redo=[], redo_from=None, until="segment",
    )
    rc = run_pipeline(prep)
    if rc != 0:
        return rc
    cfg = load_config(Path(args.config).resolve(), prep)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    apply_project_config(cfg, work, prep)
    eng = cfg["tts"].get("engine", "vieneu")
    try:
        with work_lock(work):
            prompt_path, reply_path = export_manual_prompt(
                work, ROOT, align_cfg=translation_timing(work, cfg), topic=cfg.get("topic"), engine=eng,
                style=cfg["translate"].get("style"),
            )
            pending = read_json(work / "manual/source.json").get("pending", [])
            n_sents = len(pending) or len(read_json(work / "sentences.json"))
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


def cmd_import_translate(args) -> int:
    from dub.download import video_id
    from dub.translate import import_manual_reply

    cfg_path = Path(args.config).resolve()
    cfg = load_config(cfg_path, args)
    setup_env(cfg)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    apply_project_config(cfg, work, args)
    if not (work / "sentences.json").exists():
        log.error("Chưa thấy %s. Hãy chạy 'python -m dub export-translate \"%s\"' trước.",
                  work / "sentences.json", args.source)
        return 1
    eng = cfg["tts"].get("engine", "vieneu")
    try:
        with work_lock(work):
            res = import_manual_reply(
                work, ROOT,
                reply_path=Path(args.reply) if args.reply else None,
                align_cfg=translation_timing(work, cfg), topic=cfg.get("topic"), engine=eng,
                style=cfg["translate"].get("style"),
            )
    except (WorkLockError, FileNotFoundError, ValueError) as exc:
        log.error("%s", exc)
        return 1

    if not res["ok"]:
        miss = res["missing"]
        log.error("Thiếu %d/%d câu trong reply (id: %s%s).", len(miss), res["total"],
                  ", ".join(map(str, miss[:20])), "..." if len(miss) > 20 else "")
        log.error("Đã xuất riêng các câu thiếu vào: %s", res["missing_file"])
        log.error("Hãy dán file đó hỏi bổ sung ChatGPT, dán nối JSON trả về xuống cuối %s rồi chạy lại.",
                  Path(args.reply) if args.reply else (work / "manual" / "reply.txt"))
        return 1

    log.info("Đã nhập đủ %d câu dịch -> %s (xem nhanh: %s).",
             res["total"], res["translated_path"], work / "out" / "vi_nhap.srt")
    if res.get("phonemes_count"):
        log.info("Đã lưu %d phiên âm IPA tiếng Anh riêng cho video -> %s.",
                 res["phonemes_count"], res["phonemes_path"])
    if res.get("readings_count"):
        log.info("Đã lưu %d phiên âm tiếng Việt riêng cho video -> %s.",
                 res["readings_count"], res["readings_path"])
    over = res["over_budget"]
    if over:
        max_spd = float(cfg["align"].get("max_speed", 1.15))
        log.warning("%d câu ước lượng dài hơn khung %.2fx (sẽ tự chỉnh tốc độ hoặc bạn sửa gọn trong translated.json):",
                    len(over), max_spd)
        for item in over[:8]:
            log.warning("  id %d (%d/%d âm tiết): %s", item["id"], item["syllables"], item["max_syllables"], item["vi"])
    lf = res.get("length_fix") or {}
    if lf.get("path"):
        log.warning("%d câu quá ngắn (id %s) và %d câu quá dài (id %s) so với khung âm tiết.",
                    len(lf["short"]), ", ".join(map(str, lf["short"][:12])) or "-",
                    len(lf["long"]), ", ".join(map(str, lf["long"][:12])) or "-")
        log.warning("Nên sửa trước khi đọc TTS: dán %s vào cùng cuộc trò chuyện ChatGPT, dán nối JSON trả về xuống cuối "
                    "%s rồi chạy lại import-translate.", lf["path"],
                    Path(args.reply) if args.reply else (work / "manual" / "reply.txt"))
    val = res.get("validation") or {}
    if val.get("summary"):
        log.warning("Kiểm tra tự động (Python) phát hiện %d cảnh báo:", int(val.get("warning_count", 0)))
        for line in val["summary"]:
            log.warning("  - %s", line)
    if args.run:
        run_args = argparse.Namespace(
            config=args.config, verbose=args.verbose, engine=args.engine, voice=args.voice, provider="manual",
            mode=args.mode, keep_music=args.keep_music, topic=args.topic,
            source=args.source, redo=[], redo_from=None, until=None,
        )
        return run_pipeline(run_args)
    log.info("Kiểm tra phát âm thuật ngữ: python -m dub audit-terms \"%s\"", args.source)
    log.info("Chạy tiếp để xuất video: python -m dub \"%s\"", args.source)
    return 0


def cmd_audit_terms(args) -> int:
    from dub.download import video_id
    from dub.tts import audit_terms

    cfg = load_config(Path(args.config).resolve(), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    try:
        report = audit_terms(work, ROOT, cfg["tts"], preview=bool(args.preview))
    except FileNotFoundError as exc:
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
        print(f"Gợi ý: sửa IPA cho các mục [!!] trong {work / 'phonemes.json'} (hoặc phonemes_en.csv), "
              f"hoặc chạy thêm --preview để nghe thử.")
    return 0


def cmd_qc_report(args) -> int:
    from dub.download import video_id
    from dub.qc import evaluate_timeline, format_qc_summary

    cfg = load_config(Path(args.config).resolve(), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    qc_path = work / "qc_report.json"
    tl_path = work / "timeline.json"
    tr_path = work / "translated.json"
    if not tr_path.exists() or not tl_path.exists():
        log.error("Chưa có dữ liệu timeline/bản dịch tại %s. Hãy chạy pipeline ít nhất tới khâu align.", work)
        return 1
    rows = read_json(tr_path)
    by_id = {r["id"]: r for r in rows}
    if qc_path.exists() and not args.recompute:
        report = read_json(qc_path)
    else:
        tl = read_json(tl_path)
        idx_path = work / "tts" / "index.json"
        idx = read_json(idx_path) if idx_path.exists() else {}
        qc_cfg = cfg["align"].get("qc", {}) if isinstance(cfg["align"].get("qc"), dict) else {}
        pause_cfg = cfg["align"].get("pause") if isinstance(cfg["align"].get("pause"), dict) else None
        from dub.tts import effective_text
        from dub.vad import with_pauses

        short_path = work / "shortened.json"
        shortened = read_json(short_path) if short_path.is_file() else {}
        spoken = [{**r, "vi": effective_text(r, shortened)} for r in rows]
        report = evaluate_timeline(tl, with_pauses(work, spoken), tts_index=idx, cfg_qc=qc_cfg,
                                   cfg_tts_qc=cfg["tts"].get("qc"), cfg_pause=pause_cfg)
        write_json(qc_path, report)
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
    re_path = work / "manual" / "retranslate_duration.txt"
    if re_path.exists():
        print(f"Gợi ý dịch lại theo thời lượng (manual): {re_path}")
    if report.get("failed"):
        print(f"Sửa nhanh {report['failed']} câu trượt QC bằng LLM: python -m dub fix-qc \"{args.source}\" --clip")
    return 0


def cmd_fix_qc(args) -> int:
    from dub.download import video_id
    from dub.translate import apply_partial_reply, export_qc_fix_prompt

    cfg = load_config(Path(args.config).resolve(), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    if args.apply:
        reply_p = Path(args.reply) if args.reply else (work / "manual" / "qc_fix_reply.txt")
        if not reply_p.exists():
            log.error("Không tìm thấy file JSON sửa QC: %s. Hãy dán JSON trả về từ ChatGPT vào đó trước.", reply_p)
            return 1
        try:
            with work_lock(work):
                res = apply_partial_reply(work, ROOT, reply_p.read_text(encoding="utf-8-sig"))
        except (WorkLockError, FileNotFoundError, ValueError) as exc:
            log.error("%s", exc)
            return 1
        log.info("Đã gộp %d/%d câu sửa QC vào translated.json (IDs: %s%s).",
                 res["updated"], res["matched"],
                 ", ".join(map(str, res["updated_ids"][:20])),
                 "..." if len(res["updated_ids"]) > 20 else "")
        if res.get("phonemes_added"):
            log.info("Đã cập nhật thêm %d mục IPA vào phonemes.json.", res["phonemes_added"])
        if res.get("ignored_ids"):
            log.warning("Bỏ qua %d ID không có trong dự án: %s", len(res["ignored_ids"]), res["ignored_ids"][:10])
        if args.run:
            run_args = argparse.Namespace(
                config=args.config, verbose=args.verbose, engine=args.engine, voice=args.voice,
                provider=cfg["translate"].get("provider", "manual"),
                mode=args.mode, keep_music=args.keep_music, topic=args.topic,
                source=args.source, redo=["tts", "align", "mix"], redo_from=None, until=None,
            )
            return run_pipeline(run_args)
        log.info("Chạy tiếp để đọc lại đúng các câu vừa sửa & xuất MP4: python -m dub \"%s\" --redo tts align mix",
                 args.source)
        return 0

    try:
        res = export_qc_fix_prompt(work, ROOT, align_cfg=cfg["align"])
    except (FileNotFoundError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    if res["count"] == 0:
        log.info("Không có câu nào bị gắn cờ QC trong %s (đạt 100%%)!", work.name)
        return 0
    copied = _copy_clipboard(res["prompt_text"]) if args.clip else False
    log.info("Đã xuất prompt sửa nhanh %d câu trượt QC: %s%s",
             res["count"], res["prompt_path"], " (đã copy vào clipboard!)" if copied else "")
    log.info("Bước tiếp theo:")
    log.info("  1) Dán %s vào ChatGPT / Claude.", res["prompt_path"])
    log.info("  2) Copy mảng JSON kết quả dán vào: %s", res["reply_path"])
    log.info("  3) Gộp & xuất lại MP4: python -m dub fix-qc \"%s\" --apply --run", args.source)
    return 0


def cmd_publish_pack(args) -> int:
    from dub.download import video_id
    from dub.publish import apply_publish_llm, export_publish_prompt, run_publish_pack

    cfg = load_config(Path(args.config).resolve(), args)
    setup_env(cfg)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    max_chaps = int(args.chapters)

    if args.export_prompt:
        try:
            exp = export_publish_prompt(work, root=ROOT, max_chapters=max_chaps)
        except FileNotFoundError as exc:
            log.error("%s", exc)
            return 1
        copied = _copy_clipboard(exp["prompt_text"]) if args.clip else False
        log.info("Đã xuất prompt biên tập YouTube Metadata: %s%s",
                 exp["prompt_path"], " (đã copy vào clipboard!)" if copied else "")
        log.info("Bước tiếp theo:")
        log.info("  1) Dán %s vào ChatGPT / Claude.", exp["prompt_path"])
        log.info("  2) Copy JSON kết quả dán vào: %s", exp["reply_path"])
        log.info("  3) Áp dụng: python -m dub publish-pack \"%s\" --apply", args.source)
        return 0

    if args.apply:
        reply_p = Path(args.reply) if args.reply else (work / "manual" / "publish_reply.txt")
        if not reply_p.exists():
            log.error("Không tìm thấy file JSON xuất bản: %s. Hãy dán JSON trả về từ ChatGPT vào đó trước.", reply_p)
            return 1
        try:
            with work_lock(work):
                res = apply_publish_llm(work, reply_p.read_text(encoding="utf-8-sig"), max_chapters=max_chaps)
        except (WorkLockError, FileNotFoundError, ValueError) as exc:
            log.error("%s", exc)
            return 1
    else:
        try:
            res = run_publish_pack(
                work, max_chapters=max_chaps, cfg_translate=cfg.get("translate"),
                root=ROOT, use_llm=bool(args.llm),
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            log.error("%s", exc)
            return 1
    meta = res["meta"]
    src_lbl = "LLM" if meta.get("source") == "llm" else "tự động"
    print(f"Gói xuất bản YouTube ({work.name} — {src_lbl}):")
    print(f"  - Metadata & Chapters: {meta['txt_path']} ({len(meta['chapters'])} mốc, {len(meta['tags'])} tags)")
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


def cmd_save_terms(args) -> int:
    from dub.download import video_id
    from dub.translate import save_terms_to_glossary

    cfg = load_config(Path(args.config).resolve(), args)
    setup_logging(args.verbose)
    work = (ROOT / cfg.get("work_dir", "work")).resolve() / video_id(args.source)
    if not (work / "terms.json").exists():
        log.error("Chưa thấy %s. Hãy nhập bản dịch (import-translate) trước.", work / "terms.json")
        return 1
    if getattr(args, "to", None):
        target = Path(args.to)
        if not target.is_absolute():
            target = ROOT / target
    elif cfg.get("topic"):
        name = str(cfg["topic"]).split(",")[0].strip()
        target = ROOT / "glossaries" / (name if name.endswith(".csv") else f"{name}.csv")
    else:
        target = ROOT / "glossary.csv"
    res = save_terms_to_glossary(work, target, overwrite=bool(getattr(args, "overwrite", False)))
    print(
        f"Đã lưu thuật ngữ từ {work.name} -> {res['path']} "
        f"(+{res['added']} mới, {res['updated']} cập nhật, {res['skipped']} giữ nguyên; tổng {res['total']} mục)."
    )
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
    common.add_argument("--engine", choices=["vieneu"], help="ghi đè tts.engine (chỉ còn vieneu)")
    common.add_argument("--voice", help="chọn giọng VieNeu có sẵn (vd 'Trúc Ly', 'Hải Đăng'; xem: python -m dub voices)")
    common.add_argument("--provider", choices=["gemini", "ollama", "manual"], help="ghi đè translate.provider")
    common.add_argument("--mode", choices=["thuyet_minh", "long_tieng"], help="ghi đè chế độ trộn")
    common.add_argument("--keep-music", action=argparse.BooleanOptionalAction, default=None,
                        help="tách giọng gốc giữ nhạc nền (--keep-music = long_tieng, --no-keep-music = thuyet_minh)")
    common.add_argument("--topic", help="chủ đề glossary trong glossaries/ (ví dụ: tech, finance, science; cách nhau bằng dấu phẩy)")
    common.add_argument("--style", help="phong cách dịch (auto, technical_explainer, tutorial, ted_talk, podcast, lecture, interview, conference_talk)")

    subcmds = ("check", "voices", "audit-terms", "qc-report", "fix-qc", "publish-pack", "save-terms", "delete", "web",
               "prepare-voice", "measure-rate", "export-translate", "import-translate")
    if argv and argv[0] in subcmds:
        p = argparse.ArgumentParser(prog="python -m dub " + argv[0], parents=[common])
        if argv[0] == "prepare-voice":
            p.add_argument("audio", help="file ghi âm giọng của bạn (wav, m4a, mp3...)")
            p.add_argument("--start", type=float, help="cắt từ giây thứ")
            p.add_argument("--end", type=float, help="cắt đến giây thứ")
        elif argv[0] == "audit-terms":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("--preview", action="store_true", help="đọc thử danh sách thuật ngữ ra out/terms_preview.wav bằng VieNeu-TTS")
        elif argv[0] == "qc-report":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("--all", action="store_true", help="in tất cả các câu gắn cờ thay vì giới hạn 20 câu")
            p.add_argument("--recompute", action="store_true", help="tính lại qc_report.json từ timeline.json hiện tại")
        elif argv[0] == "fix-qc":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("reply", nargs="?", help="file JSON sửa từng phần (mặc định: work/<id>/manual/qc_fix_reply.txt)")
            p.add_argument("--clip", action="store_true", help="copy prompt sửa QC vào clipboard")
            p.add_argument("--apply", action="store_true", help="gộp JSON đã sửa từ reply vào translated.json")
            p.add_argument("--run", action="store_true", help="dùng kèm --apply: đọc lại đúng các câu vừa sửa và xuất MP4")
        elif argv[0] == "publish-pack":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("reply", nargs="?", help="file JSON từ ChatGPT/Claude dùng kèm --apply (mặc định: work/<id>/manual/publish_reply.txt)")
            p.add_argument("--chapters", type=int, default=6, help="số mốc Chapters tối đa (mặc định: 6)")
            p.add_argument("--llm", action="store_true", help="gọi Gemini/Ollama API để biên tập tiêu đề, Chapters tiếng Việt, Tags và bình luận ghim")
            p.add_argument("--export-prompt", action="store_true", help="xuất prompt cho ChatGPT/Claude (chế độ manual)")
            p.add_argument("--clip", action="store_true", help="dùng kèm --export-prompt để copy vào clipboard")
            p.add_argument("--apply", action="store_true", help="nhập JSON biên tập xuất bản từ reply vào out/youtube_meta.txt")
        elif argv[0] == "save-terms":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("--to", help="đường dẫn file CSV đích (mặc định: glossaries/<topic>.csv hoặc glossary.csv)")
            p.add_argument("--overwrite", action="store_true", help="ghi đè bản dịch đã có trong glossary đích")
        elif argv[0] == "delete":
            p.add_argument("source", help="mã video_id hoặc link YouTube của dự án cần xóa sạch trong work/")
            p.add_argument("-y", "--yes", action="store_true", help="xóa ngay không hỏi xác nhận")
        elif argv[0] == "web":
            p.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe (mặc định: 127.0.0.1)")
            p.add_argument("--port", type=int, default=8765, help="cổng Web UI (mặc định: 8765)")
            p.add_argument("--no-open", action="store_true", help="không tự mở trình duyệt")
        elif argv[0] == "export-translate":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("--clip", action="store_true", help="copy luôn nội dung prompt.txt vào clipboard")
        elif argv[0] == "import-translate":
            p.add_argument("source", help="link YouTube, file video, hoặc video_id")
            p.add_argument("reply", nargs="?", help="file chứa JSON từ ChatGPT (mặc định: work/<id>/manual/reply.txt)")
            p.add_argument("--run", action="store_true", help="nhập xong chạy thẳng TTS, tách nhạc và xuất mp4")
        args = p.parse_args(argv[1:])
        return {
            "check": cmd_check, "voices": cmd_voices, "audit-terms": cmd_audit_terms, "qc-report": cmd_qc_report,
            "fix-qc": cmd_fix_qc, "publish-pack": cmd_publish_pack, "save-terms": cmd_save_terms,
            "delete": cmd_delete, "web": cmd_web,
            "prepare-voice": cmd_prepare_voice, "measure-rate": cmd_measure_rate,
            "export-translate": cmd_export_translate, "import-translate": cmd_import_translate,
        }[argv[0]](args)

    p = argparse.ArgumentParser(
        prog="python -m dub", parents=[common],
        description="Lồng tiếng Việt cho video YouTube tiếng Anh. Lệnh phụ: check, voices, audit-terms, qc-report, fix-qc, publish-pack, delete, web, prepare-voice, measure-rate, export-translate, import-translate.",
    )
    p.add_argument("source", help="link YouTube hoặc đường dẫn file video")
    p.add_argument("--redo", nargs="+", choices=STAGE_NAMES, metavar="KHÂU",
                   help=f"buộc chạy lại các khâu này ({', '.join(STAGE_NAMES)})")
    p.add_argument("--redo-from", choices=STAGE_NAMES, metavar="KHÂU", help="buộc chạy lại từ khâu này trở đi")
    p.add_argument("--until", choices=STAGE_NAMES, metavar="KHÂU",
                   help="dừng sau khâu này (ví dụ --until profile để sửa hồ sơ trước khi dịch)")
    args = p.parse_args(argv)
    return run_pipeline(args)
