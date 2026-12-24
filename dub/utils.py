"""Tiện ích dùng chung: JSON, ffmpeg, âm thanh, GPU."""

from __future__ import annotations

import contextlib
import gc
import glob
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger("dub")


# ---------------------------------------------------------------- JSON

def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise json.JSONDecodeError(f"{Path(path).name} không phải JSON hợp lệ", exc.doc, exc.pos) from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{Path(path).name} không phải tệp UTF-8 hợp lệ.") from exc


def require_json_type(value, expected: type, message: str):
    """Trả lại dữ liệu đúng dạng. JSON sai cấu trúc là lỗi dữ liệu đầu vào của CLI và Studio."""
    if isinstance(value, expected):
        return value
    raise ValueError(message)


def read_optional_json(path: Path, default):
    """Chỉ dùng giá trị mặc định khi thiếu tệp. JSON hỏng vẫn báo lỗi."""
    try:
        return read_json(path)
    except FileNotFoundError:
        return default


@contextlib.contextmanager
def atomic_output(path: Path):
    """Thay tệp khi ghi xong, kể cả khi bản cũ có liên kết cứng ở nơi khác."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- ffmpeg

_FFMPEG: str | None = None


def set_ffmpeg(path: str | None) -> None:
    global _FFMPEG
    _FFMPEG = path


def ffmpeg_exe() -> str:
    """Đường dẫn ffmpeg: theo config, rồi PATH, rồi bản đi kèm imageio-ffmpeg."""
    global _FFMPEG
    if _FFMPEG and (Path(_FFMPEG).exists() or shutil.which(_FFMPEG)):
        return _FFMPEG
    found = shutil.which("ffmpeg")
    if not found:
        try:
            import imageio_ffmpeg

            found = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # noqa: BLE001
            found = None
    if not found:
        raise RuntimeError(
            "Không tìm thấy ffmpeg. Cài bằng 'winget install Gyan.FFmpeg' "
            "hoặc 'pip install imageio-ffmpeg', hoặc điền đường dẫn vào config.yaml."
        )
    _FFMPEG = found
    return found


def run_ffmpeg(args: list, desc: str = "") -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *map(str, args)]
    log.debug("ffmpeg %s", " ".join(cmd[1:]))
    res = subprocess.run(cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg lỗi{(' khi ' + desc) if desc else ''}:\n{res.stderr.strip()[-2000:]}")


def media_duration(path) -> float:
    """Thời lượng file media (giây), đọc từ thông tin ffmpeg in ra."""
    path = Path(path)
    if path.suffix.lower() in (".wav", ".flac"):
        import soundfile as sf

        return float(sf.info(str(path)).duration)
    res = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path)],
        check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        raise RuntimeError(f"Không đọc được thời lượng của {path}")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


# ---------------------------------------------------------------- âm thanh

def decode_audio(path, sr: int, mono: bool = True) -> np.ndarray:
    """Giải mã mọi định dạng qua ffmpeg thành float32 với tần số lấy mẫu sr.

    Trả về mảng 1 chiều (mono) hoặc (samples, channels)."""
    ch = 1 if mono else 2
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path),
           "-vn", "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"]
    res = subprocess.run(cmd, check=False, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"Không giải mã được {path}: {res.stderr.decode('utf-8', 'replace')[-1000:]}")
    data = np.frombuffer(res.stdout, dtype=np.float32).copy()
    return data if mono else data.reshape(-1, ch)


@lru_cache(maxsize=8192)
def _wav_duration(path: Path, size: int, modified: int) -> float:
    return media_duration(path)


def file_stamp(path: Path) -> list[int]:
    """Dấu tệp dùng chung cho đầu vào từng khâu, WAV, mốc cảnh và bộ xuất."""
    st = path.stat()
    return [st.st_size, st.st_mtime_ns]


wav_stamp = file_stamp


def valid_wav(path: Path, duration: float, stamp: list[int] | None = None) -> bool:
    """Kiểm tra cả WAV bị cắt dở. Chỉ đọc lại thông tin khi tệp thay đổi."""
    try:
        current = wav_stamp(path)
        if stamp is not None and current != stamp:
            return False
        actual = _wav_duration(path, *current)
        return actual > 0 and abs(actual - float(duration)) <= 0.002
    except (OSError, RuntimeError, ValueError, TypeError):
        return False


def write_wav(path, data: np.ndarray, sr: int) -> None:
    import soundfile as sf

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.clip(data, -1.0, 1.0), sr, subtype="PCM_16")


def read_wav(path) -> tuple[np.ndarray, int]:
    import soundfile as sf

    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, sr


def trim_silence(audio: np.ndarray, sr: int, threshold_db: float = -42.0, pad: float = 0.06) -> np.ndarray:
    """Cắt khoảng lặng ở đầu và cuối (không đụng khoảng lặng giữa câu), bo nhẹ mép tránh tiếng tách."""
    if audio.size == 0:
        return audio
    frame = max(1, int(sr * 0.01))
    n = audio.size // frame
    if n == 0:
        return audio
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1))
    peak = float(rms.max())
    if peak <= 1e-6:
        return audio[:0]
    loud = np.where(20 * np.log10(rms / peak + 1e-12) > threshold_db)[0]
    if loud.size == 0:
        return audio[:0]
    p = int(pad * sr)
    start = max(0, loud[0] * frame - p)
    end = min(audio.size, (loud[-1] + 1) * frame + p)
    out = audio[start:end].copy()
    fade = min(int(sr * 0.008), out.size // 4)
    if pad > 0 and fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=out.dtype)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out


def rms_db(audio: np.ndarray) -> float:
    if audio.size == 0:
        return -120.0
    return float(20 * np.log10(np.sqrt(np.mean(audio**2)) + 1e-12))


def soft_limit(audio: np.ndarray, ceiling: float = 0.95, knee: float = 0.85) -> np.ndarray:
    """Giới hạn đỉnh mượt (soft-knee tanh) tránh cắt đỉnh cứng (hard clipping) khi lưu PCM 16-bit.

    Mọi mẫu trong vùng |x| <= knee được giữ nguyên hoàn toàn; đỉnh vượt knee được nén mượt
    tiệm cận ceiling (< 1.0) thay vì cắt phẳng ở ±1.0.
    """
    arr = np.asarray(audio, dtype=np.float32)
    if arr.size == 0:
        return arr
    peak = float(np.max(np.abs(arr)))
    if peak <= knee:
        return arr
    headroom = max(1e-4, float(ceiling) - float(knee))
    out = arr.copy()
    mag = np.abs(out)
    over = mag > knee
    excess = (mag[over].astype(np.float64) - knee) / headroom
    out[over] = (np.sign(out[over]) * (knee + headroom * np.tanh(excess))).astype(np.float32)
    return np.clip(out, -float(ceiling), float(ceiling))


def max_internal_silence(audio: np.ndarray, sr: int, threshold_db: float = -40.0) -> float:
    """Khoảng lặng dài nhất (giây) nằm ở GIỮA câu (phát hiện lỗi TTS bị ngập ngừng/đứng giữa câu)."""
    if audio.size == 0 or sr <= 0:
        return 0.0
    frame = max(1, int(sr * 0.01))
    n = audio.size // frame
    if n < 3:
        return 0.0
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1))
    peak = float(rms.max())
    if peak <= 1e-6:
        return 0.0
    loud = 20 * np.log10(rms / peak + 1e-12) > threshold_db
    idx = np.where(loud)[0]
    if idx.size < 2:
        return 0.0
    inner_quiet = ~loud[idx[0]: idx[-1] + 1]
    if not np.any(inner_quiet):
        return 0.0
    padded = np.concatenate(([False], inner_quiet, [False]))
    diff = np.diff(padded.astype(np.int8))
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    return float((ends - starts).max() * frame / sr)


def time_stretch(in_path, out_path, factor: float) -> None:
    """Đọc nhanh lên `factor` lần, giữ nguyên cao độ (atempo của ffmpeg)."""
    filters = []
    f = factor
    while f > 2.0:  # atempo nhận 0.5–2.0 mỗi lần
        filters.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        filters.append("atempo=0.5")
        f /= 0.5
    filters.append(f"atempo={f:.5f}")
    run_ffmpeg(["-i", in_path, "-filter:a", ",".join(filters), out_path], "đổi tốc độ")


# ---------------------------------------------------------------- GPU

_DLL_DONE = False


def setup_cuda_dlls() -> None:
    """Trên Windows, cho CTranslate2 (faster-whisper) thấy cuBLAS/cuDNN.

    Nạp torch trước sẽ đưa thư mục torch/lib (có sẵn cuBLAS 12, cuDNN 9) vào đường tìm DLL;
    thêm cả các gói pip nvidia-* nếu có."""
    global _DLL_DONE
    if _DLL_DONE or sys.platform != "win32":
        return
    _DLL_DONE = True
    dirs = []
    try:
        import torch

        dirs.append(str(Path(torch.__file__).parent / "lib"))
    except Exception:  # noqa: BLE001
        log.debug("Không tìm được thư mục DLL của PyTorch, tiếp tục tìm trong các gói NVIDIA.")
    for base in sys.path:
        dirs.extend(glob.glob(os.path.join(base, "nvidia", "*", "bin")))
    for d in dirs:
        if os.path.isdir(d):
            try:
                os.add_dll_directory(d)
            except OSError:
                pass
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


def free_gpu() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        log.debug("Không dọn được bộ nhớ đệm CUDA.")


def is_oom(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "out of memory" in msg or "cuda_error_out_of_memory" in msg or "cublas_status_alloc_failed" in msg


def fmt_time(sec: float) -> str:
    sec = max(0.0, sec)
    m, s = divmod(round(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------- khóa thư mục làm việc

class WorkLockError(RuntimeError):
    """Không lấy được khóa độc quyền vì có tiến trình khác đang xử lý cùng thư mục work/<id>."""


_WIN_LOCK_OFFSET = 4096


@contextlib.contextmanager
def work_lock(work: Path):
    """Khóa độc quyền thư mục work/<id> ở mức hệ điều hành (tự nhả kể cả khi tiến trình bị tắt đột ngột).

    Trên Windows dùng msvcrt.locking ở offset 4096 để phần đầu file (chứa PID) vẫn đọc được khi tiến trình
    thứ hai kiểm tra; trên POSIX dùng fcntl.flock.
    """
    work.mkdir(parents=True, exist_ok=True)
    lock_path = work / ".lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    locked = False
    windows = sys.platform == "win32"
    try:
        if windows:
            import msvcrt

            os.lseek(fd, _WIN_LOCK_OFFSET, os.SEEK_SET)
        else:
            import fcntl

        try:
            if windows:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            holder = _read_lock_holder(fd)
            raise WorkLockError(
                f"Thư mục {work} đang được một tiến trình khác xử lý"
                + (f" ({holder})" if holder else "")
                + ". Hãy đợi chạy xong hoặc dừng tiến trình kia trước khi chạy lại."
            ) from exc
        locked = True
        info = f"pid={os.getpid()}\n".encode()
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, info.ljust(64, b" "))
        yield lock_path
    finally:
        if locked:
            try:
                if windows:
                    os.lseek(fd, _WIN_LOCK_OFFSET, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass
        if locked:
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass


def _read_lock_holder(fd: int) -> str:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        raw = os.read(fd, 128).decode("utf-8", "replace").strip()
        return raw.splitlines()[0].strip() if raw else ""
    except OSError:
        return ""


# ---------------------------------------------------------------- xóa sạch một dự án video (cô lập tuyệt đối)

PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,80}$")


def resolve_project_dir(work_root: Path, vid: str) -> Path:
    """Xác thực mã dự án và trả về đúng thư mục con trực tiếp work/<vid> (chặn traversal, symlink, thư mục nội bộ '_*')."""
    if not isinstance(vid, str) or not PROJECT_ID_RE.fullmatch(vid) or vid.startswith("_"):
        raise ValueError(f"Mã dự án không hợp lệ hoặc là thư mục hệ thống: {vid!r}")
    root = Path(work_root).resolve()
    target = root / vid
    if target.is_symlink():
        raise ValueError(f"Từ chối thao tác trên đường dẫn symlink: {target}")
    resolved = target.resolve()
    if resolved.parent != root or resolved == root:
        raise ValueError(f"Đường dẫn nằm ngoài thư mục work: {vid!r}")
    if not target.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục dự án: {vid}")
    return target


def project_disk_usage(work: Path) -> tuple[int, int]:
    """Tính tổng (số byte, số file) nằm trực tiếp trong work/<vid> (không đi theo symlink)."""
    total_bytes = 0
    total_files = 0
    for dirpath, _dirnames, filenames in os.walk(work, followlinks=False):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            try:
                st = os.lstat(p)
                total_files += 1
                if not stat.S_ISLNK(st.st_mode):
                    total_bytes += int(st.st_size)
            except OSError:
                continue
    return total_bytes, total_files


def _on_rm_error(func, path, _exc_info) -> None:
    """Bỏ cờ chỉ đọc (read-only) trên Windows trước khi thử xóa lại."""
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def delete_project(work_root: Path, vid: str) -> dict:
    """Xóa sạch toàn bộ dữ liệu (video gốc đã tải, file tạm và thành phẩm out/) của ĐÚNG một dự án work/<vid>.

    Đảm bảo cô lập tuyệt đối:
      - Không bao giờ chạm tới thư mục dự án khác, thư mục hệ thống (_rate...), hay file ngoài work/.
      - Kiểm tra work_lock trước để chặn xóa khi có tiến trình pipeline đang chạy trên video này.
      - Đổi tên nguyên tử sang _deleting_<vid>_... trước khi xóa đệ quy: nếu có file đang mở ở trình phát video
        (VLC/Windows Media Player...), đổi tên sẽ thất bại ngay và giữ nguyên dự án thay vì xóa dở dang.
    """
    target = resolve_project_dir(work_root, vid)
    root = Path(work_root).resolve()
    freed_bytes, removed_files = project_disk_usage(target)

    # Bảo đảm không có tiến trình nào khác đang giữ khóa trên thư mục này
    with work_lock(target):
        pass

    trash = root / f"_deleting_{vid}_{os.getpid()}_{time.time_ns()}"
    try:
        os.rename(target, trash)
    except PermissionError as exc:
        raise PermissionError(
            f"Không thể xóa dự án {vid} vì có tệp đang được mở (ví dụ trình phát video hoặc tiến trình khác). "
            f"Hãy đóng trình phát rồi thử lại."
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"Không thể cô lập thư mục dự án {vid} để xóa: {exc}") from exc

    shutil.rmtree(trash, onerror=_on_rm_error)
    return {
        "ok": True,
        "id": vid,
        "freed_bytes": freed_bytes,
        "removed_files": removed_files,
    }
