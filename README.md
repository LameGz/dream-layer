# Dream Layer

[中文说明](README.zh-CN.md) · [Hermes setup in Chinese](docs/hermes.zh-CN.md) · [Evaluation cases](evals/personal.jsonl) · [Legacy nightly guide](docs/nightly.md)

**When a new fact removes an old obstacle, should a personal agent bring up the idea again?**

In August you tell Hermes that Dad wants to visit Suzhou, but changing trains is too hard on him. In December you mention that you're driving there next week. Dream Layer can offer Hermes one optional question.

> Last time, the train changes made the trip difficult for Dad. Since you're driving this time, would you like to ask him along?

Reading a story about Suzhou, hearing about a colleague's trip, or having already dropped the plan should all lead to silence. No reminder or due date is required.

## Try it offline

Run from this checkout with Python 3.11+.

```sh
python -m pip install -e ".[dev]"
python -m dreamlayer demo
```

The demo replays fixed model responses through the real store and decision policy in temporary directories. Expect one question and two silent decisions. It measures no model quality.

## Use with Hermes

Validate with `hermes plugins validate ./dreamlayer`. Copy the `dreamlayer/` package to the active profile's `plugins/dreamlayer/` directory. Check that `plugin.yaml` sits directly inside that folder. Merge these settings with the profile's existing `config.yaml`, then restart Hermes.

```yaml
plugins:
  enabled: [dreamlayer]
  entries:
    dreamlayer:
      settings:
        surface: cli
        mode: shadow
```

Choose a private local surface (`cli`, `tui` or `desktop`) or a messaging platform with a specific `owner_id`. For a DM, pass `--chat-id CHAT_ID` after each subcommand. Without an explicit surface the hook does nothing. Use the default in-process plugin runtime. Checked against Hermes 0.21.6 on Windows.

```sh
hermes dreamlayer history --limit 20
hermes dreamlayer history --limit 20 --apply
hermes dreamlayer memories
hermes dreamlayer recent
hermes dreamlayer forget MEMORY_ID
hermes dreamlayer events --input events.jsonl
```

History previews only count eligible messages. `--apply` reads selected user messages from the profile's `state.db` in chronological order and sends them to the configured Hermes model. It never asks questions during import. Import before enabling ongoing use where possible.

The `pre_llm_call` hook processes new user input. `shadow` records decisions locally. `suggest` may add one optional question to the current turn. `"off"` stops processing. The `events` command accepts calendar or mail JSONL and prints only approved questions in suggest mode. A host can run it on incoming events without waiting for a user turn. No inbox polling, scheduling, delivery or action tools are installed.

## How it decides

- Extract literal excerpts for a shelved wish and its blockers. Only user events can create or close wishes.
- Rank open memories by English word and Chinese bigram overlap, preferring recent ties. Send at most 16 to the model along with the current event.
- Require the model to identify the same situation, a confirmed and timely opportunity, and an appropriate question. Every obstacle needs a quote in the new event. Reject unknown IDs, incomplete evidence, repeated old phrases and ungrounded quotes. Explicit cancellations and completed plans close the memory.
- Stay silent from 23:00 until 08:00 local time, on events over 24 hours old, and during a rolling 24-hour cooldown. Each wish is offered at most once. Handoff consumes the opportunity even if the host never displays it. There is no delayed delivery queue.

One extra synchronous model call may occur per eligible input, including shadow mode. A cloud provider sees the event and candidate excerpts. Semantic interpretation can be wrong. Retrieval may miss a paraphrase or withdrawal. Inspect `recent` before switching to suggestions.

The unencrypted SQLite store under `plugin-data/dreamlayer/` keeps extracted excerpts, questions, decisions and deduplication keys per profile and surface or private chat. It has no automatic expiry. Forgetting removes the stored text associated with that wish and keeps a tombstone. Hermes chat history, backups and provider data are separate.

## Other personal agents

Use one private data directory per owner. Send chronological UTF-8 JSONL with exactly four string fields. Use an ID stable per source and a timezone-aware timestamp of when the fact became known. Sources are `user`, `calendar` and `mail`. Never label assistant or group content as the owner's words.

```jsonl
{"id":"n1","source":"user","at":"2026-08-31T10:00:00+08:00","text":"I want to paint outdoors but have no easel."}
{"id":"n2","source":"user","at":"2026-12-12T11:00:00+08:00","text":"I borrowed an easel for this weekend."}
```

Review `config/engine.yaml` and `DREAM_LLM_API_KEY` before processing personal data. The sample endpoint is remote. For local inference choose a loopback endpoint and `mode: local_only` in `config/privacy.yaml`. Source switches there can disable `user`, `calendar` or `mail`. Disabling user input blocks all recall. These files govern the standalone CLI only. Use separate files for history and fresh events, with current timestamps for live trials.

```sh
python -m dreamlayer observe --mode history --input history.jsonl
python -m dreamlayer observe --input events.jsonl
python -m dreamlayer recent
python -m dreamlayer observe --mode suggest --questions-only --input new-events.jsonl
```

The default directory is `data/recall/`. Same-source IDs are processed once, including across mode changes. Input defaults to stdin.

## Test and compare

```sh
python -m pytest tests -q
python -m evals.replay --run > predictions.jsonl
python -m evals.replay --predictions predictions.jsonl
```

The test suite is offline. Replay uses the configured model and incurs normal inference costs. The scorer accepts one `{"id":"ride","ask":true}` per case from any system. Reset state between cases and withhold labels. The 16 synthetic cases express design expectations. Real-world utility and comparisons with other plugins require separate measurements.

The original `run`, `drop`, `review`, `confirm`, `metrics` and `listen` commands remain available in the [nightly experiment](docs/nightly.md). The personal memory path never imports the nightly pool or calls its webhooks.

[MIT License](LICENSE)
