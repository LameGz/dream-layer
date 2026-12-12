"""Hermes hook boundary, with the host LLM replaced by deterministic extractions."""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import yaml

import dreamlayer

BLOCKED = "我们想在院子放映电影，可是没有投影仪。"
UNBLOCKED = "刚借到了投影仪，周末可以用。"
QUESTION = "要试试上次想办的院子电影夜吗？"


def test_hermes_plugin_entrypoint():
    from pathlib import Path
    assert callable(getattr(dreamlayer, "register", None))
    path = Path(dreamlayer.__file__).with_name("plugin.yaml")
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert manifest["name"] == "dreamlayer"
    assert manifest["version"] == dreamlayer.__version__
    assert manifest["provides_hooks"] == ["pre_llm_call"]


@pytest.fixture
def host(tmp_path, monkeypatch):
    from dreamlayer import hermes
    settings = {"surface": "cli"}
    hooks, calls, meta = {}, [], {}
    monkeypatch.setitem(sys.modules, "plugins.plugin_storage", SimpleNamespace(
        plugin_data_dir=lambda name: tmp_path / name))
    monkeypatch.setitem(sys.modules, "gateway.session_context", SimpleNamespace(
        get_session_env=lambda name: meta.get(name, "")))
    monkeypatch.setattr(hermes, "_now", lambda: datetime(2026, 12, 12, 11, len(calls), tzinfo=timezone.utc))

    def complete(**kwargs):
        calls.append(kwargs)
        payload = json.loads(kwargs["messages"][-1]["content"])
        answer = dict(remember=[], close=[], opportunity=None)
        if payload["text"] == BLOCKED:
            answer["remember"] = [dict(wish="想在院子放映电影", blockers=["没有投影仪"])]
        if payload["text"] == UNBLOCKED and payload["memories"]:
            answer["opportunity"] = dict(
                changes=[dict(blocker="没有投影仪", evidence="借到了投影仪")],
                id=payload["memories"][0]["id"], same_context=True, confirmed=True,
                timely=True, appropriate=True, question=QUESTION)
        return SimpleNamespace(text=json.dumps(answer))

    ctx = SimpleNamespace(register_hook=hooks.__setitem__, get_config=settings.get,
                          register_cli_command=lambda **kw: hooks.update(cli=kw),
                          llm=SimpleNamespace(complete=complete))
    dreamlayer.register(ctx)
    return hooks["pre_llm_call"], settings, calls, meta, hooks.get("cli")


def test_owner_across_sessions_no_echo_or_auto_send(host):
    hook, settings, calls, *_ = host
    settings["mode"] = "suggest"
    assert not hook(platform="cli", user_message=BLOCKED, session_id="old", turn_id="one",
                    conversation_history=[{"role": "assistant", "content": "private unrelated content"}])
    assert "private unrelated content" not in str(calls)
    assert len(calls) == 1
    response = hook(platform="cli", user_message=UNBLOCKED, session_id="new", turn_id="two")
    assert set(response) == {"context"}
    assert QUESTION in response["context"]
    assert not hook(platform="cli", user_message=UNBLOCKED, session_id="new", turn_id="two")
    assert len(calls) == 2


def test_shadow_default_and_explicit_off(host):
    hook, settings, calls, *_ = host
    for i, text in enumerate((BLOCKED, UNBLOCKED)):
        assert not hook(platform="cli", user_message=text, session_id="x", turn_id=str(i))
    assert len(calls) == 2
    settings["mode"] = "off"
    assert not hook(platform="cli", user_message="private", session_id="x", turn_id="3")
    assert len(calls) == 2


def test_only_explicitly_bound_owner_dm_can_reach_model(host):
    hook, settings, calls, meta, _ = host
    settings.clear()
    assert not hook(platform="cli", session_id="x", user_message=BLOCKED, turn_id="t")
    settings.update(surface="telegram", owner_id="42", mode="suggest")
    meta.update(HERMES_SESSION_PLATFORM="telegram", HERMES_SESSION_CHAT_TYPE="group",
                HERMES_SESSION_USER_ID="42", HERMES_SESSION_CHAT_ID="42")
    kwargs = dict(platform="telegram", session_id="s", user_message=BLOCKED, turn_id="t")
    assert not hook(**kwargs)
    meta["HERMES_SESSION_CHAT_TYPE"] = "dm"
    assert not hook(**kwargs, sender_id="other")
    assert not hook(**kwargs, parent_session_id="p")
    meta["HERMES_SESSION_USER_ID"] = "other"
    assert not hook(**kwargs)
    meta["HERMES_SESSION_USER_ID"] = "42"
    meta["HERMES_SESSION_THREAD_ID"] = "thread"
    assert not hook(**kwargs)
    meta["HERMES_SESSION_THREAD_ID"] = ""
    assert not calls
    assert not hook(**kwargs, sender_id="42")
    assert len(calls) == 1
    settings["owner_id"] = "10"
    meta.update(HERMES_SESSION_USER_ID="10", HERMES_SESSION_CHAT_ID="10")
    assert not hook(platform="telegram", session_id="s", user_message=UNBLOCKED, turn_id="two")
    assert len(calls) == 2
    assert "院子" not in str(calls[-1])


def test_hook_fails_quietly_for_provider_errors(host, caplog):
    hook, settings, calls, *_ = host
    settings["mode"] = "suggest"
    assert not hook(platform="cli", user_message=BLOCKED, session_id="x", turn_id="1")
    # A missing runtime host must not leak a private event or interrupt the primary turn.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, "plugins.plugin_storage", None)
        assert not hook(platform="cli", user_message=UNBLOCKED, session_id="x", turn_id="2")
    assert len(calls) == 1 and UNBLOCKED not in caplog.text


def _history(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "hermes_constants",
                        SimpleNamespace(get_hermes_home=lambda: tmp_path))
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.executescript("""
        CREATE TABLE sessions (id, source, created_source, chat_type, user_id, chat_id,
                               thread_id, hidden, archived, parent_session_id);
        CREATE TABLE messages (id, session_id, role, content, timestamp, active,
                               _compressed_summary, platform_message_id);
        INSERT INTO sessions VALUES
          ('1','telegram','telegram','dm','42','42',NULL,0,0,NULL),
          ('2','telegram','telegram','group','42','42',NULL,0,0,NULL),
          ('3','telegram','telegram','dm','70','42',NULL,0,0,NULL),
          ('4','telegram','telegram','dm','42','42',NULL,0,0,'1'),
          ('5','cli','cli',NULL,NULL,NULL,NULL,0,0,NULL),
          ('6','telegram','telegram','dm','42','42','thread',0,0,NULL);
        INSERT INTO messages SELECT id,id,'user','unrelated',1000,1,0,NULL FROM sessions;
        INSERT INTO messages VALUES
          (11,'1','assistant','private',1002,1,0,NULL),
          (12,'1','user','private',1003,0,0,NULL),
          (13,'1','user','private',1004,1,1,NULL);
        """)
        db.execute("UPDATE messages SET content=? WHERE id='1'", (BLOCKED,))
    db.close()


def _run(cli, *args):
    assert cli and cli["name"] == "dreamlayer"
    parser = argparse.ArgumentParser()
    cli["setup_fn"](parser)
    return cli["handler_fn"](parser.parse_args(args))


def test_hermes_history_is_opt_in_owner_scoped_chronological_and_readonly(
        host, tmp_path, monkeypatch, capsys):
    hook, settings, calls, meta, cli = host
    settings.update(surface="telegram", owner_id="42", mode="suggest")
    _history(tmp_path, monkeypatch)
    content = (tmp_path / "state.db").read_bytes()
    assert _run(cli, "history") == 1
    assert _run(cli, "history", "--chat-id", "42") == 0
    assert not calls and BLOCKED not in capsys.readouterr().out
    assert _run(cli, "history", "--chat-id", "42", "--apply") == 0
    assert _run(cli, "history", "--chat-id", "42", "--apply") == 0
    assert len(calls) == 1 and BLOCKED in str(calls)
    assert (tmp_path / "state.db").read_bytes() == content
    assert "unrelated" not in str(calls) and "private" not in calls[0]["messages"][-1]["content"]
    meta.update(HERMES_SESSION_PLATFORM="telegram", HERMES_SESSION_CHAT_TYPE="dm",
                HERMES_SESSION_USER_ID="42", HERMES_SESSION_CHAT_ID="42")
    hint = hook(platform="telegram", session_id="future", user_message=UNBLOCKED, turn_id="2")
    assert QUESTION in hint["context"]
    capsys.readouterr()
    assert _run(cli, "recent", "--chat-id", "42") == 0
    row = json.loads(capsys.readouterr().out.splitlines()[0])
    assert row["question"] == QUESTION
    assert _run(cli, "forget", row["id"], "--chat-id", "42") == 0


def test_external_event_can_prompt_without_another_user_turn(host, tmp_path, capsys):
    hook, settings, calls, _, cli = host
    settings.update(mode="suggest")
    assert not hook(platform="cli", user_message=BLOCKED, session_id="x", turn_id="1")
    source = tmp_path / "events.jsonl"
    source.write_text(json.dumps(dict(id="pickup", source="calendar", text=UNBLOCKED,
                                      at="2026-12-12T11:01:00+00:00")), encoding="utf-8")
    assert _run(cli, "events", "--input", str(source)) == 0
    assert capsys.readouterr().out.strip() == QUESTION
    assert _run(cli, "events", "--input", str(source)) == 0
    assert not capsys.readouterr().out and len(calls) == 2
