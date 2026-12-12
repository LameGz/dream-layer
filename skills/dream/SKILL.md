---
name: dream
description: 检查旧愿望因新情况重新可行的证据，查看 Dream Layer 的判断、导入指定的私人历史或忘记一条记录。
---

# Dream Layer 主动记忆

用户询问哪些旧愿望重新可行、为什么收到一个问题，或要求检查和调整主动记忆时使用。

1. 确认使用当前个人资料和已绑定的会话。私聊管理命令带上 `--chat-id`。不要在群里复述私人历史。
2. 用 `hermes dreamlayer recent` 查看近期判断，`hermes dreamlayer memories` 查看愿望与顾虑。独立 CLI 可用 `python -m dreamlayer recent` 和 `python -m dreamlayer memories`。两个入口各有独立的数据目录。
3. 用户要求导入历史时，先用 `hermes dreamlayer history --limit 20` 确认范围。只有在用户授权把选定内容交给宿主模型后才使用 `--apply`。
4. 当前用户需求优先。每个旧顾虑都要有新证据，愿望已撤回、事实不确定或时机不合适时保持安静。只给一个可忽略的问题。不要自行发送消息、订票、承诺或代替用户决定。
5. 用户明确要求忘记某条记录时，按匹配的 ID 使用 `hermes dreamlayer forget ID`。说明这只删除插件中的摘录。
6. 体验示例用 `python -m dreamlayer demo`。仅在用户明确要使用旧版夜间实验时参考[兼容说明](../../docs/nightly-skill.md)。不要把助手输出重新当成用户愿望。
