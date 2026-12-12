"""Run synthetic conversations with the configured model, or score external predictions."""
import argparse
import json
import sys
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from dreamlayer.config import load_config
from dreamlayer.recall import Event, Recall
from dreamlayer.scheduler import build_engine


def replay(case, engine):
    now = datetime(2026, 4, 12, 10, tzinfo=timezone(timedelta(hours=8)))
    with TemporaryDirectory() as root:
        store = Recall(Path(root), engine)
        for i, text in enumerate(case["history"]):
            event = Event(str(i), now - timedelta(days=100-i), text)
            row = store.observe(event, mode="history", now=event.at)
            if row["reason"] not in ("history", "closed"):
                raise RuntimeError(f"history {case['id']}: {row['reason']}")
        news = Event("new", now, case["event"], case["source"])
        row = store.observe(news, mode="suggest", now=now)
        if row["reason"] in ("invalid_event", "invalid_analysis", "model_error"):
            raise RuntimeError(f"event {case['id']}: {row['reason']}")
        return {"id": case["id"], "ask": row["status"] == "ask", "decision": row}


def score(cases, rows):
    predicted = {row["id"]: row["ask"] for row in rows}
    if (len(predicted) != len(rows) or set(predicted) != {case["id"] for case in cases}
            or any(type(v) is not bool for v in predicted.values())):
        raise ValueError("one boolean prediction per case required")
    out = dict(hits=0, false_alarms=[], missed=[], quiet=0)
    for case in cases:
        want, got = case["ask"], predicted[case["id"]]
        if want == got:
            out["hits" if got else "quiet"] += 1
        else:
            out["missed" if want else "false_alarms"].append(case["id"])
    return out


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", action="store_true", help="uses the configured model and may incur cost")
    source.add_argument("--predictions", type=Path, help="score a JSONL file offline")
    parser.add_argument("--config-dir", default="config")
    args = parser.parse_args()
    cases = read(Path(__file__).with_name("personal.jsonl"))
    if args.run:
        with redirect_stdout(sys.stderr):
            engine = build_engine(load_config(args.config_dir), fake=False)
        rows = []
        for case in cases:
            row = replay(case, engine)
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    else:
        rows = read(args.predictions)
    print(json.dumps(score(cases, rows)), file=sys.stderr if args.run else sys.stdout)


if __name__ == "__main__":
    main()
