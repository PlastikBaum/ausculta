"""DeepSeek 客户端：优先环境变量，其次 dsh 凭据库；无 Key 时抛出异常由上层降级。

    from llm_client import DeepSeekClient
    client = DeepSeekClient()
    client.available()        # 有没有 Key
    client.chat(system, user) # {"text", "model", "usage", "latency_ms"}
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

API_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_MODEL = "deepseek-chat"
CRED_PATH = Path(os.environ.get("USERPROFILE", "")) / ".dsh" / ".credentials.yaml"


def _key_from_dsh() -> str | None:
    """dsh 把凭据存在 ~/.dsh/.credentials.yaml 的 refs 下，格式为 名称: sk-xxx。"""
    try:
        text = CRED_PATH.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"DEEPSEEK_API_KEY:\s*(\S+)", text)
    if not m:
        return None
    return m.group(1).strip().strip("\"'")


class DeepSeekClient:
    def __init__(self, model: str = DEFAULT_MODEL, timeout: int = 40, retries: int = 2):
        self.model = model
        self.timeout = timeout
        self.retries = retries
        self.key = os.environ.get("DEEPSEEK_API_KEY") or _key_from_dsh()
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def available(self) -> bool:
        return bool(self.key)

    def chat(self, system: str, user: str, max_tokens: int = 512, temperature: float = 0.2) -> dict:
        if not self.key:
            raise RuntimeError("未配置 DEEPSEEK_API_KEY")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        body = json.dumps(payload).encode("utf-8")
        last_error: Exception | None = None

        for attempt in range(self.retries + 1):
            started = time.perf_counter()
            req = urllib.request.Request(
                API_URL, data=body, method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                usage = data.get("usage") or {}
                self.calls += 1
                self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
                self.completion_tokens += int(usage.get("completion_tokens") or 0)
                return {
                    "text": data["choices"][0]["message"]["content"].strip(),
                    "model": data.get("model", self.model),
                    "usage": usage,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200]
                last_error = RuntimeError(f"HTTP {exc.code}: {detail}")
                if exc.code in (401, 402, 403):
                    break  # 鉴权或余额问题，重试无意义
            except Exception as exc:  # noqa: BLE001
                last_error = exc
            time.sleep(1.5 * (attempt + 1))

        raise RuntimeError(f"DeepSeek 调用失败：{last_error}")

    def chat_stream(self, system: str, user: str, max_tokens: int = 512, temperature: float = 0.2):
        """逐块产出文本片段。DeepSeek 的 SSE 每行以 data: 开头，[DONE] 结束。"""
        if not self.key:
            raise RuntimeError("未配置 DEEPSEEK_API_KEY")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        req = urllib.request.Request(
            API_URL, data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                usage = chunk.get("usage")
                if usage:
                    self.last_usage = usage
                    self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
                    self.completion_tokens += int(usage.get("completion_tokens") or 0)
                delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                text = delta.get("content")
                if text:
                    yield text
        self.calls += 1

    def usage_report(self) -> dict:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }
