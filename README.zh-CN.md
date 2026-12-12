# Dream Layer

[English](README.md) · [Hermes 接入指南](docs/hermes.zh-CN.md) · [对照样例](evals/personal.jsonl) · [旧版夜间实验](docs/nightly.zh-CN.md)

**当一件搁置很久的事又有了机会，个人助手应该什么时候提起它？**

三个月前你随口说过「我爸一直想回苏州看看，但换车太折腾了，先算了」。今天你告诉 Hermes「下周我要自己开车去苏州出差」。

> 你上次说爸爸嫌换车折腾，这次你开车去苏州，要问问他想不想一起吗？

用户无须设置提醒。只是读了一篇苏州游记、开车的是同事、爸爸已经不想去了，预期都该安静。Dream Layer 0.2 的主要入口是 Hermes 插件和事件流。

## 先看一次判断

从源码根目录运行，需要 Python 3.11+。

```sh
python -m pip install -e ".[dev]"
python -m dreamlayer demo
```

演示用固定的模型输出和临时数据库，按顺序产生 `ask`、`silent`、`silent`。它测试真实的记忆和筛选流程，不读取你的历史、不联网，也不代表模型的实际识别率。

## 用在个人助手里

[安装及绑定个人会话](docs/hermes.zh-CN.md) 后，可以先用 `shadow` 观察效果。这个模式仍会调用 Hermes 使用的模型，会产生正常费用。未绑定会话时插件不处理消息。

| 操作 | 命令 |
| --- | --- |
| 预览最近 50 条符合条件的历史消息数量 | `hermes dreamlayer history` |
| 交给模型提取历史愿望，期间不提问 | `hermes dreamlayer history --apply` |
| 看哪些愿望还在等，哪些已经提过 | `hermes dreamlayer memories` |
| 查看最近十次判断和依据 | `hermes dreamlayer recent` |
| 删除一条愿望及相关提问文本 | `hermes dreamlayer forget ID` |
| 从日历或邮件导出的新事件中发现机会 | `hermes dreamlayer events --input events.jsonl` |

改为 `suggest` 后，插件可在当前私聊回复前提供一个可选问题，由 Hermes 决定怎么回应。外部事件命令只把通过筛选的问题写到标准输出，便于宿主在用户未发言时处理。插件没有自带的邮箱授权、日历订阅、后台轮询或发送通道。

## 它怎么判断

1. **找出当初卡在哪里。** 模型从用户原话中摘录愿望和具体顾虑。日历和邮件只提供新证据，不能替你创建或取消愿望。
2. **用新事件检索旧记录。** 按中英文词语重合排序，同分时优先近期记录。每次最多交给模型 16 条未解决的候选。没有随机配对或固定回访日期。
3. **核对变化。** 模型判断是否同一件事、事实是否确定、现在是否适合提问。程序检查每个障碍是否都有来自新事件的原文，拒绝凭空引用和只重复旧词。明确撤回、完成或要求别再提时关闭记录。
4. **限制打扰。** 本机时间 23 时至次日 8 时、超过 24 小时的旧消息或最近 24 小时已经提过问题时保持安静。每个资料目录最多每天一次。同一愿望交给宿主一次后停止提问，即使宿主最终没展示它。静默时段的机会不会排队补发。

**局限**　代码可以核对引文，因果判断仍依赖模型。描述换了说法可能被当作两条愿望，检索漏掉旧记录也可能漏掉撤回。建议先检查 `recent`。本地 SQLite 保存摘录、判断和去重标识，未加密。模型会收到当前消息和候选摘录，使用云模型时这些内容将离开本机。详情见[数据范围与删除](docs/hermes.zh-CN.md#数据范围与删除)。

## 从其他 Agent 接入

每行一条 UTF-8 JSON，按时间从早到晚排列。只接受 `id`、`source`、`at`、`text` 四个字符串。时间必须带时区，ID 在同一来源中保持稳定。由调用方确认 `user` 是本人原话，不导入助手、工具或群聊输出。每人使用独立的 `--data-dir`。

```jsonl
{"id":"turn-41","source":"user","at":"2026-08-31T10:00:00+08:00","text":"我爸一直想回苏州看看，但是换车太折腾了。"}
{"id":"turn-83","source":"user","at":"2026-12-12T11:00:00+08:00","text":"下周我要自己开车去苏州出差。"}
```

先确认 `config/engine.yaml` 的端点和 `DREAM_LLM_API_KEY`。示例配置指向云端。使用本地模型时设置本机端点及 `config/privacy.yaml` 的 `mode: local_only`。独立 CLI 不使用 Hermes 账号，默认存放在 `data/recall/`。

```sh
python -m dreamlayer observe --input history.jsonl --mode history
python -m dreamlayer observe --input events.jsonl
python -m dreamlayer recent
python -m dreamlayer memories
python -m dreamlayer observe --mode suggest --questions-only --input new-events.jsonl
```

把历史行和新事件分别放入输入文件，实时测试时给新事件换上当前时间。文件路径为 `-` 时读取标准输入。同一来源同一 ID 只处理一次，切换模式后使用新事件。设置 `privacy.yaml` 中的 `origin_switches` 可关闭 `mail`、`calendar` 或 `user`。关闭 `user` 后也停止使用旧愿望。以上 YAML 仅控制独立 CLI。

## 验证

```sh
python -m pytest tests -q
python -m evals.replay --run > predictions.jsonl
python -m evals.replay --predictions predictions.jsonl
```

第一行运行离线回归。第二行把[16 组虚构案例](evals/personal.jsonl)分开回放，调用已配置的模型并产生费用。最后一行离线计分，列出误报和漏报的案例 ID。评估其他插件时，同样按案例独立运行，只把历史和新事件交给待测系统，按实际行为记录每行一个 `{"id":"ride","ask":true}`。样例标签是设计预期，不能证明任何插件胜出。

旧版 `run`、`drop`、`review`、`confirm`、`metrics` 与 `listen` 仍然可用，见[兼容指南](docs/nightly.zh-CN.md)。新流程不导入旧素材池，不读晨报，不触发原有 webhook。

[MIT License](LICENSE)
