"""Gọi mô hình ngôn ngữ: Gemini API (mặc định) hoặc Ollama chạy local. Luôn yêu cầu trả JSON."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from dub.utils import log


class LLMError(RuntimeError):
    pass


def parse_json(text: str):
    """Đọc JSON từ câu trả lời, chịu được rào ```json, chữ thừa và backticks bên trong chuỗi JSON."""
    raw = text.strip()
    if not raw:
        raise LLMError("Câu trả lời rỗng, không có JSON")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Thử tách rào ```json ... ``` (dùng rfind để không bị cắt sớm nếu JSON chứa ``` bên trong chuỗi)
    open_m = re.search(r"```(?:json)?\s*", raw)
    if open_m:
        close_idx = raw.rfind("```")
        if close_idx > open_m.end():
            fenced = raw[open_m.end():close_idx].strip()
            try:
                return json.loads(fenced)
            except json.JSONDecodeError:
                pass
    # Quét bằng JSONDecoder.raw_decode từ mỗi dấu '[' hoặc '{' đầu tiên hợp lệ
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(raw):
        cands = [i for i in (raw.find("[", pos), raw.find("{", pos)) if i >= 0]
        if not cands:
            break
        start = min(cands)
        try:
            obj, _ = decoder.raw_decode(raw, start)
            return obj
        except json.JSONDecodeError:
            pos = start + 1
    raise LLMError(f"JSON hỏng hoặc không tìm thấy JSON; đầu câu trả lời: {raw[:200]}")


class RateLimiter:
    def __init__(self, per_minute: float):
        self.interval = 60.0 / per_minute if per_minute and per_minute > 0 else 0.0
        self.last: float | None = None

    def wait(self) -> None:
        if self.last is not None and self.interval > 0:
            delay = self.last + self.interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        self.last = time.monotonic()


class GeminiClient:
    def __init__(self, cfg: dict, max_retries: int = 6):
        from google import genai

        key_env = cfg.get("api_key_env", "GEMINI_API_KEY")
        key = os.environ.get(key_env) or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise LLMError(
                f"Chưa có API key Gemini. Lấy key miễn phí ở https://aistudio.google.com/apikey rồi đặt "
                f"biến môi trường {key_env} (xem README)."
            )
        self.client = genai.Client(api_key=key)
        self.model = cfg.get("model", "gemini-3.5-flash-lite")
        self.temperature = float(cfg.get("temperature", 0.3))
        self.limiter = RateLimiter(float(cfg.get("requests_per_minute", 8)))
        self.max_retries = max_retries
        self.name = f"Gemini {self.model}"

    def generate(self, prompt: str) -> str:
        from google.genai import errors, types

        config = types.GenerateContentConfig(temperature=self.temperature, response_mime_type="application/json")
        backoff = 5.0
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=prompt, config=config)
                text = resp.text or ""
                if not text.strip():
                    raise LLMError("Gemini trả về rỗng (có thể bị bộ lọc an toàn chặn)")
                return text
            except errors.APIError as exc:
                code = getattr(exc, "code", None)
                if code == 404:
                    raise LLMError(
                        f"Model '{self.model}' không tồn tại. Lấy ID model mới trong AI Studio và sửa "
                        f"translate.gemini.model trong config.yaml."
                    ) from exc
                if code in (400, 401, 403) and "API key" in str(exc):
                    raise LLMError(f"API key Gemini không hợp lệ: {exc}") from exc
                if attempt >= self.max_retries or code not in (429, 500, 502, 503, 504):
                    raise
                m = re.search(r"retry in ([\d.]+)s|retryDelay['\"]?:\s*['\"]?(\d+)", str(exc))
                hint = float(next(g for g in m.groups() if g)) if m else 0.0
                delay = max(backoff, hint + 1)
                log.warning("Gemini lỗi %s, thử lại sau %.0f giây (lần %d/%d)...", code, delay, attempt + 1,
                            self.max_retries)
                time.sleep(delay)
                backoff = min(backoff * 2, 120)
            except LLMError:
                if attempt >= self.max_retries:
                    raise
                time.sleep(backoff)
        raise LLMError("Gemini: hết lượt thử lại")


class OllamaClient:
    def __init__(self, cfg: dict, max_retries: int = 3):
        self.host = cfg.get("host", "http://localhost:11434").rstrip("/")
        self.model = cfg.get("model", "qwen2.5:7b")
        self.options = {"temperature": float(cfg.get("temperature", 0.3)), "num_ctx": int(cfg.get("num_ctx", 8192))}
        self.max_retries = max_retries
        self.name = f"Ollama {self.model}"

    def generate(self, prompt: str) -> str:
        body = json.dumps({
            "model": self.model, "stream": False, "format": "json", "options": self.options,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(f"{self.host}/api/chat", data=body,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=900) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                content = (data.get("message") or {}).get("content")
                if not isinstance(content, str):
                    raise LLMError(f"Ollama trả phản hồi thiếu 'message.content': {str(data)[:200]}")
                return content
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                if attempt >= self.max_retries:
                    raise LLMError(f"Không gọi được Ollama ở {self.host}: {exc}. Đã chạy 'ollama serve' "
                                   f"và 'ollama pull {self.model}' chưa?") from exc
                time.sleep(3 * (attempt + 1))
        raise LLMError("Ollama: hết lượt thử lại")


def make_client(cfg: dict):
    provider = cfg.get("provider", "gemini")
    retries = int(cfg.get("max_retries", 6))
    if provider == "gemini":
        return GeminiClient(cfg.get("gemini", {}), retries)
    if provider == "ollama":
        return OllamaClient(cfg.get("ollama", {}), retries)
    raise ValueError(f"translate.provider không hợp lệ: {provider}")
