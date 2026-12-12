# ![Dream Layer](docs/assets/suzhou.jpg)

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="#try-the-demo">Demo</a> · <a href="#connect-hermes">Hermes</a> · <a href="#other-personal-agents">JSONL</a>
</p>

**Dream Layer helps [Hermes Agent](https://github.com/NousResearch/hermes-agent) notice when a plan you put aside becomes possible again.**

In August, you mention that Dad would love to visit Suzhou again, but changing trains is too hard on him. You don't set a reminder. What date would you pick?

103 days later, you tell Hermes you're driving to Suzhou next week for work. Now there's a question worth asking.

> You mentioned the train changes were hard on Dad. Since you're driving this time, would you like to ask him along?

The useful detail is that **Dad can skip the transfers**. A travel story about Suzhou doesn't make the journey any easier. And if Dad has since decided against the trip, even a free seat in the car is no reason to ask.

## Try the demo

[Download and unzip the source](https://github.com/LameGz/dream-layer/archive/refs/heads/main.zip) or clone this repository. From the project root, run these commands in a Python 3.11+ virtual environment.

```sh
python -m pip install -e .
python -m dreamlayer demo
```

![Three possible outcomes. Driving removes the need to change trains, so the result is ask. Reading about Suzhou or learning Dad has changed his mind both lead to silent.](docs/assets/decisions.svg)

The demo prints three JSON lines. The first (`ask`) includes the question, the original obstacle and the new evidence. The next two (`silent`) explain why Dream Layer stays quiet. It replays fixed model responses in temporary databases. Once installed, it runs offline without credentials or personal chat history.

## Connect Hermes

Start with one private chat. **The default `shadow` mode records decisions without suggesting questions. It still calls the Hermes model.** A cloud provider sees the current message and selected memory excerpts, and normal inference costs apply.

1. Run `hermes plugins validate ./dreamlayer` from the repository root. Copy the `dreamlayer/` folder into the active Hermes profile's `plugins/` directory. Check that `plugins/dreamlayer/plugin.yaml` exists.
2. Merge the following settings into that profile's `config.yaml`, keeping your other plugins enabled. Restart Hermes.

```yaml
plugins:
  enabled: [dreamlayer]
  entries:
    dreamlayer:
      settings:
        surface: cli
        mode: shadow
```

3. After a few conversations, run `hermes dreamlayer recent` to inspect the last ten decisions. Switch to `mode: suggest` when you want Hermes to consider asking a question in its current reply. Set `mode: "off"` to pause processing.

New conversations are enough to get started. You can also bind `desktop`, `tui` or a private messaging account. Without a configured surface, the hook skips incoming messages. The plugin was tested with Hermes 0.21.6 on Windows in the default in-process runtime.

<details>
<summary><b>Bind a private chat, import history or forget a memory</b></summary>

For a DM, set `surface` to the messaging platform, such as `telegram`, and add `owner_id: "123456"` alongside it, using your own account ID. Append `--chat-id CHAT_ID` to each management subcommand. The hook skips groups, threads and DMs from other accounts.

Run `hermes dreamlayer history --limit 20` to count eligible messages without a model call. Adding `--apply` sends the selected user messages to the configured model in chronological order. History import never suggests a question.

```sh
hermes dreamlayer history --limit 20 --apply
hermes dreamlayer memories
hermes dreamlayer recent
hermes dreamlayer forget MEMORY_ID
```

Replace `MEMORY_ID` with an `id` from `memories`. Each profile and surface or private chat has a separate unencrypted SQLite store under `plugin-data/dreamlayer/`. Records have no automatic expiry. Forgetting removes the stored wish and related question text, retaining identifiers to prevent replay. Hermes history and provider records are separate.

</details>

## When is it worth asking?

- **What got in the way?** The model extracts a wish and its obstacles from the user's own words. Only the user can establish or close a wish. A cancellation, a completed plan or a request to drop the subject can close it.
- **What changed?** Dream Layer shortlists up to 16 open memories by English word and Chinese bigram overlap. The model checks that the situation matches. The code requires a quote from the new event for every obstacle. If movie night needs a projector and power in the garden, borrowing the projector alone won't do.
- **Is this a good time?** Quiet hours run from 23:00 to 08:00 local time. Events older than 24 hours and questions within a rolling 24-hour cooldown stay silent. Nothing queues up for morning. A wish gets one handoff, even if Hermes chooses to skip the question.

The code checks whether a quote exists. The model judges what it means. A paraphrase can hide either the original wish or a later withdrawal. See the [decision rules](dreamlayer/recall_policy.py) and [memory store](dreamlayer/recall.py).

## Other personal agents

An existing calendar or mail connector can run `hermes dreamlayer events --input events.jsonl` when a new fact arrives. In `suggest` mode, only qualifying questions go to standard output. This works between conversations. The host supplies events and handles delivery. Dream Layer has no inbox polling, notification service or action tools.

<details>
<summary><b>Connect a custom agent with JSONL</b></summary>

Send one UTF-8 JSON object per line in chronological order. Use a timezone-aware `at` for when you learned the fact. Substitute the current time for live trials. Each source ID is processed once, even across mode changes.

```json
{"id":"trip-83","source":"calendar","at":"2026-12-12T11:00:00+08:00","text":"Confirmed. I'm driving to Suzhou next week and have a spare seat."}
```

Hermes `events` accepts `calendar` and `mail`. The standalone CLI also accepts `user` for the owner's own words. Use a separate `--data-dir` per person. The default is `data/recall/`.

The standalone CLI reads [engine.yaml](config/engine.yaml) and [privacy.yaml](config/privacy.yaml) independently of Hermes. The sample endpoint is remote. Review it before setting `DREAM_LLM_API_KEY`. For local inference, use a loopback endpoint and `mode: local_only`. The `origin_switches` mapping can disable individual sources. Disabling `user` also stops recall of existing wishes.

```sh
python -m dreamlayer observe --mode history --input history.jsonl
python -m dreamlayer observe --input events.jsonl
python -m dreamlayer recent
python -m dreamlayer observe --mode suggest --questions-only --input new-events.jsonl
```

</details>

## Test the decisions

Install test dependencies with `python -m pip install -e ".[dev]"`, then run `python -m pytest tests -q`. The test suite runs offline.

The [16 synthetic cases](evals/personal.jsonl) cover changed plans, other people's trips, negation and partially resolved obstacles. Run `python -m evals.replay --run > predictions.jsonl` to test your configured model at normal inference cost. Score the results offline with `python -m evals.replay --predictions predictions.jsonl`. Inspect false alarms and missed opportunities separately. The labels describe intended behavior. Real-world usefulness needs separate testing.

The [original nightly experiment](docs/nightly.md) still supports random pairing, morning reports and manual review. Personal recall never reads its material pool or triggers its webhooks.

[MIT License](LICENSE) · [Test workflow](https://github.com/LameGz/dream-layer/actions/workflows/test.yml)
