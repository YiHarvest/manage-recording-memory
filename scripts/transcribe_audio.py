# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx>=0.27"]
# ///
"""把一个本地音频文件发送到 ASR 接口。"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from asr_client import ASRClient, ASRError
from memory_store import atomic_write_text

DEFAULT_ASR_URL = "http://183.147.142.111:25570/api/v1/asr"


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="把一个音频文件转成文字")
    result.add_argument("audio", type=Path, help="本地音频文件")
    result.add_argument(
        "--url",
        default=os.environ.get("ASR_URL", DEFAULT_ASR_URL),
        help="ASR 接口地址，也可通过 ASR_URL 设置",
    )
    result.add_argument(
        "--language",
        default=os.environ.get("ASR_LANGUAGE", "auto"),
        help="识别语言，也可通过 ASR_LANGUAGE 设置",
    )
    result.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("ASR_TIMEOUT_SECONDS", "1800")),
        help="请求超时秒数",
    )
    result.add_argument(
        "--max-retries",
        type=int,
        default=int(os.environ.get("ASR_MAX_RETRIES", "3")),
        help="最大尝试次数",
    )
    result.add_argument("--text-output", type=Path, help="保存纯文本逐字稿")
    result.add_argument("--json-output", type=Path, help="保存完整 JSON 结果")
    return result


async def run(args: argparse.Namespace) -> dict[str, object]:
    audio = args.audio.expanduser().resolve()
    if not audio.is_file():
        raise ValueError(f"音频文件不存在：{audio}")
    if audio.stat().st_size == 0:
        raise ValueError(f"音频文件为空：{audio}")
    client = ASRClient(
        args.url,
        language=args.language,
        timeout=args.timeout,
        max_retries=args.max_retries,
    )
    data = await client.transcribe(audio)
    result: dict[str, object] = {
        "audio_path": str(audio),
        "text": data["text"],
        "language": data.get("language"),
        "task_id": data.get("task_id"),
        "asr_url": args.url,
        "transport_encrypted": args.url.startswith("https://"),
    }
    if args.text_output:
        text_output = args.text_output.expanduser().resolve()
        atomic_write_text(text_output, str(data["text"]) + "\n")
        result["text_output"] = str(text_output)
    if args.json_output:
        json_output = args.json_output.expanduser().resolve()
        result["json_output"] = str(json_output)
        atomic_write_text(
            json_output,
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        )
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        result = asyncio.run(run(args))
    except (ASRError, OSError, ValueError) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
