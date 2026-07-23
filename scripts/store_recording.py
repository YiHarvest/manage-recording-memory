"""把音频、逐字稿和模型生成的结构化分析保存到本地录音库。"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from memory_store import (
    atomic_copy,
    atomic_write_text,
    connect,
    file_sha256,
    load_json,
    memory_root,
    normalize_analysis,
    now_utc_iso,
    record_dict,
    safe_filename,
    utc_iso_from_timestamp,
)


def build_parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="维护本地个人录音库")
    result.add_argument("--memory-dir", type=Path, help="录音库目录")
    commands = result.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="新增一条录音")
    add.add_argument("audio", type=Path)
    add.add_argument("--transcript-file", type=Path, help="UTF-8 逐字稿")
    add.add_argument("--asr-json", type=Path, help="transcribe_audio.py 的 JSON 结果")
    add.add_argument("--analysis-file", type=Path, help="结构化分析 JSON")

    update = commands.add_parser("update", help="更新一条录音的结构化分析")
    update.add_argument("id", type=int)
    update.add_argument("--analysis-file", type=Path, required=True)
    return result


def add_recording(args: argparse.Namespace) -> dict[str, object]:
    audio = args.audio.expanduser().resolve()
    if not audio.is_file() or audio.stat().st_size == 0:
        raise ValueError(f"音频文件不存在或为空：{audio}")
    if not args.transcript_file and not args.asr_json:
        raise ValueError("--transcript-file 和 --asr-json 至少提供一个")

    asr_data: dict[str, object] = {}
    if args.asr_json:
        asr_data = load_json(args.asr_json.expanduser().resolve())
    if args.transcript_file:
        transcript = (
            args.transcript_file.expanduser().resolve().read_text(encoding="utf-8")
        )
    else:
        transcript = asr_data.get("text")
    if not isinstance(transcript, str) or not transcript.strip():
        raise ValueError("逐字稿不能为空")
    transcript = transcript.strip()

    analysis_data = (
        load_json(args.analysis_file.expanduser().resolve())
        if args.analysis_file
        else None
    )
    analysis = normalize_analysis(analysis_data, audio.stem)
    root = memory_root(args.memory_dir)
    sha256 = file_sha256(audio)

    with connect(root) as connection:
        duplicate = connection.execute(
            "SELECT * FROM recordings WHERE sha256 = ?", (sha256,)
        ).fetchone()
        if duplicate:
            return {
                "created": False,
                "duplicate": True,
                "record": record_dict(duplicate),
            }

        prefix = sha256[:16]
        audio_target = root / "audio" / f"{prefix}_{safe_filename(audio.name)}"
        transcript_target = root / "transcripts" / f"{prefix}.txt"
        atomic_copy(audio, audio_target)
        atomic_write_text(transcript_target, transcript + "\n")
        now = now_utc_iso()
        cursor = connection.execute(
            """
            INSERT INTO recordings (
                sha256, original_filename, stored_audio_path, transcript_path,
                transcript, title, summary, topics, keywords, action_items,
                language, asr_task_id, recorded_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sha256,
                audio.name,
                str(audio_target),
                str(transcript_target),
                transcript,
                analysis["title"],
                analysis["summary"],
                json.dumps(analysis["topics"], ensure_ascii=False),
                json.dumps(analysis["keywords"], ensure_ascii=False),
                json.dumps(analysis["action_items"], ensure_ascii=False),
                asr_data.get("language"),
                asr_data.get("task_id"),
                utc_iso_from_timestamp(audio.stat().st_mtime),
                now,
                now,
            ),
        )
        row = connection.execute(
            "SELECT * FROM recordings WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return {"created": True, "duplicate": False, "record": record_dict(row)}


def update_recording(args: argparse.Namespace) -> dict[str, object]:
    root = memory_root(args.memory_dir)
    analysis_data = load_json(args.analysis_file.expanduser().resolve())
    with connect(root) as connection:
        existing = connection.execute(
            "SELECT id, title FROM recordings WHERE id = ?", (args.id,)
        ).fetchone()
        if not existing:
            raise ValueError(f"录音不存在：{args.id}")
        analysis = normalize_analysis(
            analysis_data,
            fallback_title=existing["title"],
        )
        connection.execute(
            """
            UPDATE recordings
            SET title = ?, summary = ?, topics = ?, keywords = ?,
                action_items = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                analysis["title"],
                analysis["summary"],
                json.dumps(analysis["topics"], ensure_ascii=False),
                json.dumps(analysis["keywords"], ensure_ascii=False),
                json.dumps(analysis["action_items"], ensure_ascii=False),
                now_utc_iso(),
                args.id,
            ),
        )
        row = connection.execute(
            "SELECT * FROM recordings WHERE id = ?", (args.id,)
        ).fetchone()
    return {"updated": True, "record": record_dict(row)}


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = (
            add_recording(args) if args.command == "add" else update_recording(args)
        )
    except (OSError, ValueError, json.JSONDecodeError, sqlite3.Error) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
