# /// script
# requires-python = ">=3.11"
# dependencies = ["python-docx>=1.1"]
# ///
"""从本地录音库的一条记录生成 Word 文档。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

from memory_store import connect, memory_root, now_utc_iso, record_dict, safe_filename


def set_font(run, size: float, bold: bool = False) -> None:
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    run.font.size = Pt(size)
    run.bold = bold


def add_heading(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    set_font(paragraph.add_run(text), 14, True)


def create_document(record: dict[str, object], output: Path) -> None:
    document = Document()
    title = str(record["title"])
    title_paragraph = document.add_paragraph()
    title_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(title_paragraph.add_run(title), 18, True)

    for line in (
        f"录音 ID：{record['id']}",
        f"原始文件：{record['original_filename']}",
        f"录音时间：{record['recorded_at']}",
        f"识别语言：{record.get('language') or '未知'}",
    ):
        paragraph = document.add_paragraph()
        set_font(paragraph.add_run(line), 10)

    summary = str(record.get("summary") or "")
    if summary:
        add_heading(document, "摘要")
        set_font(document.add_paragraph().add_run(summary), 12)

    topics = record.get("topics") or []
    keywords = record.get("keywords") or []
    if topics or keywords:
        add_heading(document, "主题与关键词")
        if topics:
            set_font(document.add_paragraph().add_run("主题：" + "、".join(topics)), 12)
        if keywords:
            set_font(
                document.add_paragraph().add_run("关键词：" + "、".join(keywords)),
                12,
            )

    actions = record.get("action_items") or []
    if actions:
        add_heading(document, "待办")
        for item in actions:
            owner = item.get("owner") or "未注明"
            deadline = item.get("deadline") or "未注明"
            paragraph = document.add_paragraph(style="List Bullet")
            set_font(
                paragraph.add_run(
                    f"{item['content']}（负责人：{owner}；期限：{deadline}）"
                ),
                12,
            )

    add_heading(document, "原始逐字稿")
    transcript = str(record["transcript"])
    chunks = [
        chunk.strip()
        for chunk in re.split(r"(?:\r?\n)+|(?<=[。！？!?])\s*", transcript)
        if chunk.strip()
    ]
    for chunk in chunks:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.first_line_indent = Pt(24)
        paragraph.paragraph_format.line_spacing = 1.5
        paragraph.paragraph_format.space_after = Pt(8)
        set_font(paragraph.add_run(chunk), 12)

    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{output.name}.",
        suffix=".docx",
        dir=output.parent,
    )
    os.close(descriptor)
    try:
        document.save(temporary)
        os.replace(temporary, output)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description="为一条录音生成 Word 文档")
    parser.add_argument("id", type=int)
    parser.add_argument("--memory-dir", type=Path, help="录音库目录")
    parser.add_argument("--output", type=Path, help="目标 .docx 路径")
    args = parser.parse_args()
    try:
        root = memory_root(args.memory_dir)
        with connect(root) as connection:
            row = connection.execute(
                "SELECT * FROM recordings WHERE id = ?", (args.id,)
            ).fetchone()
            if not row:
                raise ValueError(f"录音不存在：{args.id}")
            record = record_dict(row, include_transcript=True)
            recorded = datetime.fromisoformat(str(record["recorded_at"]))
            year, week, _ = recorded.isocalendar()
            output = (
                args.output.expanduser().resolve()
                if args.output
                else root
                / "documents"
                / f"{year}-W{week:02d}"
                / (
                    f"{recorded:%Y%m%d-%H%M}_"
                    f"{safe_filename(str(record['title']))}_{record['id']}.docx"
                )
            )
            create_document(record, output)
            connection.execute(
                "UPDATE recordings SET document_path = ?, updated_at = ? WHERE id = ?",
                (str(output), now_utc_iso(), args.id),
            )
        print(
            json.dumps(
                {
                    "recording_id": args.id,
                    "document_path": str(output),
                    "size_bytes": output.stat().st_size,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
