"""Past intentions only matter again if something changed."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from dreamlayer.engine import FakeEngine

NOW = datetime(2026, 12, 12, 11, tzinfo=timezone(timedelta(hours=8)))
OLD = NOW - timedelta(days=103)
WISH = "我爸一直想回苏州看看"
BLOCK = "换车太折腾"
ORIGINAL = f"{WISH}，但他觉得{BLOCK}，算了。"
NEWS = "下周我要自己开车去苏州出差。"
ASK = "这次你自己开车，想问问爸爸要不要一起回苏州看看吗？"


def result(wish=None, blockers=None, close=None, opportunity=None):
    remember = [{"wish": wish, "blockers": blockers}] if wish else []
    return json.dumps(dict(remember=remember, close=close or [], opportunity=opportunity),
                      ensure_ascii=False)


def offer(mid, **kwargs):
    proposal = dict(id=mid, changes=[dict(blocker=BLOCK, evidence="自己开车去苏州")],
                    same_context=True, confirmed=True, timely=True, appropriate=True, question=ASK)
    return result(opportunity={**proposal, **kwargs})


def recall(path, answer, text=NEWS, eid="news", at=NOW, **kwargs):
    from dreamlayer.recall import Event, Recall
    return Recall(path, FakeEngine(answer)).observe(
        Event(eid, at, text), now=kwargs.pop("now", at), **kwargs)


@pytest.fixture
def memory(tmp_path):
    from dreamlayer.recall import Recall
    engine = FakeEngine(result(WISH, [BLOCK]))
    decision = recall(tmp_path, result(WISH, [BLOCK]), ORIGINAL, "old", OLD)
    assert decision["status"] == "silent"
    return Recall(tmp_path, engine).memories()[0]["id"]


def test_demo_replays_real_policy_and_silence_without_credentials(tmp_path, capsys, monkeypatch):
    from dreamlayer.__main__ import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DREAM_LLM_API_KEY", raising=False)
    try:
        code = main(["demo"])
    except SystemExit as exc:
        code = exc.code
    assert code == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["status"] for r in rows] == ["ask", "silent", "silent"]
    assert not list(tmp_path.iterdir())


def test_resurfacing_103_days_later_with_original_evidence(tmp_path, memory):
    from dreamlayer.recall import Event, Recall
    engine = FakeEngine(offer(memory))
    found = Recall(tmp_path, engine).observe(Event("n", NOW, NEWS), now=NOW, mode="suggest")
    assert found["status"] == "ask"
    assert found["question"] == ASK
    assert found["wish"] == WISH and found["changes"][0]["blocker"] == BLOCK
    assert found["changes"][0]["evidence"] in NEWS
    prompt = engine.calls[0]["prompt"]
    assert WISH in prompt and BLOCK in prompt and NEWS in prompt
    assert "自己开车" not in prompt.split(NEWS)[0]  # no baked-in demo answer
    assert recall(tmp_path, offer(memory), eid="again", at=NOW + timedelta(days=4),
                  mode="suggest")["status"] == "silent"


def test_shadow_persists_explanation_but_does_not_spend_live_budget(tmp_path, memory):
    from dreamlayer.recall import Recall
    decision = recall(tmp_path, offer(memory))
    assert decision["status"] == "shadow"
    store = Recall(tmp_path, FakeEngine())
    assert store.recent()[0]["question"] == ASK
    assert recall(tmp_path, offer(memory), eid="new", mode="suggest")["status"] == "ask"


@pytest.mark.parametrize("change", [
    {"id": "invented"}, {"changes": []},
    {"changes": [dict(blocker=BLOCK, evidence="订到直达票")]},
    {"changes": [dict(blocker="太贵", evidence="自己开车")]},
    {"confirmed": "true"}, {"appropriate": False}, {"timely": False},
    {"same_context": False}, {"question": "我已经联系了他。"},
])
def test_uncertain_or_ungrounded_evidence_cannot_trigger(tmp_path, memory, change):
    decision = recall(tmp_path, offer(memory, **change), mode="suggest")
    assert decision["status"] == "silent" and "question" not in decision


def test_multi_blocker_requires_all_of_them(tmp_path):
    from dreamlayer.recall import Recall
    recall(tmp_path, result(WISH, [BLOCK, "请不了假"]), ORIGINAL+"我也请不了假。", "old", OLD)
    mid = Recall(tmp_path, FakeEngine()).memories()[0]["id"]
    assert recall(tmp_path, offer(mid))["status"] == "silent"


@pytest.mark.parametrize("reason", ["cancelled", "done", "stop", "changed"])
def test_later_owner_decision_wins_and_stays_closed(tmp_path, memory, reason):
    from dreamlayer.recall import Recall
    past = "我爸说不想回苏州了"
    conflict = json.loads(offer(memory))
    conflict["close"] = [dict(id=memory, quote=past, reason=reason)]
    assert recall(tmp_path, json.dumps(conflict), past+"。"+NEWS, "update",
                  NOW - timedelta(days=5))["status"] == "silent"
    assert not Recall(tmp_path, FakeEngine()).memories()
    assert recall(tmp_path, offer(memory))["status"] == "silent"


def test_history_can_never_suggest_or_consume_live_budget(tmp_path, memory):
    assert recall(tmp_path, offer(memory), mode="history")["status"] == "silent"
    assert recall(tmp_path, offer(memory), eid="later", mode="suggest")["status"] == "ask"


def test_silent_at_night_or_on_old_news(tmp_path, memory):
    assert recall(tmp_path, offer(memory), now=NOW.replace(hour=23))["reason"] == "quiet_hours"
    assert recall(tmp_path, offer(memory), eid="stale", now=NOW+timedelta(days=3))["reason"] == "stale"


def test_duplicate_event_never_resubmits_and_bad_result_is_retryable(tmp_path, memory):
    from dreamlayer.recall import Event, Recall
    engine = FakeEngine(["{not JSON}", offer(memory)])
    store = Recall(tmp_path, engine)
    event = Event("event", NOW, NEWS)
    assert store.observe(event, now=NOW)["reason"] == "invalid_analysis"
    assert store.observe(event, now=NOW)["status"] == "shadow"
    assert store.observe(event, now=NOW)["reason"] == "duplicate"
    assert len(engine.calls) == 2


def test_forget_removes_saved_content_and_feedback(tmp_path, memory):
    from dreamlayer.recall import Recall
    recall(tmp_path, offer(memory))
    store = Recall(tmp_path, FakeEngine())
    assert store.forget(memory)
    assert not store.memories()
    assert not any(ASK in str(row) for row in store.recent())
    assert recall(tmp_path, offer(memory), eid="later")["status"] == "silent"


def test_recent_activity_limits_questions_across_different_wishes(tmp_path, memory):
    from dreamlayer.recall import Recall
    wish = "我想去苏州博物馆"
    recall(tmp_path, result(wish, [BLOCK]), wish+"，但是"+BLOCK, "second", OLD+timedelta(days=1))
    second = Recall(tmp_path, FakeEngine()).memories()[0]["id"]
    assert recall(tmp_path, offer(memory), mode="suggest")["status"] == "ask"
    assert recall(tmp_path, offer(second), eid="next", at=NOW+timedelta(hours=1),
                  mode="suggest")["reason"] == "cooldown"


def test_only_owner_can_write_no_history_egress_when_owner_disabled(tmp_path, memory):
    from dreamlayer.recall import Recall, Event
    engine = FakeEngine(result(WISH, [BLOCK]))
    store = Recall(tmp_path, engine, disabled={"user"})
    assert store.observe(Event("mail", NOW, NEWS, "mail"), now=NOW)["reason"] == "disabled"
    assert not engine.calls
    store = Recall(tmp_path, engine)
    assert store.observe(Event("meeting", NOW, ORIGINAL, "calendar"), now=NOW)["status"] == "silent"
    assert len(store.memories()) == 1
    assert store.observe(Event("bot", NOW, NEWS, "assistant"), now=NOW)["reason"] == "unsupported"
    assert len(engine.calls) == 1


def test_no_fabricated_wishes_or_credentials(tmp_path):
    from dreamlayer.recall import Recall, Event
    engine = FakeEngine(result(WISH, [BLOCK]))
    store = Recall(tmp_path, engine)
    assert store.observe(Event("hallucination", NOW, "今天挺好"), now=NOW)["reason"] == "invalid_analysis"
    secret = "sk-" + "abcdef" * 6
    store.observe(Event("secret", NOW, secret), now=NOW)
    assert secret not in str(engine.calls)
    assert store.memories() == []


def test_retrieval_finds_old_place_beyond_latest_window():
    from dreamlayer.recall_policy import shortlist
    memories = [dict(id=str(i), wish="a new laptop", blockers=["price"]) for i in range(30)]
    memories.append(dict(id="trip", wish=WISH, blockers=[BLOCK]))
    assert list(shortlist(memories, NEWS))[0] == "trip"
    assert len(shortlist(memories, NEWS)) == 16


def test_matching_only_the_city_is_not_new_evidence(tmp_path, memory):
    match = offer(memory, changes=[dict(blocker=BLOCK, evidence="苏州")])
    row = recall(tmp_path, match, "我在看苏州的照片。", mode="suggest")
    assert row["reason"] == "unverified_change"


def test_old_obstacle_repeated_does_not_clear_it(tmp_path, memory):
    match = offer(memory, changes=[dict(blocker=BLOCK, evidence="换车")])
    row = recall(tmp_path, match, "我还是讨厌换车。", mode="suggest")
    assert row["reason"] == "unverified_change"


def test_no_backfill_resurrection_after_owner_withdrawal(tmp_path, memory):
    from dreamlayer.recall import Recall
    quote = "不要再提醒我"
    close = result(close=[dict(id=memory, quote=quote, reason="stop")])
    assert recall(tmp_path, close, quote, "stop")["reason"] == "closed"
    assert recall(tmp_path, result(WISH, [BLOCK]), ORIGINAL, "different-copy",
                  OLD, mode="history")["status"] == "silent"
    assert Recall(tmp_path).memories() == []


def test_two_updates_while_model_is_running_do_not_double_offer(tmp_path, memory):
    from dreamlayer.recall import Event, Recall

    def second_call(_prompt):
        assert recall(tmp_path, offer(memory), eid="second", mode="suggest")["status"] == "ask"
        return offer(memory)

    store = Recall(tmp_path, FakeEngine([second_call]))
    row = store.observe(Event("first", NOW, NEWS), now=NOW, mode="suggest")
    assert row["status"] == "silent"
    assert [r["status"] for r in store.recent()].count("ask") == 1


def test_wish_repeated_with_extra_obstacle_requires_new_condition(tmp_path, memory):
    from dreamlayer.recall import Recall
    constraints = [BLOCK, "请不了假"]
    recall(tmp_path, result(WISH, constraints), ORIGINAL+"还请不了假。", "added", OLD+timedelta(days=3))
    assert Recall(tmp_path).memories()[0]["blockers"] == constraints
    assert recall(tmp_path, offer(memory), mode="suggest")["status"] == "silent"


def test_disallowed_source_and_private_paths(tmp_path, monkeypatch):
    from dreamlayer.recall import Recall, Event
    from dreamlayer.privacy import CloudPathError
    monkeypatch.chdir(tmp_path)
    engine = FakeEngine(result())
    with pytest.raises(CloudPathError):
        Recall("OneDrive/files", engine).observe(Event("x", NOW, NEWS), now=NOW)
    assert not engine.calls


def test_real_model_failure_does_not_log_private_text(tmp_path, memory, caplog):
    from dreamlayer.recall import Recall, Event

    def fail(prompt):
        raise RuntimeError(prompt)

    store = Recall(tmp_path, FakeEngine([fail]))
    assert store.observe(Event("t", NOW, NEWS), now=NOW)["reason"] == "model_error"
    assert NEWS not in caplog.text and WISH not in caplog.text


def test_memory_text_can_be_forgotten_even_after_recent_log_rolls(tmp_path, memory):
    from dreamlayer.recall import Recall
    recall(tmp_path, offer(memory), mode="suggest")
    for index in range(12):
        recall(tmp_path, result(), "今天挺好", str(index), at=NOW + timedelta(hours=index+1))
    store = Recall(tmp_path)
    assert store.memories(include_offered=True)[0]["id"] == memory
    assert store.forget(memory)
    assert not store.memories(include_offered=True)
