"""个人录音库的 SQLite 与文件操作。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

JSON_FIELDS = ("topics", "keywords", "action_items")


def memory_root(value: str | Path | None = None) -> Path:
    configured = value or os.environ.get("RECORDING_MEMORY_DIR")
    return (
        Path(configured).expanduser().resolve()
        if configured
        else (Path.home() / "recording-memory").resolve()
    )


def connect(root: Path) -> sqlite3.Connection:
    root.mkdir(parents=True, exist_ok=True)
    for name in ("audio", "transcripts", "documents"):
        (root / name).mkdir(exist_ok=True)
    connection = sqlite3.connect(root / "memory.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS recordings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sha256 TEXT NOT NULL UNIQUE,
            original_filename TEXT NOT NULL,
            stored_audio_path TEXT NOT NULL,
            transcript_path TEXT NOT NULL,
            transcript TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            topics TEXT NOT NULL DEFAULT '[]',
            keywords TEXT NOT NULL DEFAULT '[]',
            action_items TEXT NOT NULL DEFAULT '[]',
            language TEXT,
            asr_task_id TEXT,
            recorded_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            document_path TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_recordings_recorded_at "
        "ON recordings(recorded_at)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_recordings_title ON recordings(title)"
    )
    return connection


def record_dict(row: sqlite3.Row, include_transcript: bool = False) -> dict[str, Any]:
    result = dict(row)
    for field in JSON_FIELDS:
        try:
            result[field] = json.loads(result[field])
        except (json.JSONDecodeError, TypeError):
            result[field] = []
    if not include_transcript:
        result.pop("transcript", None)
    return result


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_filename(value: str, fallback: str = "recording") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" ._")
    return cleaned or fallback


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            target.write(text)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    os.close(fd)
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON 顶层必须是对象：{path}")
    return data


def normalize_analysis(
    data: dict[str, Any] | None, fallback_title: str
) -> dict[str, Any]:
    source = data or {}
    title = source.get("title") or fallback_title
    summary = source.get("summary") or ""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("analysis.title 必须是非空字符串")
    if not isinstance(summary, str):
        raise ValueError("analysis.summary 必须是字符串")
    result: dict[str, Any] = {
        "title": title.strip(),
        "summary": summary.strip(),
    }
    for field in ("topics", "keywords"):
        value = source.get(field, [])
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in value
        ):
            raise ValueError(f"analysis.{field} 必须是字符串数组")
        result[field] = [item.strip() for item in value if item.strip()]
    action_items = source.get("action_items", [])
    if not isinstance(action_items, list):
        raise ValueError("analysis.action_items 必须是数组")
    normalized_items: list[dict[str, str | None]] = []
    for index, item in enumerate(action_items):
        if not isinstance(item, dict) or not isinstance(item.get("content"), str):
            raise ValueError(f"analysis.action_items[{index}] 必须包含字符串 content")
        content = item["content"].strip()
        if not content:
            raise ValueError(f"analysis.action_items[{index}].content 不能为空")
        normalized_items.append(
            {
                "content": content,
                "owner": _optional_string(item.get("owner")),
                "deadline": _optional_string(item.get("deadline")),
            }
        )
    result["action_items"] = normalized_items
    return result


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("owner 和 deadline 必须是字符串或 null")
    return value.strip() or None


def utc_iso_from_timestamp(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def date_boundary(value: str | None) -> str | None:
    """把日期或 ISO 时间转为可用于 SQLite 比较的 UTC ISO 字符串。"""
    if not value:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            parsed = datetime.combine(date.fromisoformat(value), time.min).astimezone()
        else:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                parsed = parsed.astimezone()
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError as exc:
        raise ValueError(f"无效日期或 ISO 时间：{value}") from exc
