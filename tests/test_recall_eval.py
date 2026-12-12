import json
from pathlib import Path

import pytest

from dreamlayer.engine import FakeEngine

CASES = Path(__file__).resolve().parents[1] / "evals" / "personal.jsonl"


def test_replay_set_covers_opportunities_and_hard_negatives():
    assert CASES.is_file()
    items = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]
    assert len({i["id"] for i in items}) == len(items)
    assert {True, False} == {i["ask"] for i in items}
    assert {i["source"] for i in items} == {"mail", "calendar", "user"}
    assert all(i["history"] and i["event"] for i in items)


def test_comparison_rejects_missing_or_duplicate_results():
    from evals.replay import score
    cases = [{"id": "a", "ask": True}, {"id": "b", "ask": False}]
    wrong = [dict(id="b", ask=True), dict(id="a", ask=False)]
    assert score(cases, wrong) == {"hits": 0, "false_alarms": ["b"], "missed": ["a"], "quiet": 0}
    for invalid in [wrong[:1], wrong + [wrong[0]], [wrong[0], dict(id="a", ask="yes")]]:
        with pytest.raises(ValueError):
            score(cases, invalid)


def test_replay_does_not_leak_labels_or_reuse_previous_store():
    from evals.replay import replay
    engine = FakeEngine(json.dumps(dict(remember=[], close=[], opportunity=None)))
    case = dict(id="label-sentinel", ask=True, history=["想去听现场，但路太远。"],
                event="周五去出差", source="user")
    assert replay(case, engine)["ask"] is False
    assert len(engine.calls) == 2 and "label-sentinel" not in str(engine.calls)
    with pytest.raises(RuntimeError):
        replay(case, FakeEngine("bad"))
