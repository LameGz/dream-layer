"""Local-only operator commands for the configured Hermes profile."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import hermes
from .recall import Event, Recall


def configure(parser):
    commands = parser.add_subparsers(dest="operation", required=True)
    history = commands.add_parser("history", help="Count eligible user messages, or import explicitly")
    history.add_argument("--limit", type=int, default=50, help="Most recent messages (1 to 500)")
    history.add_argument("--apply", action="store_true", help="Submit selected messages to the Hermes model")
    events = commands.add_parser("events", help="Process calendar or mail JSONL, print questions only")
    events.add_argument("--input", required=True, type=Path)
    forget = commands.add_parser("forget", help="Remove a memory and its recorded question")
    forget.add_argument("id")
    for cmd in (history, events, forget, commands.add_parser("memories"), commands.add_parser("recent")):
        cmd.add_argument("--chat-id", default="", help="Required for a bound DM")


def _history(surface, owner, chat, limit):
    """Read eligible rows oldest first. Unsupported session schemas fail closed."""
    from hermes_constants import get_hermes_home

    path = get_hermes_home() / "state.db"
    if not 1 <= limit <= 500:
        raise ValueError("limit outside 1..500")
    sql = """
        SELECT m.id, m.content, m.timestamp, m.platform_message_id
        FROM messages m JOIN sessions s ON s.id=m.session_id
        WHERE s.source=? AND COALESCE(s.created_source,s.source)=s.source
          AND COALESCE(s.parent_session_id,'')='' AND COALESCE(s.thread_id,'')=''
          AND COALESCE(s.chat_type,'')=? AND COALESCE(s.user_id,'')=?
          AND COALESCE(s.chat_id,'')=? AND s.hidden=0 AND s.archived=0
          AND m.active=1 AND m._compressed_summary=0 AND m.role='user'
          AND typeof(m.content)='text' AND length(trim(m.content)) BETWEEN 1 AND 4000
          AND substr(ltrim(m.content),1,1) != '/'
        ORDER BY m.timestamp DESC, m.id DESC LIMIT ?
    """
    params = (surface, "dm" if chat else "", owner, chat, limit)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute(sql, params).fetchall()
    return [Event(f"message:{msg}" if msg else f"history:{key}",
                  datetime.fromtimestamp(ts, timezone.utc), content)
            for key, content, ts, msg in reversed(rows)]


def _external(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                event = Event.from_json(line)
                if event.source not in ("calendar", "mail"):
                    raise ValueError("external facts only")
                yield event


def _process(store, events, mode):
    summary = Counter()
    for event in events:
        row = store.observe(event, mode=mode, now=hermes._now())
        summary[row["reason"]] += 1
        if row["reason"] in ("invalid_event", "model_error", "invalid_analysis"):
            print(f"Stopped at item {sum(summary.values())} ({row['reason']}).", file=sys.stderr)
            return 1
        if row["status"] == "ask":
            print(row["question"], flush=True)
    if mode == "history":
        print(json.dumps(summary))
    return 0


def handle(ctx, args):
    from plugins.plugin_storage import plugin_data_dir

    surface = ctx.get_config("surface", "")
    mode = ctx.get_config("mode", "shadow")
    owner = str(ctx.get_config("owner_id", "") or "")
    chat = args.chat_id
    if surface in hermes.LOCAL and not chat:
        scope, owner = surface, ""
    elif surface and surface not in hermes.LOCAL and chat and owner:
        scope = hermes.dm_scope(surface, owner, chat)
    else:
        print("Configure a local surface or a DM surface with owner_id and --chat-id.", file=sys.stderr)
        return 1
    try:
        store = Recall(plugin_data_dir("dreamlayer") / scope, hermes.HermesEngine(ctx))
        if args.operation in ("memories", "recent"):
            rows = store.memories(include_offered=True) if args.operation == "memories" else store.recent()
            for row in rows:
                print(json.dumps(row, ensure_ascii=False))
        elif args.operation == "forget":
            return 0 if store.forget(args.id) else 1
        elif mode not in ("shadow", "suggest"):
            print("Processing is disabled.", file=sys.stderr)
            return 1
        elif args.operation == "history":
            events = _history(surface, owner, chat, args.limit)
            if not args.apply:
                print(json.dumps({"eligible": len(events), "model_calls": 0}))
            else:
                return _process(store, events, "history")
        elif args.operation == "events":
            return _process(store, _external(args.input), mode)
        return 0
    except (OSError, sqlite3.Error, ValueError, RuntimeError, TypeError, OverflowError) as exc:
        print(f"Dream Layer stopped ({type(exc).__name__}). Check inputs and profile.", file=sys.stderr)
        return 1
