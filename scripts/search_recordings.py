"""检索本地 SQLite 个人录音库。"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from memory_store import connect, date_boundary, memory_root, record_dict


def build_parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="检索本地个人录音库")
    result.add_argument("--memory-dir", type=Path, help="录音库目录")
    commands = result.add_subparsers(dest="command", required=True)

    search = commands.add_parser("search", help="全文关键词检索")
    search.add_argument("query")
    add_filters(search)
    search.add_argument("--include-transcript", action="store_true")

    listing = commands.add_parser("list", help="按时间列出录音")
    add_filters(listing)

    get = commands.add_parser("get", help="读取一条录音")
    get.add_argument("id", type=int)
    get.add_argument("--include-transcript", action="store_true")

    actions = commands.add_parser("action-items", help="汇总待办")
    actions.add_argument("--start")
    actions.add_argument("--end")

    weeks = commands.add_parser("weeks", help="列出有录音的 ISO 周")
    weeks.add_argument("--limit", type=int, default=52)
    return result


def add_filters(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start", help="开始日期或 ISO 时间，含边界")
    parser.add_argument("--end", help="结束日期或 ISO 时间，不含边界")
    parser.add_argument("--limit", type=int, default=100)


def bounded_limit(value: int) -> int:
    if value < 1:
        raise ValueError("limit 必须大于 0")
    return min(value, 500)


def conditions(args: argparse.Namespace) -> tuple[list[str], list[object]]:
    clauses: list[str] = []
    values: list[object] = []
    start = date_boundary(getattr(args, "start", None))
    end = date_boundary(getattr(args, "end", None))
    if start:
        clauses.append("recorded_at >= ?")
        values.append(start)
    if end:
        clauses.append("recorded_at < ?")
        values.append(end)
    return clauses, values


def query_records(
    connection: sqlite3.Connection,
    args: argparse.Namespace,
) -> list[dict[str, object]]:
    clauses, values = conditions(args)
    if args.command == "search":
        pattern = f"%{args.query}%"
        clauses.append(
            "("
            "title LIKE ? OR summary LIKE ? OR transcript LIKE ? OR "
            "topics LIKE ? OR keywords LIKE ? OR action_items LIKE ?"
            ")"
        )
        values.extend([pattern] * 6)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    values.append(bounded_limit(args.limit))
    rows = connection.execute(
        f"SELECT * FROM recordings {where} ORDER BY recorded_at DESC, id DESC LIMIT ?",
        values,
    ).fetchall()
    include = bool(getattr(args, "include_transcript", False))
    return [record_dict(row, include_transcript=include) for row in rows]


def action_items(
    connection: sqlite3.Connection,
    args: argparse.Namespace,
) -> list[dict[str, object]]:
    clauses, values = conditions(args)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = connection.execute(
        f"SELECT * FROM recordings {where} ORDER BY recorded_at DESC, id DESC",
        values,
    ).fetchall()
    output: list[dict[str, object]] = []
    for row in rows:
        record = record_dict(row)
        for item in record["action_items"]:
            output.append(
                {
                    **item,
                    "recording_id": record["id"],
                    "title": record["title"],
                    "recorded_at": record["recorded_at"],
                }
            )
    return output


def week_list(
    connection: sqlite3.Connection,
    limit: int,
) -> list[dict[str, object]]:
    counts: dict[tuple[int, int], int] = {}
    for row in connection.execute(
        "SELECT recorded_at FROM recordings ORDER BY recorded_at DESC"
    ):
        parsed = datetime.fromisoformat(row["recorded_at"])
        year, week, _ = parsed.isocalendar()
        counts[(year, week)] = counts.get((year, week), 0) + 1
    return [
        {"iso_week": f"{year}-W{week:02d}", "recording_count": count}
        for (year, week), count in list(counts.items())[: bounded_limit(limit)]
    ]


def execute(args: argparse.Namespace) -> dict[str, object]:
    root = memory_root(args.memory_dir)
    with connect(root) as connection:
        if args.command in {"search", "list"}:
            records = query_records(connection, args)
            return {"count": len(records), "records": records}
        if args.command == "get":
            row = connection.execute(
                "SELECT * FROM recordings WHERE id = ?", (args.id,)
            ).fetchone()
            if not row:
                raise ValueError(f"录音不存在：{args.id}")
            return {
                "record": record_dict(
                    row,
                    include_transcript=args.include_transcript,
                )
            }
        if args.command == "action-items":
            items = action_items(connection, args)
            return {"count": len(items), "action_items": items}
        weeks = week_list(connection, args.limit)
        return {"count": len(weeks), "weeks": weeks}


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = execute(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
