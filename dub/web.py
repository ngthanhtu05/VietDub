"""Giao diện Web cục bộ (Local Web UI) cho VietDub — chạy bằng FastAPI + Uvicorn trên 127.0.0.1.

Tính năng:
  - Quản lý danh sách dự án trong work/, thêm video YouTube mới và theo dõi log chạy trực tiếp.
  - Chọn giọng VieNeu, chế độ trộn (long_tieng / thuyet_minh), thanh trượt chỉnh âm lượng và
    nghe thử nhanh 15 giây (~0.5s) mà không cần xuất lại toàn bộ mp4.
  - Xem bảng QC tự động (GĐ 5–6–7), nghe từng câu TTS, sửa trực tiếp lời thoại rồi đọc lại đúng
    các câu đã sửa và xuất mp4.
  - Sao chép prompt dịch thủ công, dán JSON trả về để import, và kiểm toán/chỉnh sửa bảng IPA.
"""

from __future__ import annotations

import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml
from starlette.requests import Request

from dub import (
    exports,
    fidelity,
    rhythm,
    source_review,
    sync,
    translation_parts,
    translation_transaction,
    voice_review,
)
from dub.utils import (
    PROJECT_ID_RE,
    WorkLockError,
    atomic_output,
    decode_audio,
    delete_project,
    ffmpeg_exe,
    log,
    media_duration,
    project_disk_usage,
    read_json,
    read_optional_json,
    require_json_type,
    resolve_project_dir,
    work_lock,
)

ROOT = Path(__file__).resolve().parent.parent
_MEDIA_DIRS = frozenset({"out", "tts", "tts_fit"})


# ---------------------------------------------------------------- sửa config.yaml mà giữ nguyên chú thích

def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_content(line: str) -> bool:
    s = line.strip()
    return bool(s) and not s.startswith("#")


def _block_end(lines: list[str], i: int) -> int:
    """Chỉ số ngay sau dòng nội dung cuối cùng thuộc khối con của dòng i."""
    end, base = i + 1, _indent(lines[i])
    for j in range(i + 1, len(lines)):
        if not _is_content(lines[j]):
            continue
        if _indent(lines[j]) <= base:
            break
        end = j + 1
    return end


def _split_value_comment(rest: str) -> tuple[str, str]:
    """Tách phần sau 'khóa:' thành (giá trị, chú thích kèm khoảng trắng đứng trước '#')."""
    quote, i = None, 0
    while i < len(rest):
        ch = rest[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or rest[i - 1].isspace()):
            j = i
            while j > 0 and rest[j - 1].isspace():
                j -= 1
            return rest[:j], rest[j:]
        i += 1
    return rest.rstrip(), ""


def _yaml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    s = str(value)
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", s) and s.lower() not in {"true", "false", "yes", "no", "on", "off",
                                                                         "null", "y", "n"}:
        return s  # chuỗi đơn giản như long_tieng: ghi trơn như người dùng hay viết
    return json.dumps(s, ensure_ascii=False)  # chuỗi JSON cũng là chuỗi YAML hợp lệ


def update_yaml_text(text: str, updates: list[tuple[tuple[str, ...], Any]]) -> str:
    """Đổi giá trị các khóa đơn (vd ("mix", "original_volume")) ngay trong văn bản YAML, giữ nguyên chú thích
    và thứ tự; khóa chưa có thì chèn vào cuối khối cha. Chỉ khớp khóa đúng cấp (align.max_speed khác align.qc.max_speed)."""
    lines = text.splitlines()
    for path, value in updates:
        start, stop, indent = 0, len(lines), 0
        for depth, key in enumerate(path):
            pat = re.compile(r"^(\s*" + re.escape(key) + r"\s*:)(.*)$")
            idx = next((j for j in range(start, stop)
                        if _is_content(lines[j]) and _indent(lines[j]) == indent and pat.match(lines[j])), None)
            if idx is None:
                rest = path[depth:]
                new = [" " * (indent + 2 * k) + f"{name}:" + (f" {_yaml_scalar(value)}" if k == len(rest) - 1 else "")
                       for k, name in enumerate(rest)]
                lines[stop:stop] = new
                break
            if depth == len(path) - 1:
                m = pat.match(lines[idx])
                old_val, comment = _split_value_comment(m.group(2).lstrip())
                new_val = _yaml_scalar(value)
                if comment:
                    gap = len(comment) - len(comment.lstrip())
                    comment = " " * max(1, len(old_val) + gap - len(new_val)) + comment.lstrip()
                lines[idx] = f"{m.group(1)} {new_val}{comment}"
                break
            start, stop = idx + 1, _block_end(lines, idx)
            indent = next((_indent(lines[j]) for j in range(start, stop) if _is_content(lines[j])),
                          _indent(lines[idx]) + 2)
    return "\n".join(lines) + "\n"


def save_config_values(cfg_path: Path, updates: list[tuple[tuple[str, ...], Any]]) -> None:
    """Ghi các giá trị đổi từ Web UI vào config.yaml, giữ nguyên chú thích tiếng Việt.

    Nếu bản sửa tại chỗ không đọc lại ra đúng cấu hình mong đợi thì mới ghi lại cả file (mất chú thích)."""
    old_text = cfg_path.read_text(encoding="utf-8")
    expected = yaml.safe_load(old_text) or {}
    for path, value in updates:
        node = expected
        for key in path[:-1]:
            if not isinstance(node.get(key), dict):
                node[key] = {}
            node = node[key]
        node[path[-1]] = value
    new_text = update_yaml_text(old_text, updates)
    try:
        ok = yaml.safe_load(new_text) == expected
    except yaml.YAMLError:
        ok = False
    if not ok:
        log.warning("Không sửa tại chỗ được %s; ghi lại toàn bộ file (chú thích sẽ mất).", cfg_path.name)
        new_text = yaml.safe_dump(expected, allow_unicode=True, sort_keys=False)
    with atomic_output(cfg_path) as tmp:
        tmp.write_text(new_text, encoding="utf-8")


def render_mix_preview(work: Path, cfg_mix: dict, mode: str, start: float = 0.0, duration: float = 15.0,
                       original_volume: float | None = None, background_volume: float | None = None,
                       weak_background_volume: float | None = None, *, status: dict | None = None) -> Path:
    """Trộn siêu nhanh 1 đoạn nghe thử (mặc định 15s) ra out/preview_mix.mp3 để chỉnh âm lượng tức thì."""
    from dub.mix import background_level, build_mix_filter, preview_loudnorm

    voice_wav = work / "vi_voice.wav"
    if not voice_wav.exists():
        raise FileNotFoundError("Chưa có vi_voice.wav — hãy chạy pipeline ít nhất 1 lần tới khâu mix.")
    if not math.isfinite(start) or not math.isfinite(duration) or duration <= 0 or start < 0:
        raise ValueError("Mốc bắt đầu hoặc thời lượng nghe thử không hợp lệ.")
    total = media_duration(voice_wav)
    if start >= total:
        raise ValueError(f"Hãy chọn mốc bắt đầu trước khi hết giọng ở giây {total:g}.")
    dur = min(duration, 45.0, total - start)

    eff_cfg = dict(cfg_mix or {})
    if original_volume is not None:
        eff_cfg["original_volume"] = float(original_volume)
    if background_volume is not None:
        eff_cfg["background_volume"] = float(background_volume)
    if weak_background_volume is not None:
        eff_cfg["weak_background_volume"] = float(weak_background_volume)

    bg_vol_override: float | None = None
    if mode == "long_tieng":
        bg_path = work / "stems" / "no_vocals.wav"
        if not bg_path.exists():
            raise FileNotFoundError("Chưa có stems/no_vocals.wav (hãy chạy khâu separate hoặc chọn thuyết minh).")
        bg_vol_override, eff_cfg = background_level(bg_path, eff_cfg)
    else:
        bg_path = work / "audio.wav"
        if not bg_path.exists():
            raise FileNotFoundError("Chưa có audio.wav gốc.")

    measured = preview_loudnorm(work, eff_cfg)
    if status is not None:
        status["full_track_measured"] = measured is not None
    fc_prev = build_mix_filter(eff_cfg, mode, bg_vol_override=bg_vol_override, voice_idx=0, bg_idx=1,
                               loudnorm_measured=measured)
    out_mp3 = work / "out" / "preview_mix.mp3"
    with atomic_output(out_mp3) as tmp:
        cmd = [
            ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", f"{start:.6f}", "-t", f"{dur:.6f}", "-i", str(voice_wav),
            "-ss", f"{start:.6f}", "-t", f"{dur:.6f}", "-i", str(bg_path),
            "-filter_complex", fc_prev, "-map", "[mix]",
            "-c:a", "libmp3lame", "-b:a", "192k", str(tmp),
        ]
        res = subprocess.run(cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg lỗi khi tạo nghe thử:\n{res.stderr.strip()}")
        try:
            actual = len(decode_audio(tmp, 16000)) / 16000
        except RuntimeError as exc:
            raise ValueError("Đoạn nghe thử không phát được. Hãy chọn mốc sớm hơn.") from exc
        if not actual:
            raise ValueError("Đoạn nghe thử không còn âm thanh. Hãy chọn mốc sớm hơn.")
        if status is not None:
            status.update(start=start, duration=actual)
    return out_mp3


def _recoverable_journal(d: Path) -> str | None:
    from dub.download import PENDING_IMPORT

    if (d / translation_transaction.JOURNAL).exists():
        return "Lần lưu hoặc nhập dịch chưa xong. Dữ liệu sẽ được phục hồi trước lần ghi tiếp theo."
    if (d / PENDING_IMPORT).exists():
        return "Lần nhập chưa xong. Chạy lại lệnh nhập để phục hồi."
    return None


def _check_import(d: Path) -> None:
    if msg := _recoverable_journal(d):
        raise ValueError(msg)


def _draft_scope(work: Path) -> str:
    """Tách các thư mục dự án trùng ID trên cùng địa chỉ Studio, không gửi đường dẫn cho trình duyệt."""
    return sync.digest([str(work.resolve()), work.stat().st_ino])


def _render_plan(work: Path, cfg: dict, rows: list, status: dict) -> dict:
    """Ước tính từ dữ liệu đã lưu. Không tạo giọng hoặc ghi dấu vân tay."""
    from dub.cli import tts_changes

    stage = status["next_stage"]
    total = len(rows)
    plan = {"total": total, "tts_count": None, "align_count": None, "mix_only": False}
    if not total or status["mismatch"] or stage not in (None, "tts", "align", "mix"):
        return plan
    if not (work / "tts/index.json").is_file():
        count = total
    elif stage == "tts" or status["stale"] or not (work / "stages.json").is_file():
        try:
            count = len(tts_changes(work, cfg, rows, check_keys=True))
        except (*_PROJECT_ERRORS, RuntimeError) as exc:
            log.debug("Không ước tính được số câu cần xử lý. %s", exc)
            return plan
    else:
        count = 0
    align = count > 0 or stage in ("tts", "align") or not (work / "timeline.json").is_file()
    return {**plan, "tts_count": count, "align_count": total if align else 0,
            "mix_only": not align and stage == "mix" and not status["export_blocked"]}


def _project_summary(d: Path, defaults: dict) -> dict:
    from dub.cli import apply_project_config

    _check_import(d)
    # apply_project_config thay đổi cả các nhánh con như tts.vieneu.
    cfg = apply_project_config(deepcopy(defaults), d, persist=False)
    meta = require_json_type(read_optional_json(d / "meta.json", {}), dict, "meta.json không hợp lệ.")
    try:
        duration = float(meta.get("duration") or 0)
        if not math.isfinite(duration):
            raise ValueError()
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Thời lượng trong meta.json không hợp lệ.") from exc
    qc = read_optional_json(d / "qc_report.json", None)
    if qc is not None:
        require_json_type(qc, dict, "qc_report.json không hợp lệ.")
    for key in ("pass_rate", "failed"):
        value = (qc or {}).get(key)
        if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise ValueError(f"Trường {key} trong qc_report.json không hợp lệ.")
    sentences = read_optional_json(d / "sentences.json", None)
    rows = read_optional_json(d / "translated.json", None)
    for name, data in (("sentences.json", sentences), ("translated.json", rows)):
        if data is not None and (not isinstance(data, list) or any(not isinstance(r, dict) for r in data)):
            raise ValueError(f"{name} không hợp lệ.")
    mismatch = sentences is not None and rows is not None and not sync.matches_source(sentences, rows)
    status = sync.render_state(d, mismatch=mismatch, cfg=cfg)
    if status["stale"]:
        qc = None
    return {
        "id": d.name,
        "draft_scope": _draft_scope(d),
        "title": str(meta.get("title") or d.name),
        "channel": str(meta.get("channel") or ""),
        "duration": round(duration, 1),
        **status,
        "has_translated": rows is not None,
        "qc_pass_rate": qc.get("pass_rate") if qc else None,
        "qc_failed": qc.get("failed") if qc else None,
    }


_PROJECT_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _project_error(exc: Exception) -> str:
    if isinstance(exc, json.JSONDecodeError):
        return f"{exc.msg} (dòng {exc.lineno}, cột {exc.colno})."
    return str(exc)


def list_projects(work_root: Path, cfg_path: Path | None = None, *, defaults: dict | None = None) -> list[dict]:
    """Một tệp hỏng chỉ ảnh hưởng tới video chứa tệp đó."""
    from dub.cli import load_config

    if not work_root.exists():
        return []
    out = []
    for d in work_root.iterdir():
        if d.name.startswith("_") or not PROJECT_ID_RE.fullmatch(d.name):
            continue
        try:
            if d.is_symlink() or not d.is_dir():
                continue
            modified = d.stat().st_mtime_ns
            if defaults is None:
                defaults = load_config(cfg_path or ROOT / "config.yaml", None)
            item = _project_summary(d, defaults)
        except _PROJECT_ERRORS as exc:
            modified = 0
            can_recover = False
            try:
                can_recover = d.is_dir() and not d.is_symlink() and bool(_recoverable_journal(d))
            except OSError:
                pass
            item = {"id": d.name, "title": d.name, "channel": "", "duration": 0,
                    "has_dubbed": False, "needs_export": False, "has_translated": False,
                    "qc_pass_rate": None, "qc_failed": None, "error": _project_error(exc),
                    **({"can_recover": True} if can_recover else {})}
        out.append((modified, item))
    return [item for _, item in sorted(out, key=lambda pair: pair[0], reverse=True)]


class JobManager:
    """Chạy 1 tiến trình CLI nền (tách riêng tiến trình để tự giải phóng GPU VRAM sạch sau khi xong)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.label: str = ""
        self.cmd: list[str] = []
        self.logs: list[str] = []
        self.running: bool = False
        self.waiting_qc = False
        self.returncode: int | None = None
        self.started_at: float | None = None
        self.job_id: str | None = None
        self.project_id: str | None = None
        self.stage: str | None = None
        self.outcome = "idle"
        self.stopping = False

    def start(self, label: str, args: list[str], cwd: Path, project_id: str | None = None) -> str:
        with self._lock:
            if self.running:
                raise RuntimeError(f"Đang có tác vụ chạy nền: {self.label}. Vui lòng đợi xong hoặc bấm Dừng.")
            self.label = label
            self.job_id = str(max(time.time_ns(), int(self.job_id or 0) + 1))
            self.project_id = project_id
            self.stage = None
            self.stopping = False
            self.cmd = [sys.executable, "-u", "-m", "dub", *args]
            self.logs = [f"$ python -m dub {' '.join(args)}"]
            self.proc = None
            self.waiting_qc = False
            self.returncode = None
            self.started_at = time.time()
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "VIETDUB_STUDIO": "1"}
            popen_kw: dict[str, Any] = {}
            if sys.platform == "win32":
                popen_kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                popen_kw["start_new_session"] = True
            try:
                self.proc = subprocess.Popen(
                    self.cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", env=env, **popen_kw,
                )
                self.running = True
                self.outcome = "running"
                threading.Thread(target=self._reader, daemon=True).start()
            except (OSError, ValueError, RuntimeError) as exc:
                self.running = False
                self.outcome = "failed"
                self.returncode = 1
                if self.proc:
                    self.proc.terminate()
                    self.proc.wait()
                self.logs.append(f"Không thể khởi chạy tác vụ. {exc}")
                raise RuntimeError(self.logs[-1]) from exc
            return self.job_id

    def _reader(self) -> None:
        from dub.cli import PROGRESS_MARKER, QC_PAUSE_MARKER, STAGE_NAMES

        waiting = False
        exported = False
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        for raw in proc.stdout:
            # tqdm dùng '\r' trên cùng một dòng -> chỉ giữ phần hiển thị mới nhất
            line = raw.rsplit("\r", 1)[-1].rstrip("\r\n")
            if line == QC_PAUSE_MARKER:
                waiting = True
            elif line.startswith(PROGRESS_MARKER):
                try:
                    data = json.loads(line[len(PROGRESS_MARKER):])
                    vid, stage = data["project_id"], data["stage"]
                    if PROJECT_ID_RE.fullmatch(vid) and stage in (*STAGE_NAMES, "review-source", "export-translate"):
                        with self._lock:
                            self.project_id, self.stage = vid, stage
                        exported = stage == "mix" and data.get("exported") is True
                except (ValueError, KeyError, TypeError):
                    continue
            elif line:
                with self._lock:
                    self.logs.append(line)
                    if len(self.logs) > 400:
                        self.logs = self.logs[-400:]
        rc = proc.wait()
        with self._lock:
            self.waiting_qc = waiting and rc == 0 and not self.stopping
            self.outcome = ("stopped" if self.stopping or rc == 130 else "failed" if rc else
                            "waiting_qc" if waiting else "exported" if exported else "completed")
            self.returncode = rc
            self.running = False
            self.logs.append(f"--- Kết thúc (mã {rc}) sau {time.time() - (self.started_at or time.time()):.1f}s ---")

    def stop(self) -> bool:
        with self._lock:
            if self.proc and self.running and self.proc.poll() is None:
                pid = self.proc.pid
                try:
                    if sys.platform == "win32":
                        result = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                                                capture_output=True, check=False)
                        if result.returncode:
                            return False
                    else:
                        os.killpg(pid, signal.SIGTERM)
                except OSError:
                    self.proc.terminate()
                self.stopping = True
                self.logs.append("--- Đã gửi lệnh dừng (kèm tiến trình con) từ Web UI ---")
                return True
            return False

    def is_running_for(self, vid: str) -> bool:
        from dub.download import video_id

        with self._lock:
            if not self.running:
                return False
            if self.project_id:
                return self.project_id == vid
            cmd = list(self.cmd)
        for arg in cmd:
            if arg == vid:
                return True
            if arg.startswith(("http://", "https://")):
                try:
                    if video_id(arg) == vid:
                        return True
                except Exception:  # noqa: BLE001
                    log.debug("Không xác định được mã video từ liên kết của tác vụ.")
        return False

    def status(self) -> dict:
        with self._lock:
            return {
                "job_id": self.job_id, "project_id": self.project_id,
                "stage": self.stage, "outcome": self.outcome, "stopping": self.running and self.stopping,
                "running": self.running,
                "waiting_qc": self.waiting_qc,
                "label": self.label,
                "returncode": self.returncode,
                "elapsed": round(time.time() - self.started_at, 1) if (self.running and self.started_at) else 0.0,
                "logs": list(self.logs[-180:]),
            }


def _silence_details(q: dict, row: dict, report: dict) -> dict | None:
    raw = q.get("raw_excess_silence_ms")
    excess = q.get("excess_silence_ms")
    if not (raw or excess):
        return None
    limit = q.get("silence_limit_ms")
    thresholds = report.get("thresholds") or {}
    if limit is None and "max_excess_silence_ms" in thresholds:
        slot = row["end"] - row["start"]
        limit = max(thresholds["max_excess_silence_ms"],
                    min(thresholds.get("max_excess_silence_cap_ms", 900),
                        round(slot * thresholds.get("excess_silence_slot_ratio", 0) * 1000)))
    credit = max(0, raw - excess) if raw is not None and excess is not None else None
    return {"raw": raw, "credited": q.get("credited_silence_ms", credit), "excess": excess, "limit": limit}


def create_app(config_path: Path | None = None, root: Path | None = None):
    """Tạo ứng dụng FastAPI cho VietDub Local Web UI."""
    from fastapi import Body, FastAPI, HTTPException
    from fastapi.responses import FileResponse, HTMLResponse, Response

    from dub import edit_history, preview, visual_review
    from dub.cli import (
        apply_project_config,
        load_config,
        load_project_config,
        save_project_config,
        translation_timing,
    )
    from dub.mix import WEAK_BACKGROUND_VOLUME
    from dub.prosody import delivery_for, infer_speaker_gender
    from dub.translate import (
        STYLE_PRESETS,
        apply_partial_reply,
        build_manual_prompt,
        export_manual_prompt,
        export_qc_fix_prompt,
        import_manual_reply,
        normalize_style_config,
        pending_translation,
        prompt_parts,
        qc_groups,
        save_rows,
    )
    from dub.tts import audit_terms, effective_text, list_vieneu_voices_meta

    app_root = (root or ROOT).resolve()
    cfg_path = (config_path or (app_root / "config.yaml")).resolve()
    jobs = JobManager()
    voice_preview = preview.VoicePreview()

    def _load_cfg() -> dict:
        return load_config(cfg_path, None)

    def _work_root(cfg: dict | None = None) -> Path:
        if cfg is None:
            cfg = _load_cfg()
        return (app_root / cfg.get("work_dir", "work")).resolve()

    def _project(vid: str) -> Path:
        try:
            return resolve_project_dir(_work_root(), vid)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def _check_edit_source(work: Path, body: dict) -> None:
        """Kiểm tra lại dưới khóa, kể cả khi lời dịch hoặc IPA vẫn giữ nguyên phiên bản."""
        if "draft_scope" in body and body["draft_scope"] != _draft_scope(work):
            raise HTTPException(status_code=409, detail="Thư mục dự án đã thay đổi. Hãy đối chiếu bản nháp.")
        if "source_revision" in body:
            source = read_optional_json(work / "sentences.json", [])
            if body["source_revision"] != sync.digest(source):
                raise HTTPException(status_code=409, detail="Lời gốc đã thay đổi. Hãy đối chiếu bản nháp.")

    @contextmanager
    def _edit_project(vid: str, *, with_config: bool = True):
        try:
            work = resolve_project_dir(_work_root(), vid)
            with work_lock(work):
                sync.recover_project(work)
                overrides = load_project_config(work)
                cfg = apply_project_config(_load_cfg(), work, overrides=overrides, persist=False) if with_config else None
                yield work, cfg
        except WorkLockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    app = FastAPI(title="VietDub Studio Web UI")

    @app.get("/", response_class=HTMLResponse)
    def index():
        html_path = Path(__file__).resolve().parent / "web_ui.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/favicon.ico")
    def favicon():
        ico = Path(__file__).resolve().parent / "assets" / "vietdub.ico"
        if not ico.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy favicon")
        return FileResponse(str(ico), media_type="image/x-icon")

    def _audio_settings(cfg: dict) -> dict:
        return {
            "mode": cfg.get("mode", "long_tieng"),
            "voice": (cfg.get("tts") or {}).get("vieneu", {}).get("voice", "Hải Đăng"),
            "original_volume": float((cfg.get("mix") or {}).get("original_volume", 0.12)),
            "background_volume": float((cfg.get("mix") or {}).get("background_volume", 1.0)),
            "weak_background_volume": float((cfg.get("mix") or {}).get("weak_background_volume",
                                                                        WEAK_BACKGROUND_VOLUME)),
            "dynamic_timeline": bool((cfg.get("align") or {}).get("dynamic_timeline", True)),
            "prosody_enabled": bool((cfg.get("prosody") or {}).get("enabled", True)),
            "natural_reading": bool((cfg.get("tts") or {}).get("natural_reading", False)),
            "style": normalize_style_config((cfg.get("translate") or {}).get("style")).get("preset", "auto"),
        }

    def _audio_updates(body: dict) -> dict:
        updates = {}
        if body.get("mode") in ("long_tieng", "thuyet_minh"):
            updates["mode"] = body["mode"]
        if body.get("voice"):
            updates["voice"] = str(body["voice"])
        for key, limit in (("original_volume", 1.5), ("background_volume", 2.0), ("weak_background_volume", 1.5)):
            if body.get(key) is not None:
                try:
                    volume = float(body[key])
                    if isinstance(body[key], bool) or not math.isfinite(volume):
                        raise ValueError()
                except (TypeError, ValueError, OverflowError) as exc:
                    raise HTTPException(status_code=400, detail=f"Âm lượng {key} phải là số hữu hạn.") from exc
                updates[key] = round(max(0.0, min(limit, volume)), 2)
        for key in ("dynamic_timeline", "prosody_enabled", "natural_reading"):
            if body.get(key) is not None:
                if not isinstance(body[key], bool):
                    raise HTTPException(status_code=400, detail=f"Thiết lập {key} cần giá trị true hoặc false.")
                updates[key] = body[key]
        return updates

    defaults_lock = threading.Lock()
    optional_body = Body(default={})

    @app.get("/api/bootstrap")
    def api_bootstrap():
        cfg = _load_cfg()
        settings = _audio_settings(cfg)
        return {
            "config": settings,
            "config_revision": sync.digest(settings),
            "voices": list_vieneu_voices_meta(),
            "style_presets": [{"id": k, "label": v["label"]} for k, v in STYLE_PRESETS.items()],
            "projects": list_projects(_work_root(cfg), defaults=cfg),
            "job": jobs.status(),
        }

    @app.post("/api/config")
    def api_save_config(body: dict):
        paths = {
            "mode": ("mode",),
            "voice": ("tts", "vieneu", "voice"),
            "original_volume": ("mix", "original_volume"),
            "background_volume": ("mix", "background_volume"),
            "weak_background_volume": ("mix", "weak_background_volume"),
            "dynamic_timeline": ("align", "dynamic_timeline"),
            "prosody_enabled": ("prosody", "enabled"),
            "natural_reading": ("tts", "natural_reading"),
        }
        updates = [(paths[key], value) for key, value in _audio_updates(body).items()]
        with defaults_lock:
            if "revision" in body and body["revision"] != sync.digest(_audio_settings(_load_cfg())):
                raise HTTPException(status_code=409, detail="Mặc định đã thay đổi. Hãy đối chiếu trước khi lưu lại.")
            if updates:
                save_config_values(cfg_path, updates)
        return {"ok": True}

    @app.get("/api/project/{vid}")
    def api_project(vid: str):
        work = _project(vid)
        try:
            _check_import(work)
            return _project_details(work, vid)
        except _PROJECT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=f"Cần kiểm tra dự án {vid}. {_project_error(exc)}") from exc

    def _project_details(work: Path, vid: str):
        meta = read_optional_json(work / "meta.json", {})
        rows = read_optional_json(work / "translated.json", [])
        tl = read_optional_json(work / "timeline.json", [])
        qc = read_optional_json(work / "qc_report.json", None)
        anchors = read_optional_json(work / "anchors.json", None)
        prosody = read_optional_json(work / "prosody.json", None)
        terms = read_optional_json(work / "terms_audit.json", None)
        phonemes = read_optional_json(work / "phonemes.json", {})
        prompt_p = work / "manual" / "prompt.txt"
        reply_p = work / "manual" / "reply.txt"
        manifest = work / "manual/source.json"
        src_state = read_json(manifest) if manifest.is_file() else {}
        sentences = read_optional_json(work / "sentences.json", [])
        review = read_optional_json(work / "asr_review.json", {})
        staged = pending_translation(work, sentences)
        pending = translation_parts.remaining(staged) if staged else src_state.get("pending", [])
        mismatch = bool(rows and (work / "sentences.json").exists() and not sync.matches_source(sentences, rows))
        shortened = read_optional_json(work / "shortened.json", {})
        if pending:
            prompt_p = work / "manual/missing.txt"
        reply_text = reply_p.read_text(encoding="utf-8-sig") if not staged and reply_p.exists() else ""
        if src_state.get("stale_reply") == sync.digest(reply_text):
            reply_text = ""
        review_prompt = work / "manual/source_prompt.txt"
        reviewed = source_review.current_review(work, sentences)
        proj_ov = load_project_config(work)
        project_cfg = apply_project_config(_load_cfg(), work, overrides=proj_ov, persist=False)
        status = sync.render_state(work, mismatch=mismatch, cfg=project_cfg)
        dirty = set(status["dirty_ids"])
        if status["stale"]:
            qc = None
        groups = qc_groups(work, app_root, project_cfg["align"]) if qc and rows else {}
        visual_revision, visual_by_id = None, {}
        if tl and rows and not status["stale"] and not mismatch:
            try:
                visual_revision, visual_by_id = visual_review.review(
                    work, rows, tl, sentences, shortened, anchors or {}, project_cfg["align"],
                    float(meta.get("duration") or 0), status)
            except _PROJECT_ERRORS as exc:
                log.debug("Chưa thể đối chiếu hình cho %s. %s", vid, exc)
        source_ids = set(groups.get("source_review_ids", []))
        rewrite_ids = set(groups.get("ids", []))
        if mismatch or (status["stale"] and not dirty):
            dirty.update(r["id"] for r in rows)

        tl_by = {t["id"]: t for t in tl}
        qc_by = {s["id"]: s for s in (qc.get("segments") or [])} if qc else {}
        review_data = (qc or {}).get("voice_review", {})
        if review_data.get("version") != voice_review.VERSION:
            review_data = {}  # Giữ QC chính, cho phép đo lại các khoảng nghỉ trên WAV đã có.
        show_flow = (not status["stale"] and project_cfg["tts"].get("natural_reading")
                     and (prosody or {}).get("sig", {}).get("natural_reading") == rhythm.VERSION)
        pr_by = (prosody.get("segments") or {}) if prosody else {}
        merged_rows = []
        for r in rows:
            sid = r["id"]
            t = {} if sid in dirty else tl_by.get(sid, {})
            q = qc_by.get(sid, {})
            # Một số báo cáo cũ chỉ có một trong hai trường trạng thái QC.
            passed = q.get("passed")
            if passed is None and "manual_review" in q:
                passed = not q["manual_review"]
            p = {} if sid in dirty else pr_by.get(str(sid), {})
            spoken = effective_text(r, shortened)
            tl_file = t.get("file")
            raw_rel = f"tts/{sid:04d}.wav"
            play_file = (
                tl_file if (tl_file and (work / tl_file).is_file())
                else (raw_rel if sid not in dirty and (work / raw_rel).is_file() else None)
            )
            merged_rows.append({
                "id": sid,
                "start": r["start"],
                "end": r["end"],
                "en": r.get("en", ""),
                "vi": r.get("vi", ""),
                "speed": t.get("speed", 1.0),
                "ratio": q.get("ratio"),
                "borrowed_sec": t.get("borrowed_sec", 0.0),
                "is_anchor": t.get("is_anchor", False),
                "style": p.get("style", "neutral"),
                "pitch_st": t.get("pitch_st", 0.0),
                "passed": passed,
                "edited": sid in dirty,
                "spoken_vi": spoken,
                "delivery": r.get("delivery", ""),
                "emphasis": r.get("emphasis", ""),
                "focus_status": t.get("emphasis"),
                "inferred_delivery": delivery_for({**r, "delivery": None}),
                "source_tail_ms": q.get("source_tail_ms", 0),
                "source_break_ms": q.get("source_break_ms", 0),
                "fidelity_issues": fidelity.check(r.get("en") or "", spoken),
                "manual_review": q.get("manual_review", passed is False),
                "review_source": sid in source_ids,
                "in_qc_prompt": sid in rewrite_ids,
                "voice_review": review_data.get("by_id", {}).get(str(sid)),
                "visual_review": visual_by_id.get(sid),
                "flow_next": t.get("flow_next") if show_flow else None,
                "silence": _silence_details(q, r, qc) if q else None,
                "issues": q.get("issues", []),
                "has_wav": play_file is not None,
                "play_file": play_file,
            })
        settings = _audio_settings(project_cfg)
        prompt_text = prompt_p.read_text(encoding="utf-8") if prompt_p.exists() else ""
        legacy_template = prompt_text.startswith("Lượt ② · Bạn là biên dịch viên kiêm biên tập lời lồng tiếng Việt.")
        if legacy_template or any(old in prompt_text for old in (
                '"syl"', '\n- "terms":', '\n- "readings":', "THUẬT NGỮ BẮT BUỘC:")):
            # Hiển thị mẫu mới cho dự án cũ, không ghi đè file khi người dùng chỉ xem.
            prompt_text = ""
            if sentences and (not mismatch or pending) and (app_root / "prompts/manual_translate.txt").is_file():
                prompt_text = build_manual_prompt(
                    work, app_root, sentences, translation_timing(work, project_cfg),
                    only_ids=pending or None, style=(project_cfg.get("translate") or {}).get("style"),
                )
        med_f0 = (prosody.get("baseline") or {}).get("median_f0_hz") if prosody else None
        disk_bytes, _ = project_disk_usage(work)
        return {
            "id": vid,
            "meta": meta,
            "disk_bytes": disk_bytes,
            "rows": merged_rows,
            "source_rows": sentences,
            "draft_scope": _draft_scope(work),
            "source_revision": sync.digest(sentences),
            "translation_revision": sync.digest(rows),
            "ipa_revision": sync.digest(phonemes),
            "source_review": reviewed,
            "waiting_source": bool(review_prompt.is_file() and not reviewed and not prompt_text and not rows),
            "can_review_asr": (work / "asr.json").is_file(),
            "has_source_audio": (work / "audio.wav").is_file(),
            "asr_review": review,
            "pending_ids": pending,
            "partial": {"received": len(staged["vi"]), "total": len(staged["ids"]),
                        "conflicts": staged.get("conflicts", [])} if staged else None,
            "has_translation_history": bool(translation_parts.history(work)),
            "source_mismatch": mismatch,
            "qc": {k: v for k, v in qc.items() if k not in ("segments", "voice_review")} if qc else None,
            "voice_reviewed": bool(review_data),
            "visual_revision": visual_revision,
            "voice_skipped": review_data.get("skipped", []),
            "anchors": {"scenes": len(anchors.get("scene_times") or []),
                        "anchors": len(anchors.get("anchor_ids") or [])} if anchors else None,
            "prosody": {"baseline": prosody.get("baseline"), "styles": prosody.get("style_counts")} if prosody else None,
            "speaker_gender": infer_speaker_gender(med_f0),
            "project_config": {**settings, "has_override": bool(proj_ov)},
            "config_revision": sync.digest(settings),
            "render_plan": _render_plan(work, project_cfg, rows, status),
            "terms_audit": terms,
            "phonemes": phonemes,
            "prompt_text": prompt_text,
            "reply_text": reply_text,
            "flags": {
                **status,
                "needs_export": status["needs_export"] or mismatch,
                "has_voice_track": not (status["stale"] or status["export_blocked"]) and exports.voice_current(work),
                "has_stems": (work / "stems" / "no_vocals.wav").exists(),
            },
        }

    @app.post("/api/project/{vid}/config")
    def api_save_project_config(vid: str, body: dict):
        with _edit_project(vid) as (work, current):
            _check_edit_source(work, body)
            if "revision" in body and body["revision"] != sync.digest(_audio_settings(current)):
                raise HTTPException(status_code=409, detail="Thiết lập video vừa thay đổi. Hãy đối chiếu bản nháp.")
            updates = _audio_updates(body)
            if "style" in body and body.get("style") is not None:
                updates["style"] = str(body["style"]).strip()
            if updates.keys() - {"style"}:
                sync.remember_legacy_config(work, current)
            saved = save_project_config(work, updates) if updates else load_project_config(work)
            effective = _audio_settings(apply_project_config(_load_cfg(), work, overrides=saved, persist=False))
            return {"ok": True, "project_config": saved, "revision": sync.digest(effective)}

    @app.delete("/api/project/{vid}")
    def api_delete_project(vid: str):
        try:
            resolve_project_dir(_work_root(), vid)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if jobs.is_running_for(vid):
            raise HTTPException(
                status_code=409,
                detail="Video này đang có tác vụ chạy nền. Hãy bấm Dừng tác vụ trước khi xóa.",
            )
        try:
            res = delete_project(_work_root(), vid)
            return {
                **res,
                "freed_mb": round(res["freed_bytes"] / (1024 * 1024), 1),
            }
        except (WorkLockError, PermissionError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/recover")
    def api_recover_project(vid: str, _body: dict):
        work = _project(vid)
        if jobs.is_running_for(vid):
            raise HTTPException(
                status_code=409,
                detail="Video này đang có tác vụ chạy nền. Hãy đợi chạy xong hoặc bấm Dừng tác vụ trước khi phục hồi.",
            )
        try:
            with work_lock(work):
                recovered = bool(_recoverable_journal(work) or (work / exports.JOURNAL).exists())
                sync.recover_project(work)
            return {"ok": True, "recovered": recovered}
        except WorkLockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except _PROJECT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.post("/api/project/{vid}/preview-mix")
    def api_preview_mix(vid: str, body: dict):
        with _edit_project(vid) as (work, cfg):
            status = sync.render_state(work, cfg=cfg)
            if status["stale"] or status["export_blocked"] or not exports.voice_current(work):
                raise ValueError("Cần xuất lại giọng Việt trước khi nghe thử bộ trộn.")
            info = {}
            out_mp3 = render_mix_preview(
                work, cfg.get("mix") or {}, str(body.get("mode") or cfg["mode"]),
                start=float(body.get("start", 0.0)), duration=float(body.get("duration", 15.0)),
                original_volume=body.get("original_volume"),
                background_volume=body.get("background_volume"),
                weak_background_volume=body.get("weak_background_volume"),
                status=info,
            )
            return {"ok": True, "stale": False, **info,
                    "url": f"/api/media/{vid}/out/{out_mp3.name}?t={int(time.time() * 1000)}"}

    @app.post("/api/project/{vid}/preview-line")
    def api_preview_line(vid: str, body: dict):
        work = _project(vid)
        if body.get("kind") == "draft" and jobs.status()["running"]:
            raise HTTPException(status_code=409, detail="Hãy đợi tác vụ đang chạy trước khi tạo giọng thử.")
        try:
            with work_lock(work) if body.get("kind") == "draft" else nullcontext():
                _check_import(work)
                cfg = apply_project_config(_load_cfg(), work, persist=False)
                result = voice_preview.render(work, app_root, cfg, body)
            if isinstance(result, bytes):
                headers = {"Cache-Control": "no-store"}
                if isinstance(result, preview.Audition):
                    headers["X-VietDub-Focus"] = json.dumps(result.focus)
                return Response(result, media_type="audio/wav", headers=headers)
            return result
        except WorkLockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (*_PROJECT_ERRORS, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.post("/api/preview-line/cancel")
    def api_cancel_preview(body: dict):
        return {"stopped": voice_preview.cancel(body.get("token"))}

    @app.post("/api/project/{vid}/preview-visual")
    def api_preview_visual(vid: str, body: dict):
        work = _project(vid)
        try:
            with work_lock(work):
                _check_import(work)
                cfg = apply_project_config(_load_cfg(), work, persist=False)
                clip, start, end = preview.visual_clip(work, cfg, body)
            return Response(clip, media_type="video/mp4", headers={
                "Cache-Control": "no-store", "X-VietDub-Start-Ms": str(start), "X-VietDub-End-Ms": str(end)})
        except WorkLockError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (*_PROJECT_ERRORS, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.post("/api/project/{vid}/preview-subtitles")
    def api_preview_subtitles(vid: str, body: dict):
        work = _project(vid)
        try:
            cfg = apply_project_config(_load_cfg(), work, persist=False)
            return preview.subtitles(work, cfg, body)
        except _PROJECT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.get("/api/project/{vid}/edit-history")
    def api_edit_history(vid: str, key: str = ""):
        try:
            diff, _ = edit_history.compare(_project(vid), key)
            return diff
        except _PROJECT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.post("/api/project/{vid}/edit-history")
    def api_restore_history(vid: str, body: dict):
        with _edit_project(vid) as (work, cfg):
            return edit_history.restore(work, app_root, cfg, body.get("key"), body.get("revision"))

    @app.post("/api/project/{vid}/sentences")
    def api_save_sentences(vid: str, body: dict):
        # Lưu lời độc lập với các giá trị của bộ trộn, vẫn kiểm tra tệp project.json.
        with _edit_project(vid, with_config=False) as (work, _):
            _check_edit_source(work, body)
            tr_p = work / "translated.json"
            if not tr_p.exists():
                raise FileNotFoundError("Chưa có translated.json")
            rows = read_json(tr_p)
            if body.get("revision") and body["revision"] != sync.digest(rows):
                raise HTTPException(status_code=409, detail="Lời dịch vừa thay đổi. Cần đối chiếu bản nháp.")
            changed = preview.apply_edits(rows, body)
            if changed:
                save_rows(work, rows)
            return {"ok": True, "changed": changed, "revision": sync.digest(rows)}

    @app.get("/api/project/{vid}/asr-review")
    def api_review_source(vid: str):
        from dub.segment import review_source

        try:
            return review_source(resolve_project_dir(_work_root(), vid))
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=f"Không quét được lời gốc. {exc}") from exc

    @app.get("/api/project/{vid}/source-clip")
    def api_source_clip(vid: str, start: float, end: float):
        import io

        import soundfile as sf

        if not (0 <= start <= end and end - start <= 30):
            raise HTTPException(status_code=400, detail="Mốc nghe lại không hợp lệ.")
        try:
            work = resolve_project_dir(_work_root(), vid)
            audio = (work / "audio.wav").resolve()
            if audio.parent != work or not audio.is_file():
                raise ValueError("Không tìm thấy audio gốc.")
            with sf.SoundFile(str(audio)) as src:
                sr = src.samplerate
                if start * sr >= len(src):
                    raise ValueError("Mốc nghe lại nằm ngoài bản ghi.")
                first = max(0, round((start - .75) * sr))
                src.seek(first)
                data = src.read(round((end + .75) * sr) - first, dtype="float32")
            out = io.BytesIO()
            sf.write(out, data, sr, format="WAV", subtype="PCM_16")
            return Response(out.getvalue(), media_type="audio/wav", headers={"Cache-Control": "no-store"})
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/review-source")
    def api_review_llm(vid: str, body: dict):
        with _edit_project(vid) as (work, cfg):
            action = body.get("action")
            if action == "export":
                result = source_review.export_prompt(work, cfg.get("align") or {})
                return {"prompt_text": result["prompt_text"], "request_id": result["request_id"]}
            if action not in ("preview", "apply"):
                raise ValueError("Hãy chọn xuất, xem trước hoặc áp dụng đề xuất.")
            raw = str(body.get("reply_text") or "")
            if action == "preview":
                return source_review.review(work, raw)
            with translation_transaction.writing(work, group="source_web"):
                result = source_review.review(work, raw, apply=True, selected=body.get("ids"))
                (work / "manual/source_reply.txt").write_text(raw, encoding="utf-8")
                export_manual_prompt(work, app_root, translation_timing(work, cfg),
                                     style=(cfg.get("translate") or {}).get("style"))
            return result

    @app.post("/api/project/{vid}/source")
    def api_edit_source(vid: str, body: dict):
        from dub.segment import apply_source_actions

        with _edit_project(vid) as (work, cfg), translation_transaction.writing(work, group="source"):
            path = work / "sentences.json"
            sentences = read_json(path)
            actions = body.get("actions")
            if (actions or body.get("revision")) and body.get("revision") != sync.digest(sentences):
                raise ValueError("Lời gốc vừa thay đổi. Hãy tải lại dự án.")
            by_id = {str(s["id"]): s for s in sentences}
            for sid, value in body["updates"].items():
                if sid not in by_id or not isinstance(value, str) or not value.strip():
                    raise ValueError(f"Câu gốc {sid} không hợp lệ.")
                by_id[sid]["text"] = value.strip()
            if actions:
                sentences = apply_source_actions(sentences, actions, work)
            sync.validate_rows(sentences, source=True)
            if sentences != read_json(path):
                source_review.save_source(work, sentences, structural=bool(actions))
            export_manual_prompt(work, app_root, translation_timing(work, cfg),
                                 style=(cfg.get("translate") or {}).get("style"))
            return {"ok": True, "source_revision": sync.digest(sentences)}

    @app.post("/api/project/{vid}/phonemes")
    def api_save_phonemes(vid: str, body: dict):
        from dub.textnorm import validate_ipa_table
        from dub.translate import save_phonemes
        from dub.tts import affected_ipa_ids

        with _edit_project(vid) as (work, cfg):
            _check_edit_source(work, body)
            clean = validate_ipa_table(body.get("phonemes"))
            if body.get("preview"):
                return {"affected_ids": affected_ipa_ids(work, app_root, cfg.get("tts") or {}, clean)}
            previous = read_optional_json(work / "phonemes.json", {})
            if body.get("revision") and body["revision"] != sync.digest(previous):
                raise HTTPException(status_code=409, detail="Bảng IPA vừa thay đổi. Cần đối chiếu bản nháp.")
            with edit_history.writing(work, "Trước khi sửa IPA" if previous != clean else None):
                affected = save_phonemes(work, app_root, clean, cfg.get("tts"), history=False)
                rep = None
                if (work / "translated.json").exists():
                    rep = audit_terms(work, app_root, cfg.get("tts") or {}, preview=False)
            return {"ok": True, "count": len(clean), "affected_ids": affected, "terms_audit": rep,
                    "phonemes": clean, "revision": sync.digest(clean)}

    @app.get("/api/project/{vid}/translation-session")
    def api_translation_session(vid: str, key: str = ""):
        from dub.translate import translation_session

        try:
            return translation_session(_project(vid), key)
        except _PROJECT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=_project_error(exc)) from exc

    @app.post("/api/project/{vid}/translation-session")
    def api_change_translation_session(vid: str, body: dict):
        from dub.translate import change_translation_session

        with _edit_project(vid) as (work, cfg):
            change_translation_session(work, app_root, body, translation_timing(work, cfg), cfg["translate"].get("style"))
            return {"ok": True}

    @app.get("/api/project/{vid}/prompt-parts")
    def api_prompt_parts(vid: str, limit: int = 40):
        work = _project(vid)
        cfg = apply_project_config(_load_cfg(), work, persist=False)
        try:
            return {"parts": prompt_parts(work, app_root, translation_timing(work, cfg),
                                          cfg["translate"].get("style"), limit)}
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/regenerate-prompt")
    def api_regenerate_prompt(vid: str, body: dict = optional_body):
        with _edit_project(vid) as (work, cfg):
            if not (work / "sentences.json").exists():
                raise FileNotFoundError("Chưa có sentences.json — hãy chạy tải & nhận dạng giọng nói trước.")
            eff_style = (cfg.get("translate") or {}).get("style")
            if body.get("style") is not None:
                eff_style = str(body["style"]).strip() or "auto"
            with translation_transaction.writing(work, group="prompt"):
                prompt_p, _ = export_manual_prompt(
                    work, app_root, align_cfg=translation_timing(work, cfg),
                    style=eff_style,
                )
            if body.get("style") is not None:
                save_project_config(work, {"style": eff_style})
            return {
                "ok": True,
                "prompt_text": prompt_p.read_text(encoding="utf-8"),
                "style": normalize_style_config(eff_style).get("preset", "auto"),
            }

    @app.post("/api/project/{vid}/import-reply")
    def api_import_reply(vid: str, body: dict):
        with _edit_project(vid) as (work, cfg):
            if body.get("source_revision") and body["source_revision"] != sync.digest(read_json(work / "sentences.json")):
                raise ValueError("Lời gốc đã thay đổi. Hãy tạo lại prompt trước khi nhập.")
            reply_p = work / "manual" / "reply.txt"
            reply_p.parent.mkdir(parents=True, exist_ok=True)
            res = import_manual_reply(
                work, app_root, reply_path=reply_p, raw_text=str(body.get("reply_text") or ""),
                studio=True,
                tts_cfg=cfg.get("tts"),
                align_cfg=translation_timing(work, cfg),
                style=(cfg.get("translate") or {}).get("style"),
            )
            if res.get("duplicate"):
                return {"ok": True, "duplicate": True, "total": res["total"]}
            rep = res.get("terms_audit")
            lf = res.get("length_fix") or {}
            length_fix = {key: lf.get(key, []) for key in ("short", "long")}
            return {"ok": bool(res.get("ok")), "total": res.get("total"), "missing": res.get("missing", []),
                    "found": res.get("found", res.get("total")),
                    "missing_prompt": res["missing_file"].read_text(encoding="utf-8") if res.get("missing") else "",
                    "phonemes_count": res.get("phonemes_count", 0), "terms_audit": rep,
                    "length_fix": length_fix, "validation": res.get("validation")}

    @app.post("/api/project/{vid}/voice-review")
    def api_voice_review(vid: str, body: dict):
        from dub.utils import write_json
        from dub.vad import with_pauses

        with _edit_project(vid) as (work, cfg):
            sync.require_current_qc(work, cfg)
            rows = read_json(work / "translated.json")
            if body.get("revision") != sync.digest(rows):
                raise ValueError("Lời đã thay đổi. Hãy tải lại dự án trước khi rà giọng.")
            tl = read_json(work / "timeline.json")
            sync.validate_timeline(work, rows, tl, float(read_json(work / "meta.json")["duration"]), for_review=True)
            report = read_json(work / "qc_report.json")
            result = voice_review.review(work, tl, with_pauses(work, rows), read_json(work / "tts/index.json"), cfg["prosody"])
            report["voice_review"] = result
            write_json(work / "qc_report.json", report)
            return {"ok": True, "count": len(result["ids"]), "skipped": result["skipped"]}

    @app.post("/api/project/{vid}/qc-fix-prompt")
    def api_qc_fix_prompt(vid: str, body: dict = optional_body):
        with _edit_project(vid) as (work, cfg):
            sync.require_current_qc(work, cfg)
            res = export_qc_fix_prompt(work, app_root, align_cfg=cfg.get("align"),
                                       content_ids=body.get("content", []), natural_ids=body.get("natural", []),
                                       pronunciation_ids=body.get("pronunciation", []))
            return {
                "ok": True,
                "count": res["count"],
                "flagged_ids": res["flagged_ids"],
                "source_review_ids": res["source_review_ids"],
                "prompt_text": res["prompt_text"],
            }

    @app.post("/api/project/{vid}/apply-partial")
    def api_apply_partial(vid: str, body: dict):
        with _edit_project(vid) as (work, cfg):
            raw_text = str(body.get("reply_text") or "")
            sync.require_current_qc(work, cfg)
            return apply_partial_reply(work, app_root, raw_text, tts_cfg=cfg.get("tts"), studio=True)

    @app.post("/api/pick-video")
    def api_pick_video(request: Request):
        # Chỉ trình duyệt trên máy chạy Studio mới được mở hộp thoại hệ thống.
        if (not request.client or request.client.host not in ("127.0.0.1", "::1") or
                request.headers.get("sec-fetch-site") != "same-origin"):
            raise HTTPException(status_code=403, detail="Chỉ chọn tệp trong Studio trên máy này.")
        # Tk cần luồng chính riêng. Không tải video qua HTTP hay tạo bản sao tạm.
        chooser = (
            "import tkinter as tk\n"
            "from tkinter.filedialog import askopenfilename\n"
            "root = tk.Tk()\n"
            "root.withdraw()\n"
            "root.attributes('-topmost', True)\n"
            "print(askopenfilename(parent=root, title='Chọn video', filetypes=["
            "('Video', '*.mp4 *.mov *.mkv *.webm *.avi *.m4v'), ('Tất cả tệp', '*.*')]))\n"
            "root.destroy()\n"
        )
        try:
            result = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", chooser],
                                    capture_output=True, text=True, encoding="utf-8", check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise HTTPException(status_code=400, detail="Hãy dán đường dẫn video vào ô nguồn.") from exc
        return {"path": result.stdout.strip()}

    @app.post("/api/jobs/run")
    def api_jobs_run(body: dict):
        from dub.download import YT_CODE, YT_ID, is_local, video_id

        if voice_preview.busy:
            raise HTTPException(status_code=409, detail="Hãy dừng nghe thử trước khi chạy tác vụ.")
        src = str(body.get("source") or "").strip()
        action = str(body.get("action") or "").strip()
        if not src or src.startswith("-"):
            raise HTTPException(status_code=400, detail="Link YouTube hoặc mã dự án không hợp lệ.")
        if (action in ("export-translate", "review-source")
                and not src.lower().startswith(("http://", "https://")) and is_local(src)):
            # Hai tệp khác thư mục có thể cùng mã dự án sau khi chuẩn hóa tên.
            project = _work_root() / video_id(src)
            if not PROJECT_ID_RE.fullmatch(project.name) or project.name.startswith("-"):
                raise HTTPException(status_code=400, detail="Hãy đổi tên video để mã dự án có ít nhất "
                                    "hai ký tự và không bắt đầu bằng dấu gạch ngang.")
            if project.exists():
                raise HTTPException(status_code=409, detail=f"Đã có dự án {project.name}. "
                                    "Hãy mở dự án đó hoặc đổi tên tệp mới trước khi nhập.")
        common = ["--config", str(cfg_path)]
        if body.get("voice"):
            common += ["--voice", str(body["voice"])]
        if body.get("mode") in ("long_tieng", "thuyet_minh"):
            common += ["--mode", str(body["mode"])]

        if action == "review-source":
            args = ["review-source", src, *common]
            label = f"Tải và chuẩn bị kiểm tra lời gốc ({src})"
        elif action == "review-qc":
            args = [src, *common, "--review-qc"]
            label = f"Đọc, căn giờ và kiểm tra trước khi xuất ({src})"
        elif action == "export-translate":
            args = ["export-translate", src, *common]
            label = f"Tải & xuất prompt ({src})"
        elif action == "mix":
            args = [src, *common, "--redo", "mix"]
            label = f"Trộn lại MP4 ({src})"
        elif action == "redo-tts-mix":
            args = [src, *common, "--redo", "tts", "align", "mix"]
            label = f"Đọc lại câu đã sửa & xuất MP4 ({src})"
        elif action == "run":
            args = [src, *common]
            label = f"Chạy pipeline ({src})"
        else:
            raise HTTPException(status_code=400, detail=f"Tác vụ không hỗ trợ: {action}")
        try:
            project_id = src if PROJECT_ID_RE.fullmatch(src) else None
            if is_local(src) or YT_ID.search(src) or YT_CODE.fullmatch(src):
                project_id = video_id(src)
            job_id = jobs.start(label, args, app_root, project_id)
            return {"ok": True, "job_id": job_id, "project_id": project_id}
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/jobs/stop")
    def api_jobs_stop():
        return {"ok": jobs.stop()}

    @app.get("/api/jobs/current")
    def api_jobs_current():
        return jobs.status()

    @app.get("/api/media/{vid}/{relpath:path}")
    def api_media(vid: str, relpath: str):
        work = _project(vid)
        target = (work / relpath).resolve()
        if not target.is_relative_to(work) or not target.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file media.")
        rel_parts = target.relative_to(work).parts
        if not rel_parts or rel_parts[0] not in _MEDIA_DIRS:
            raise HTTPException(status_code=403, detail="Không được phép truy cập tệp này.")
        return FileResponse(str(target))

    return app


def serve(config_path: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    """Khởi chạy server Web UI cục bộ bằng Uvicorn."""
    import uvicorn

    url = f"http://{host}:{port}"
    log.info("Mở VietDub Web UI tại %s (nhấn Ctrl+C để dừng)...", url)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app = create_app(config_path=config_path, root=ROOT)
    uvicorn.run(app, host=host, port=port, log_level="warning")
