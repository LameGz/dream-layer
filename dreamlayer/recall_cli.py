"""Line-oriented interface for personal agents and explicitly selected history."""
from __future__ import annotations

import json
import sys
from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from . import scheduler
from .config import load_config
from .engine import FakeEngine
from .recall import Event, Recall


def _print(row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def _demo(_args):
    """Replay fixed model extractions through the production decision and storage paths."""
    now = datetime(2026, 12, 12, 10, tzinfo=timezone(timedelta(hours=8)))
    wish, blocker = "我爸一直想回苏州看看", "换车太折腾"
    text = "下周我要自己开车去苏州出差。"

    def answer(remember=None, close=None, opportunity=None):
        return json.dumps(dict(remember=remember or [], close=close or [], opportunity=opportunity))

    for case in ("自驾解决了换车问题", "只提到同一座城市", "后来决定不去了"):
        with TemporaryDirectory() as tmp:
            engine = FakeEngine(answer([dict(wish=wish, blockers=[blocker])]))
            store = Recall(Path(tmp), engine)
            old = Event("old", now-timedelta(days=103), f"{wish}，但{blocker}，先算了。")
            store.observe(old, now=now, mode="history")
            mid = store.memories()[0]["id"]
            if case == "后来决定不去了":
                quote = "我爸说他已经不想去了"
                store.engine = FakeEngine(answer(close=[dict(id=mid, quote=quote, reason="cancelled")]))
                store.observe(Event("cancel", now-timedelta(days=5), quote), now=now, mode="history")
            match = dict(id=mid, changes=[dict(blocker=blocker, evidence="自己开车去苏州")],
                         same_context=True, confirmed=True, timely=True, appropriate=True,
                         question="你上次说爸爸嫌换车折腾，这次你开车去苏州，要问问他想不想一起吗？")
            news = text
            if case == "只提到同一座城市":
                news = "我又看到了一篇苏州游记。"
                match["changes"][0]["evidence"] = "苏州"
            store.engine = FakeEngine(answer(opportunity=match))
            row = store.observe(Event("new", now, news), mode="suggest", now=now)
            _print(dict(case=case, **row))
    return 0


def _inspect(args):
    store = Recall(args.data_dir)
    if args.command == "forget":
        removed = store.forget(args.id)
        _print({"forgotten": removed})
        return 0 if removed else 1
    for row in store.memories(include_offered=True) if args.command == "memories" else store.recent():
        _print(row)
    return 0


def _observe(args):
    if args.questions_only and args.mode != "suggest":
        print("--questions-only 只用于 --mode suggest", file=sys.stderr)
        return 1
    cfg = load_config(args.config_dir)
    source = nullcontext(sys.stdin) if args.input == "-" else open(args.input, encoding="utf-8-sig")
    disabled = {s for s, enabled in cfg.privacy.origin_switches.items() if not enabled}
    with source as stream:
        store = Recall(args.data_dir, disabled=disabled, patterns=cfg.privacy.redact_patterns)
        last = None
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = Event.from_json(line)
                if event.at.utcoffset() is None or (last and event.at < last):
                    raise ValueError
            except (ValueError, RecursionError):
                print(f"第 {number} 行格式或时间顺序错误", file=sys.stderr)
                return 1
            last = event.at
            if store.engine is None:
                with redirect_stdout(sys.stderr):
                    store.engine = scheduler.build_engine(cfg, fake=False)
            row = store.observe(event, mode=args.mode)
            if row["reason"] in ("invalid_event", "invalid_analysis", "model_error", "unsupported"):
                print(f"第 {number} 行处理失败 ({row['reason']})", file=sys.stderr)
                return 1
            if not args.questions_only:
                _print(row)
            elif row["status"] == "ask":
                print(row["question"], flush=True)
    return 0


def register_commands(sub):
    demo = sub.add_parser("demo", help="离线回放苏州案例和两种沉默场景")
    demo.set_defaults(func=_demo)
    observe = sub.add_parser("observe", help="从用户对话或新事件中发现重新可行的愿望")
    observe.add_argument("--input", default="-", help="UTF-8 JSONL，默认标准输入")
    observe.add_argument("--config-dir", default="config")
    observe.add_argument("--mode", choices=["history", "shadow", "suggest"], default="shadow")
    observe.add_argument("--questions-only", action="store_true", help="只输出通过检查的问题")
    observe.set_defaults(func=_observe)
    memories = sub.add_parser("memories", help="查看仍在等待和已经提过的愿望")
    recent = sub.add_parser("recent", help="查看最近十次判断和依据")
    forget = sub.add_parser("forget", help="删除一条愿望以及对应提问的文本")
    forget.add_argument("id")
    for cmd in (observe, memories, recent, forget):
        cmd.add_argument("--data-dir", default="data/recall", help="单个用户的专用记忆目录")
        if cmd is not observe:
            cmd.set_defaults(func=_inspect)
