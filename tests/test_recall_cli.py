import json
from datetime import datetime, timedelta

from dreamlayer.__main__ import main
from dreamlayer.engine import FakeEngine


def invoke(args):
    try:
        return main(args)
    except SystemExit as exc:
        return exc.code


def test_history_inspect_and_forget_offline(tmp_project, monkeypatch, capsys):
    from dreamlayer import scheduler
    project = tmp_project
    engine = FakeEngine(json.dumps({
        "remember": [{"wish": "想给爸爸拍照", "blockers": ["缺镜头"]}],
        "opportunity": None, "close": [],
    }))
    monkeypatch.setattr(scheduler, "build_engine", lambda cfg, fake: engine)
    path = project["root"] / "history.jsonl"
    at = datetime.now().astimezone() - timedelta(days=103)
    event = dict(id="1", source="user", at=at.isoformat(), text="想给爸爸拍照，可惜缺镜头")
    path.write_text(json.dumps(event)+"\n", encoding="utf-8")
    base = ["--data-dir", str(project["data"])]
    args = ["observe", "--mode", "history", "--input", str(path),
            "--config-dir", str(project["config"]), *base]
    assert invoke(args) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "history"
    assert invoke(args) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "duplicate"
    assert len(engine.calls) == 1
    assert main(["memories", *base]) == 0
    row = json.loads(capsys.readouterr().out)
    assert row["wish"] == "想给爸爸拍照"
    assert main(["forget", row["id"], *base]) == 0
    capsys.readouterr()
    assert main(["memories", *base]) == 0
    assert not capsys.readouterr().out
    assert not (project["data"] / "pool").exists()


def test_bad_row_does_not_echo_content_or_skip_a_possible_withdrawal(tmp_project, monkeypatch, capsys):
    from dreamlayer import scheduler
    engine = FakeEngine()
    monkeypatch.setattr(scheduler, "build_engine", lambda cfg, fake: engine)
    source = tmp_project["root"] / "input.jsonl"
    source.write_text('{"text":"do-not-echo"}\n{}\n', encoding="utf-8")
    assert invoke(["observe", "--input", str(source), "--data-dir", str(tmp_project["data"]),
                   "--config-dir", str(tmp_project["config"])]) == 1
    log = capsys.readouterr()
    assert not log.out and "do-not-echo" not in log.err and "1" in log.err
    assert not engine.calls
