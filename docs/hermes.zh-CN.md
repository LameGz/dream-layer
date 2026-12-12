# 把 Dream Layer 接到 Hermes

已在 Windows 的 Hermes Agent 0.21.6 默认进程内模式验证插件注册、消息路由与历史预览。需要 `pre_llm_call`、`ctx.llm.complete` 和 `ctx.register_cli_command`。插件使用宿主模型，独立 CLI 的 `config/` 不会改变宿主设置。

## 安装

解压插件包，把内含的 `dreamlayer` 文件夹放到所用 Hermes 资料的 `plugins/` 下，确认路径为 `<资料目录>/plugins/dreamlayer/plugin.yaml`。也可以从源码仓库根目录执行下列命令。先将 HERMES_HOME 指向自己的资料目录，复制命令会拒绝覆盖同名文件夹。

```sh
hermes plugins validate ./dreamlayer
python -c "import os, pathlib, shutil; p=pathlib.Path(os.environ['HERMES_HOME']); assert p.is_dir(); shutil.copytree('dreamlayer', p/'plugins'/'dreamlayer', ignore=shutil.ignore_patterns('__pycache__'))"
```

把以下字段合并到同一资料的 `config.yaml`，保留已有的插件和设置。重启相应的客户端或网关。

```yaml
plugins:
  enabled: [dreamlayer]
  entries:
    dreamlayer:
      settings:
        surface: cli
        mode: shadow
```

- 本地界面可选 `cli`、`desktop` 或 `tui`，一次绑定一个。只在自己使用的独立资料里启用。
- 绑定私聊时将 `surface` 改为渠道名，例如 `telegram`，并在同一级增加 `owner_id: "123456"`。只接受这个账号的直接私聊，缺失身份、群聊、子线程、子 Agent 和定时会话会跳过。
- `shadow` 只记录判断。`suggest` 允许在当前回答中提出一个可选问题。`mode: "off"` 暂停处理。未配置 `surface` 时不处理消息。
- 网关私聊的管理命令要在子命令后加 `--chat-id 私聊ID`。账号 ID 和私聊 ID 在部分平台可能不同。

## 冷启动与核对

默认只处理启用后的新对话。可以先查看历史范围，确认要把这些内容交给宿主模型后再加 `--apply`。

```sh
hermes dreamlayer history --limit 20
hermes dreamlayer history --limit 20 --apply
hermes dreamlayer memories
hermes dreamlayer recent
```

导入以只读方式打开当前资料的 `state.db`，取最近 1 到 500 条符合条件的本人消息，按时间顺序处理。排除归档、隐藏、子会话、线程、已失效消息、压缩摘要和非用户消息。缺少所需字段时停止。导入期间不提问，重跑相同历史 ID 会跳过。建议先导入再开始使用，避免把早期意愿晚于撤回记录写入。

每条合格消息可能产生一次额外的同步模型调用。超过 4000 字符或匹配常见凭据格式的消息会跳过。模型失败或输出结构无效时不提问，检查宿主日志。建议核对导入后仍开放的愿望。

## 接收外部事件

由授权的邮件或日历连接器生成 UTF-8 JSONL 文件。时间表示获知新事实的时刻，具体行程写在正文里。试用时换成当前带时区的时间。

```jsonl
{"id":"calendar-83-r2","source":"calendar","at":"2026-12-12T11:00:00+08:00","text":"日历确认，下周我将自驾去苏州出差，车上有空位。"}
```

```sh
hermes dreamlayer events --input events.jsonl
hermes dreamlayer recent
```

此入口只接受 `mail` 和 `calendar`。在 `suggest` 模式下，标准输出只有通过筛选的问题，其他情况为空。宿主可以在接到新事件时调用命令，将输出交给已授权的个人会话。插件不会自行读取邮箱、创建定时任务或联系他人。每次变更使用新 ID。输出时即占用提问额度，没有送达回执或自动重发。

## 数据范围与删除

宿主模型会看到本轮输入和最多 16 条候选摘录。使用云模型会把这些内容交给服务商。影子模式也会调用模型。内置凭据规则只能过滤部分格式。

本地状态位于 `<资料目录>/plugin-data/dreamlayer/<范围>/recall.sqlite3`，按资料、本地界面或私聊分开。请保持目录私有并避开云同步。数据库保存愿望、顾虑、问题、证据片段、时间和处理结果，不存整段会话。数据没有自动过期策略。

```sh
hermes dreamlayer memories
hermes dreamlayer forget MEMORY_ID
```

撤回、完成和删除会移除该愿望与相关提问的存储文本，保留哈希、时间和去重状态，避免旧记录被重放。换了措辞的相同愿望可能被当作新内容。删除范围不包括 Hermes 历史、宿主回复、备份或模型服务商的记录。卸载插件不会自动清理资料目录。
