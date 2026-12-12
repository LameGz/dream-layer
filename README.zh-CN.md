# ![Dream Layer](docs/assets/suzhou.jpg)

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="#离线演示">演示</a> · <a href="#接入-hermes">Hermes</a> · <a href="#其他个人助手">JSONL</a>
</p>

**Dream Layer 帮 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 想起那些曾经想做、现在终于有条件做的事。**

八月底，你随口提起，爸爸想再去一趟苏州，可坐火车要换乘好几次，太折腾。你没设提醒，毕竟那时还不知道哪天能去。

103 天后，你说下周要开车去苏州出差。Hermes 想起了那次聊天。

> 上次你说爸爸嫌换车折腾。这回你开车去，要不要问问他想不想一起？

这次值得问，因为**爸爸不用换车了**。读到苏州游记并没有解决这个难题。如果爸爸已经不想去了，就算车上有空位，也不用再问。

## 离线演示

[下载源码](https://github.com/LameGz/dream-layer/archive/refs/heads/main.zip)并解压，或克隆仓库。进入项目根目录，在 Python 3.11 或更新版本的虚拟环境中运行。

```sh
python -m pip install -e .
python -m dreamlayer demo
```

![自驾免去换车，输出 ask。只读到苏州游记，或爸爸已决定不去，都输出 silent。](docs/assets/decisions.zh-CN.svg)

演示会打印三行 JSON。第一行 `ask` 给出问题、原来的顾虑和新证据，后两行 `silent` 说明为什么保持安静。演示使用固定的模型回答和临时数据库，安装依赖后无需联网、密钥或私人聊天记录。

## 接入 Hermes

先选一个只供自己使用的会话入口。**默认的 `shadow` 模式只记录判断，仍会调用 Hermes 配置的模型。** 如果用云模型，本轮消息和候选记忆摘录会发送给服务商，可能产生费用。

1. 在仓库根目录运行 `hermes plugins validate ./dreamlayer`。把整个 `dreamlayer/` 文件夹复制到当前 Hermes 资料目录的 `plugins/` 下，确认文件位于 `plugins/dreamlayer/plugin.yaml`。
2. 将以下设置合并到该资料的 `config.yaml`，保留其他插件的配置，重启 Hermes。

```yaml
plugins:
  enabled: [dreamlayer]
  entries:
    dreamlayer:
      settings:
        surface: cli
        mode: shadow
```

3. 在命令行聊几次，运行 `hermes dreamlayer recent` 查看最近十次判断。想让 Hermes 在当前回复中择机提问时，把 `mode` 改为 `suggest`。设为 `"off"` 可暂停处理。

插件默认从新对话开始。也可以选择 `desktop`、`tui` 或绑定本人私聊。未指定入口时，插件跳过对话。详见[安装、私聊绑定与历史导入](docs/hermes.zh-CN.md)。

<details>
<summary><b>带入旧对话，查看或删除记忆</b></summary>

先运行 `hermes dreamlayer history --limit 20`。预览只显示符合条件的消息数量，不调用模型。加 `--apply` 后，插件才会按时间顺序把选中的本人消息交给模型。导入期间不会提问。

```sh
hermes dreamlayer history --limit 20 --apply
hermes dreamlayer memories
hermes dreamlayer recent
hermes dreamlayer forget MEMORY_ID
```

将 `MEMORY_ID` 替换为 `memories` 输出的 `id`。私聊管理命令还要加 `--chat-id 私聊ID`。

记忆按资料和会话入口隔离，存放在 `plugin-data/dreamlayer/` 下的未加密 SQLite 数据库中，没有自动过期机制。删除会清除这条愿望和关联提问的文本，保留去重标识。Hermes 历史和模型服务商的记录需分别管理。

</details>

## 什么时候值得开口

- **当初为什么搁置？** 只有用户本人的话可以建立或关闭愿望。插件从原话中摘出愿望和具体顾虑，用户说已经完成、放弃或不想再提时，模型可以据此关闭记录。
- **今天改变了什么？** 插件根据英文单词和相邻汉字的重合度，选出最多 16 条旧记录。模型判断前后是否是同一件事，程序逐条核对每个顾虑对应的新证据。比如院子里办电影夜还缺投影仪和电源，只借到投影仪就先不问。
- **现在合适吗？** 本机时间 23:00 至次日 08:00、事件已超过 24 小时或处于 24 小时冷却期时，不提问也不排队补发。同一愿望只交给宿主一次，即使 Hermes 最后没有问出口。

程序能检查引文是否存在，因果关系仍靠模型理解。换一种说法，检索就可能漏掉早先的愿望或后来的撤回。[判断规则](dreamlayer/recall_policy.py)和[记忆存储](dreamlayer/recall.py)都可以直接查看。

## 其他个人助手

已有日历或邮件连接器时，可在收到新事件后调用 `hermes dreamlayer events --input events.jsonl`。在 `suggest` 模式下，标准输出只有通过筛选的问题，方便宿主在用户没有发消息时使用。插件本身不轮询邮箱、不发送通知，也不代替用户做决定。

<details>
<summary><b>用 JSONL 接入自己的 Agent</b></summary>

每行一个 UTF-8 JSON 对象，按时间从早到晚排列。`at` 是获知新事实的时间，必须带时区。实时试用时换成当前时间。每个来源内的 `id` 只处理一次，切换模式后也不会重放。

```json
{"id":"trip-83","source":"calendar","at":"2026-12-12T11:00:00+08:00","text":"日历已确认，下周我自驾去苏州，车上有空位。"}
```

Hermes 的 `events` 只接收 `calendar` 和 `mail`。独立 CLI 还接受 `user`，只用于本人原话。每人使用独立的 `--data-dir`，默认目录为 `data/recall/`。

独立 CLI 读取 [engine.yaml](config/engine.yaml) 和 [privacy.yaml](config/privacy.yaml)，与 Hermes 模型配置分开。示例指向云端，运行前先确认端点并设置 `DREAM_LLM_API_KEY`。若只允许本机推理，使用回环地址并设置 `mode: local_only`。`origin_switches` 可关闭指定来源，关闭 `user` 也会暂停使用旧愿望。

```sh
python -m dreamlayer observe --mode history --input history.jsonl
python -m dreamlayer observe --input events.jsonl
python -m dreamlayer recent
python -m dreamlayer observe --mode suggest --questions-only --input new-events.jsonl
```

</details>

## 验证与兼容

用 `python -m pip install -e ".[dev]"` 安装测试依赖，再运行 `python -m pytest tests -q`。自动化测试可以离线运行。

[16 组对照案例](evals/personal.jsonl)包含换人、否定、撤回和只解决部分顾虑等情形。[回放指南](evals/README.md)介绍如何用自己的模型分别统计误报和漏报。案例标签是设计预期，真实效果要靠实际使用验证。

旧版的随机配对、晨报和回流命令保留在[夜间实验](docs/nightly.zh-CN.md)中。主动记忆独立运行，不读取旧素材池，也不会触发晨报推送。

[MIT 许可](LICENSE) · [测试工作流](https://github.com/LameGz/dream-layer/actions/workflows/test.yml)
