"""A personal, event-driven store. One directory per owner and trust boundary."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .engine import Engine
from .privacy import assert_journal_safe, redact
from .recall_policy import analyze, decide, prompt_for, shortlist, silent

# Also apply the floor when running as a standalone Hermes plugin, without a config directory.
SECRET_PATTERNS = (
    r"sk-[\w-]{16,}", r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{30,}",
    r"(?i)(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S{6,}",
    r"(?i)bearer\s+[A-Za-z0-9._-]{20,}",
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY, since TEXT NOT NULL, ts REAL NOT NULL,
    wish TEXT, blockers TEXT, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    event_key TEXT PRIMARY KEY, observed REAL NOT NULL, status TEXT NOT NULL,
    memory_id TEXT, result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_status ON observations(status, observed);
"""


@dataclass(frozen=True)
class Event:
    id: str
    at: datetime
    text: str
    source: str = "user"

    @classmethod
    def from_json(cls, line: str):
        obj = json.loads(line)
        if not isinstance(obj, dict) or set(obj) != {"source", "at", "id", "text"}:
            raise ValueError("expected source, at, id, text")
        if not all(isinstance(value, str) for value in obj.values()):
            raise ValueError("expected text fields")
        return cls(obj["id"], datetime.fromisoformat(obj["at"]), obj["text"], obj["source"])


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _memories(db, include_offered=False) -> list[dict]:
    rows = db.execute("SELECT id,since,wish,blockers,state FROM memories "
                      "WHERE state='open' OR (? AND state='offered') ORDER BY ts DESC", (include_offered,))
    return [dict(id=k, since=at, wish=w, blockers=json.loads(b), state=s) for k, at, w, b, s in rows]


def _remember(db, wish, blockers, at):
    mid = _hash(" ".join(wish.casefold().split()))[:20]
    prior = db.execute("SELECT state, blockers FROM memories WHERE id=?", (mid,)).fetchone()
    if prior is None:
        db.execute("INSERT INTO memories VALUES(?,?,?,?,?,'open')",
                   (mid, at.isoformat(), at.timestamp(), wish, _dump(blockers)))
    elif prior[0] == "open":
        combined = list(dict.fromkeys([*json.loads(prior[1]), *blockers]))
        db.execute("UPDATE memories SET blockers=?, ts=max(ts, ?) WHERE id=?",
                   (_dump(combined), at.timestamp(), mid))
    return mid


def _retire(db, mid, state):
    # Keep only a tombstone so that a replay cannot resurrect an old wish.
    changed = db.execute("UPDATE memories SET wish=NULL, blockers=NULL, state=? "
                         "WHERE id=? AND state!='forgotten'", (state, mid)).rowcount
    db.execute("UPDATE observations SET result=? WHERE memory_id=?", (_dump(silent(state)), mid))
    return bool(changed)


class Recall:
    def __init__(self, directory: Path, engine: Engine | None = None, *, disabled=(), patterns=()):
        self.directory = Path(directory).resolve()
        self.engine = engine
        self.disabled = set(disabled)
        self.patterns = (*SECRET_PATTERNS, *patterns)

    def _db(self):
        path = (self.directory / "recall.sqlite3").resolve()
        assert_journal_safe(path)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=3)
        db.execute("PRAGMA secure_delete=ON")
        db.executescript(SCHEMA)
        return db

    def memories(self, *, include_offered=False) -> list[dict]:
        with closing(self._db()) as db:
            return _memories(db, include_offered)

    def recent(self, limit: int = 10) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT result FROM observations ORDER BY rowid DESC LIMIT ?", (limit,))
            return [json.loads(r[0]) for r in rows]

    def forget(self, mid: str) -> bool:
        with closing(self._db()) as db, db:
            return _retire(db, mid, "forgotten")

    def observe(self, event: Event, *, mode="shadow", now: datetime | None = None) -> dict:
        now = now or datetime.now().astimezone()
        if mode not in ("shadow", "suggest", "history"):
            raise ValueError("unknown mode")
        if event.source not in ("user", "calendar", "mail"):
            return silent("unsupported")
        if "user" in self.disabled or event.source in self.disabled:
            return silent("disabled")
        if (not isinstance(event.text, str) or not event.text.strip() or len(event.text) > 4000
                or not isinstance(event.id, str) or not event.id.strip() or len(event.id) > 256
                or event.at.utcoffset() is None or now.utcoffset() is None or event.at > now):
            return silent("invalid_event")
        # Don't truncate a message: a qualification or withdrawal at the end matters.
        if redact(event.text, self.patterns)[1]:
            return silent("sensitive")
        key = _hash(_dump([event.source, event.id]))
        with closing(self._db()) as db:
            if db.execute("SELECT 1 FROM observations WHERE event_key=?", (key,)).fetchone():
                return silent("duplicate")
            candidates = shortlist([m for m in _memories(db)
                                    if datetime.fromisoformat(m["since"]) < event.at
                                    and not redact(_dump(m), self.patterns)[1]], event.text)
        if not candidates and event.source != "user":
            return silent("no_prior_intention")
        prompt = prompt_for(candidates, event.text, event.source, event.at, now)
        # Do not hold a SQLite transaction across a model call.
        if self.engine is None:
            raise ValueError("an engine is required to process events")
        try:
            raw = self.engine.complete(prompt, temperature=0.0, max_tokens=1200)
        except Exception:
            # Exceptions from providers can include the full request. Don't echo it into logs.
            return silent("model_error")
        try:
            additions, closures, match = analyze(raw, event.text, candidates, event.source)
        except (ValueError, RecursionError):
            return silent("invalid_analysis")

        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM observations WHERE event_key=?", (key,)).fetchone():
                return silent("duplicate")
            for mid, state in closures.items():
                _retire(db, mid, state)
            changed = {_remember(db, wish, blockers, event.at) for wish, blockers in additions}
            # A concurrent event may have closed, used or added constraints to a wish.
            available = {m["id"]: m for m in _memories(db)
                         if m["id"] not in changed and m == candidates.get(m["id"])}
            cooling = db.execute("SELECT 1 FROM observations WHERE status=? AND observed>? LIMIT 1",
                                 ("ask" if mode == "suggest" else "shadow", now.timestamp()-86400))
            decision = decide(match, available, event.text, event.at, now, mode, bool(cooling.fetchone()))
            if closures:
                decision = silent("closed")
            if redact(decision.get("question", ""), self.patterns)[1]:
                decision = silent("sensitive")
            if decision["status"] == "ask":
                db.execute("UPDATE memories SET state='offered' WHERE id=?", (decision["id"],))
            record = dict(decision, source=event.source, at=event.at.isoformat())
            db.execute("INSERT INTO observations VALUES(?,?,?,?,?)",
                       (key, now.timestamp(), decision["status"], decision.get("id"), _dump(record)))
            return record
