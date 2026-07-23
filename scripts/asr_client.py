"""轻量 ASR HTTP 客户端。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx


class ASRError(RuntimeError):
    """ASR 服务调用失败。"""


class ASRClient:
    """调用 multipart/form-data ASR 接口并处理重试。"""

    def __init__(
        self,
        url: str,
        language: str = "auto",
        timeout: float = 1800,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not url.startswith(("http://", "https://")):
            raise ValueError("ASR URL 必须使用 http:// 或 https://")
        if timeout <= 0:
            raise ValueError("timeout 必须大于 0")
        if max_retries < 1:
            raise ValueError("max_retries 必须至少为 1")
        self.url = url
        self.language = language
        self.timeout = timeout
        self.max_retries = max_retries
        self.transport = transport

    async def transcribe(self, path: Path) -> dict[str, Any]:
        """上传一个音频文件并返回 text、language 和 task_id。"""
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(
                    timeout=self.timeout,
                    transport=self.transport,
                ) as client:
                    with path.open("rb") as audio:
                        response = await client.post(
                            self.url,
                            params={"language": self.language},
                            files={"file": (path.name, audio)},
                        )
                if 400 <= response.status_code < 500:
                    raise ASRError(
                        f"ASR 请求被拒绝（HTTP {response.status_code}）："
                        f"{response.text[:500]}"
                    )
                response.raise_for_status()
                try:
                    data = response.json()
                except json.JSONDecodeError as exc:
                    raise ASRError("ASR 返回内容不是有效 JSON") from exc
                text = data.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ASRError("ASR 返回的 text 为空或格式错误")
                return {
                    "text": text.strip(),
                    "language": data.get("language"),
                    "task_id": data.get("task_id"),
                }
            except ASRError:
                raise
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.HTTPStatusError,
            ) as exc:
                last_error = exc
                retryable = (
                    not isinstance(exc, httpx.HTTPStatusError)
                    or exc.response.status_code >= 500
                )
                if not retryable or attempt + 1 >= self.max_retries:
                    break
                await asyncio.sleep(0.1 * (2**attempt))
        raise ASRError(f"ASR 调用失败，已尝试 {self.max_retries} 次：{last_error}")
