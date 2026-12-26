# 通用看板

用户要看板、使用其他 Agent，或当前环境没有 Codex 时，用 `live`。由当前平台管理自己的任务、授权、并行和审查。看板只接收报告，不调用模型，不读取其他工具的私有会话，也不会修改项目源码。外部平台的总指挥负责执行[确认流程](approval.md)，按平台实际能力列出两类角色。平台未提供的参数写「平台未提供」，没有独立审查员时写明原因，不套用 Codex 默认值。自动执行见[调度流程](schedule.md)。

在一个持续运行的终端启动看板，在同一项目的其他终端上报。以下为命令格式示例。实际使用时按真实情况填写进度和结果。

```bash
S=.agents/skills/swarm/scripts/swarm.py
python3 "$S" live --goal "检查构建说明"
```

```bash
S=.agents/skills/swarm/scripts/swarm.py
python3 "$S" update docs running "检查说明" --title "核对文档" --model "实际模型名"
python3 "$S" update build running "检查输出目录" --title "检查脚本"
python3 "$S" send docs "请核对 bin/program" --from build
python3 "$S" status
python3 "$S" update docs done "文档已核对"
python3 "$S" update build done "输出目录已核对"
python3 "$S" finish "检查完成"
```

- 第一次 `update` 就会添加成员和任务。ID 以小写字母开头，可含小写字母、数字、下划线和短横线。状态可用 `pending`、`running`、`blocked`、`done`、`failed`。不知道模型时省略 `--model`。
- 指令按顺序排队。成员用 `status` 读取最新状态和消息。看板无法强行中断外部 Agent。只有全部任务完成时 `finish` 才算成功，`stop` 只结束看板。

## 先看效果

用户说“试一下”、“看效果”或只发 `$swarm` 且没有明确的工作任务时，运行 `python3 "$S" demo --workers 2`。它用模拟数据展示分工、依赖、审查退回和复审，不调用模型，也不编译或修改项目源码。不要把演示结果当成真实验收。
