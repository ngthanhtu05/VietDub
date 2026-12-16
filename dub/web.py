"""Giao diện Web cục bộ (Local Web UI) cho VietDub — chạy bằng FastAPI + Uvicorn trên 127.0.0.1.

Tính năng:
  - Quản lý danh sách dự án trong work/, thêm video YouTube mới và theo dõi log chạy trực tiếp.
  - Chọn giọng VieNeu, chế độ trộn (long_tieng / thuyet_minh), thanh trượt chỉnh âm lượng và
    nghe thử nhanh 15 giây (~0.5s) mà không cần xuất lại toàn bộ mp4.
  - Xem bảng QC tự động (GĐ 5–6–7), nghe từng câu TTS, sửa trực tiếp lời thoại rồi đọc lại đúng
    các câu đã sửa và xuất mp4.
  - Sao chép prompt dịch thủ công, dán JSON trả về để import, và kiểm toán/chỉnh sửa bảng IPA.
  - Tạo gói xuất bản YouTube (metadata + Chapters + Tags + cắt YouTube Shorts dọc 9:16) ngay trên web.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import yaml

from dub.utils import ffmpeg_exe, log, read_json, read_wav, rms_db, write_json

ROOT = Path(__file__).resolve().parent.parent
_VID_RE = re.compile(r"^[A-Za-z0-9_-]{2,80}$")


def _safe_work(work_root: Path, vid: str) -> Path:
    if not _VID_RE.match(vid):
        raise ValueError(f"Mã dự án không hợp lệ: {vid}")
    p = (work_root / vid).resolve()
    if p.parent != work_root.resolve() or not p.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục dự án: {vid}")
    return p


def render_mix_preview(work: Path, cfg_mix: dict, mode: str, start: float = 0.0, duration: float = 15.0,
                       original_volume: float | None = None, background_volume: float | None = None,
                       weak_background_volume: float | None = None) -> Path:
    """Trộn siêu nhanh 1 đoạn nghe thử (mặc định 15s) ra out/preview_mix.mp3 để chỉnh âm lượng tức thì."""
    from dub.mix import auto_bg_gain, build_mix_filter

    voice_wav = work / "vi_voice.wav"
    if not voice_wav.exists():
        raise FileNotFoundError("Chưa có vi_voice.wav — hãy chạy pipeline ít nhất 1 lần tới khâu mix.")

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
        if eff_cfg.get("normalize_background", True):
            bg_wav, _ = read_wav(bg_path)
            bg_rms = rms_db(bg_wav)
            target_db = float(eff_cfg.get("background_target_db", -24.0))
            min_active = float(eff_cfg.get("background_min_active_db", -34.0))
            gain = auto_bg_gain(bg_rms, target_db=target_db, min_active_db=min_active)
            bg_vol_override = float(eff_cfg.get("background_volume", 1.0)) * gain
            if bg_rms < min_active and eff_cfg.get("duck_background", True):
                bg_vol_override *= float(eff_cfg.get("weak_background_volume", 0.45))
                eff_cfg = {**eff_cfg, "duck_background": False}
    else:
        bg_path = work / "audio.wav"
        if not bg_path.exists():
            raise FileNotFoundError("Chưa có audio.wav gốc.")

    fc = build_mix_filter(eff_cfg, mode, bg_vol_override=bg_vol_override)
    # build_mix_filter dùng [1:a] cho voice và [2:a] cho bg -> đổi chỉ số sang [0:a] và [1:a]
    fc_prev = fc.replace("[1:a]", "[0:a]").replace("[2:a]", "[1:a]")
    out_mp3 = work / "out" / "preview_mix.mp3"
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    ss = max(0.0, float(start))
    dur = max(3.0, min(45.0, float(duration)))
    cmd = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-ss", f"{ss:.2f}", "-t", f"{dur:.2f}", "-i", str(voice_wav),
        "-ss", f"{ss:.2f}", "-t", f"{dur:.2f}", "-i", str(bg_path),
        "-filter_complex", fc_prev, "-map", "[mix]",
        "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg lỗi khi tạo nghe thử:\n{res.stderr.strip()}")
    return out_mp3


def list_projects(work_root: Path) -> list[dict]:
    """Liệt kê tất cả các dự án video trong work/ cùng trạng thái nhanh."""
    if not work_root.exists():
        return []
    out: list[dict] = []
    for d in sorted(work_root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not d.is_dir() or d.name.startswith("_") or not _VID_RE.match(d.name):
            continue
        meta = read_json(d / "meta.json") if (d / "meta.json").exists() else {}
        qc = read_json(d / "qc_report.json") if (d / "qc_report.json").exists() else None
        shorts_p = d / "out" / "shorts" / "shorts.json"
        shorts = read_json(shorts_p) if shorts_p.exists() else []
        out.append({
            "id": d.name,
            "title": meta.get("title") or d.name,
            "channel": meta.get("channel") or "",
            "duration": round(float(meta.get("duration") or 0.0), 1),
            "has_dubbed": (d / "out" / "dubbed.mp4").exists(),
            "has_translated": (d / "translated.json").exists(),
            "has_thumbnail": (d / "out" / "thumbnail.jpg").exists(),
            "qc_pass_rate": qc.get("pass_rate") if qc else None,
            "qc_failed": qc.get("failed") if qc else None,
            "shorts_count": len(shorts),
        })
    return out


class JobManager:
    """Chạy 1 tiến trình CLI nền (tách riêng tiến trình để tự giải phóng GPU VRAM sạch sau khi xong)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.label: str = ""
        self.cmd: list[str] = []
        self.logs: list[str] = []
        self.running: bool = False
        self.returncode: int | None = None
        self.started_at: float | None = None

    def start(self, label: str, args: list[str], cwd: Path) -> None:
        with self._lock:
            if self.running:
                raise RuntimeError(f"Đang có tác vụ chạy nền: {self.label}. Vui lòng đợi xong hoặc bấm Dừng.")
            self.label = label
            self.cmd = [sys.executable, "-u", "-m", "dub", *args]
            self.logs = [f"$ python -m dub {' '.join(args)}"]
            self.running = True
            self.returncode = None
            self.started_at = time.time()
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
            self.proc = subprocess.Popen(
                self.cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=env,
            )
            threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            if line:
                with self._lock:
                    self.logs.append(line)
                    if len(self.logs) > 400:
                        self.logs = self.logs[-400:]
        rc = proc.wait()
        with self._lock:
            self.returncode = rc
            self.running = False
            self.logs.append(f"--- Kết thúc (mã {rc}) sau {time.time() - (self.started_at or time.time()):.1f}s ---")

    def stop(self) -> bool:
        with self._lock:
            if self.proc and self.running:
                self.proc.terminate()
                self.logs.append("--- Đã gửi lệnh dừng từ Web UI ---")
                return True
            return False

    def status(self) -> dict:
        with self._lock:
            return {
                "running": self.running,
                "label": self.label,
                "returncode": self.returncode,
                "elapsed": round(time.time() - self.started_at, 1) if (self.running and self.started_at) else 0.0,
                "logs": list(self.logs[-180:]),
            }


def create_app(config_path: Path | None = None, root: Path | None = None):
    """Tạo ứng dụng FastAPI cho VietDub Local Web UI."""
    from fastapi import Body, FastAPI, HTTPException
    from fastapi.responses import FileResponse, HTMLResponse

    from dub.publish import run_publish_pack
    from dub.translate import import_manual_reply
    from dub.tts import audit_terms, list_vieneu_voices

    app_root = (root or ROOT).resolve()
    cfg_path = (config_path or (app_root / "config.yaml")).resolve()
    jobs = JobManager()

    def _load_cfg() -> dict:
        return yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    def _work_root() -> Path:
        cfg = _load_cfg()
        return (app_root / cfg.get("work_dir", "work")).resolve()

    app = FastAPI(title="VietDub Studio Web UI")

    @app.get("/", response_class=HTMLResponse)
    def index():
        html_path = Path(__file__).resolve().parent / "web_ui.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/api/bootstrap")
    def api_bootstrap():
        cfg = _load_cfg()
        v_mode = (cfg.get("tts") or {}).get("vieneu", {}).get("mode", "v3turbo")
        voices = [{"name": n, "desc": d} for n, d in list_vieneu_voices(v_mode)]
        return {
            "config": {
                "mode": cfg.get("mode", "long_tieng"),
                "provider": (cfg.get("translate") or {}).get("provider", "manual"),
                "voice": (cfg.get("tts") or {}).get("vieneu", {}).get("voice", "Hải Đăng"),
                "original_volume": float((cfg.get("mix") or {}).get("original_volume", 0.25)),
                "background_volume": float((cfg.get("mix") or {}).get("background_volume", 1.0)),
                "weak_background_volume": float((cfg.get("mix") or {}).get("weak_background_volume", 0.45)),
                "dynamic_timeline": bool((cfg.get("align") or {}).get("dynamic_timeline", True)),
                "prosody_enabled": bool((cfg.get("prosody") or {}).get("enabled", True)),
            },
            "voices": voices,
            "projects": list_projects(_work_root()),
            "job": jobs.status(),
        }

    @app.post("/api/config")
    def api_save_config(body: dict = Body(...)):
        cfg = _load_cfg()
        if body.get("mode") in ("long_tieng", "thuyet_minh"):
            cfg["mode"] = body["mode"]
        if body.get("voice"):
            cfg.setdefault("tts", {}).setdefault("vieneu", {})["voice"] = str(body["voice"])
        if body.get("original_volume") is not None:
            cfg.setdefault("mix", {})["original_volume"] = round(max(0.0, min(1.5, float(body["original_volume"]))), 2)
        if body.get("background_volume") is not None:
            cfg.setdefault("mix", {})["background_volume"] = round(max(0.0, min(2.0, float(body["background_volume"]))), 2)
        if body.get("weak_background_volume") is not None:
            cfg.setdefault("mix", {})["weak_background_volume"] = round(max(0.0, min(1.5, float(body["weak_background_volume"]))), 2)
        if body.get("dynamic_timeline") is not None:
            cfg.setdefault("align", {})["dynamic_timeline"] = bool(body["dynamic_timeline"])
        if body.get("prosody_enabled") is not None:
            cfg.setdefault("prosody", {})["enabled"] = bool(body["prosody_enabled"])
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return {"ok": True}

    @app.get("/api/project/{vid}")
    def api_project(vid: str):
        try:
            work = _safe_work(_work_root(), vid)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        meta = read_json(work / "meta.json") if (work / "meta.json").exists() else {}
        rows = read_json(work / "translated.json") if (work / "translated.json").exists() else []
        tl = read_json(work / "timeline.json") if (work / "timeline.json").exists() else []
        qc = read_json(work / "qc_report.json") if (work / "qc_report.json").exists() else None
        anchors = read_json(work / "anchors.json") if (work / "anchors.json").exists() else None
        prosody = read_json(work / "prosody.json") if (work / "prosody.json").exists() else None
        terms = read_json(work / "terms_audit.json") if (work / "terms_audit.json").exists() else None
        phonemes = read_json(work / "phonemes.json") if (work / "phonemes.json").exists() else {}
        yt_meta = read_json(work / "out" / "youtube_meta.json") if (work / "out" / "youtube_meta.json").exists() else None
        shorts_p = work / "out" / "shorts" / "shorts.json"
        shorts = read_json(shorts_p) if shorts_p.exists() else []
        prompt_p = work / "manual" / "prompt.txt"
        reply_p = work / "manual" / "reply.txt"

        tl_by = {t["id"]: t for t in tl}
        qc_by = {s["id"]: s for s in (qc.get("segments") or [])} if qc else {}
        pr_by = (prosody.get("segments") or {}) if prosody else {}
        merged_rows = []
        for r in rows:
            sid = r["id"]
            t = tl_by.get(sid, {})
            q = qc_by.get(sid, {})
            p = pr_by.get(str(sid), {})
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
                "passed": q.get("passed", True),
                "manual_review": q.get("manual_review", False),
                "issues": q.get("issues", []),
                "has_wav": (work / "tts" / f"{sid:04d}.wav").exists(),
            })
        return {
            "id": vid,
            "meta": meta,
            "rows": merged_rows,
            "qc": {k: v for k, v in qc.items() if k != "segments"} if qc else None,
            "anchors": {"scenes": len(anchors.get("scene_times", [])), "anchors": len(anchors.get("anchor_ids", []))} if anchors else None,
            "prosody": {"baseline": prosody.get("baseline"), "styles": prosody.get("style_counts")} if prosody else None,
            "terms_audit": terms,
            "phonemes": phonemes,
            "youtube_meta": yt_meta,
            "shorts": shorts,
            "prompt_text": prompt_p.read_text(encoding="utf-8") if prompt_p.exists() else "",
            "reply_text": reply_p.read_text(encoding="utf-8") if reply_p.exists() else "",
            "flags": {
                "has_dubbed": (work / "out" / "dubbed.mp4").exists(),
                "has_voice_track": (work / "vi_voice.wav").exists(),
                "has_stems": (work / "stems" / "no_vocals.wav").exists(),
                "has_thumbnail": (work / "out" / "thumbnail.jpg").exists(),
            },
        }

    @app.post("/api/project/{vid}/preview-mix")
    def api_preview_mix(vid: str, body: dict = Body(...)):
        try:
            work = _safe_work(_work_root(), vid)
            cfg = _load_cfg()
            out_mp3 = render_mix_preview(
                work, cfg.get("mix") or {}, str(body.get("mode") or "long_tieng"),
                start=float(body.get("start", 0.0)), duration=float(body.get("duration", 15.0)),
                original_volume=body.get("original_volume"),
                background_volume=body.get("background_volume"),
                weak_background_volume=body.get("weak_background_volume"),
            )
            return {"ok": True, "url": f"/api/media/{vid}/out/{out_mp3.name}?t={int(time.time() * 1000)}"}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/sentences")
    def api_save_sentences(vid: str, body: dict = Body(...)):
        try:
            work = _safe_work(_work_root(), vid)
            tr_p = work / "translated.json"
            if not tr_p.exists():
                raise FileNotFoundError("Chưa có translated.json")
            shutil.copyfile(tr_p, work / "translated.prev.json")
            updates = body.get("updates") or {}
            rows = read_json(tr_p)
            changed = 0
            for r in rows:
                sid = str(r["id"])
                if sid in updates:
                    new_vi = str(updates[sid]).strip()
                    if new_vi and new_vi != r.get("vi"):
                        r["vi"] = new_vi
                        changed += 1
            write_json(tr_p, rows)
            return {"ok": True, "changed": changed}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/phonemes")
    def api_save_phonemes(vid: str, body: dict = Body(...)):
        from dub.textnorm import sanitize_ipa

        try:
            work = _safe_work(_work_root(), vid)
            raw_p = body.get("phonemes") or {}
            clean = {str(k).strip(): sanitize_ipa(str(v)) for k, v in raw_p.items() if str(k).strip() and sanitize_ipa(str(v))}
            write_json(work / "phonemes.json", clean)
            cfg = _load_cfg()
            rep = audit_terms(work, app_root, cfg.get("tts") or {}, preview=False) if (work / "translated.json").exists() else None
            return {"ok": True, "count": len(clean), "terms_audit": rep}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/import-reply")
    def api_import_reply(vid: str, body: dict = Body(...)):
        try:
            work = _safe_work(_work_root(), vid)
            reply_p = work / "manual" / "reply.txt"
            reply_p.parent.mkdir(parents=True, exist_ok=True)
            reply_p.write_text(str(body.get("reply_text") or ""), encoding="utf-8")
            cfg = _load_cfg()
            res = import_manual_reply(
                work, app_root, reply_path=reply_p,
                align_cfg=cfg.get("align"), topic=cfg.get("topic"), engine="vieneu",
            )
            rep = audit_terms(work, app_root, cfg.get("tts") or {}, preview=False) if res.get("ok") else None
            return {"ok": bool(res.get("ok")), "total": res.get("total"), "missing": res.get("missing", []),
                    "phonemes_count": res.get("phonemes_count", 0), "terms_audit": rep}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/project/{vid}/publish-pack")
    def api_publish_pack(vid: str, body: dict = Body(...)):
        try:
            work = _safe_work(_work_root(), vid)
            shorts = int(body.get("shorts", 2))
            max_chaps = int(body.get("max_chapters", 6))
            render_sh = bool(body.get("render_shorts", True))
            if render_sh and shorts > 0:
                args = ["publish-pack", vid, "--shorts", str(shorts), "--chapters", str(max_chaps),
                        "--config", str(cfg_path)]
                jobs.start(f"Tạo gói xuất bản & {shorts} Shorts ({vid})", args, app_root)
                return {"ok": True, "async": True}
            res = run_publish_pack(work, shorts_count=shorts, render_shorts=False, max_chapters=max_chaps)
            return {"ok": True, "async": False, "meta": res["meta"], "shorts": res["shorts"]}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/run")
    def api_jobs_run(body: dict = Body(...)):
        src = str(body.get("source") or "").strip()
        action = str(body.get("action") or "").strip()
        if not src:
            raise HTTPException(status_code=400, detail="Thiếu link YouTube hoặc mã dự án.")
        common = ["--config", str(cfg_path)]
        if body.get("voice"):
            common += ["--voice", str(body["voice"])]
        if body.get("mode") in ("long_tieng", "thuyet_minh"):
            common += ["--mode", str(body["mode"])]

        if action == "export-translate":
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
            jobs.start(label, args, app_root)
            return {"ok": True}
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
        try:
            work = _safe_work(_work_root(), vid)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        target = (work / relpath).resolve()
        if not str(target).startswith(str(work)) or not target.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file media.")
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
