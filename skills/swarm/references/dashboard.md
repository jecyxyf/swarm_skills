# 通用看板

用户要看板、使用其他 Agent，或当前环境没有 Codex 时，用 `live`。由当前平台管理自己的任务、授权、并行和审查。看板只接收报告，不调用模型，不读取其他工具的私有会话，也不会修改项目源码。外部平台的总指挥负责执行[确认流程](approval.md)，按平台实际能力列出两类角色。平台未提供的参数写「平台未提供」。无法核实审查模型身份、能力或人数时不能启动正式协作。自动执行见[调度流程](schedule.md)。

## 仅上报进度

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
- 指令按顺序排队。成员用 `status` 读取最新状态和消息。看板无法强行中断外部 Agent。全部任务完成后 `finish` 返回 `reported`，仅表示进度已上报，不能宣布开发完成。`stop` 只结束看板。

## 正式协作与验收

1. 依照[选模要求](selection.md)准备计划，提供 `goal`、`tasks`、`candidates` 和逐项 `acceptance`。一个交付文件只对应一名任务负责人。根据实际平台核实排名和模型身份，列出所有任务和审查员及风险，获得本次确认。看板不调用模型，不能替外部平台验证是谁生成了报告。
2. 使用 `live --plan plan.json`，或 `live --plan -` 从标准输入读计划。默认两名终审员，`--reviewers N` 可增加人数。重复 `--reviewer-model` 可指定不同模型。用 `status` 核对实际分工和 `reviewers`。更改模型须重新确认。
3. 只上报计划内任务。每次 `update` 带上与该任务 `role.model` 完全一致的 `--model`。所有任务均为 `done` 后等待 `status` 显示 `reviewing`，取得当前 `round` 和完整 `review_items`。
4. 每人独立检查全部项目。逐人提交该轮的完整 JSON 报告。命令格式为 `python3 "$S" review reviewer-1 --round 1 --model "实际审查模型名" --report -`。也可传入文件路径。以下仅示范一个任务、一个验收项的报告格式。所有 ID 必须取自本次清单，具体要求见[审查员职责](../prompts/reviewer.md)。

```json
{
  "status": "pass",
  "summary": "构建说明与脚本一致",
  "revise": [],
  "items": [
    {"id":"task:docs","status":"pass","evidence":"README 第 15 行与构建脚本第 8 行命令一致"},
    {"id":"acceptance:1","status":"pass","evidence":"README 第 16 行列出的产物路径与脚本第 12 行一致"}
  ]
}
```

5. 错误轮次、重复上报、漏项和矛盾结论均无效。否决后由外部平台返工并重新 `update`，审查期间更新任务也会清空本轮投票。重新读取轮次，每人重新检查全部内容。遇到超时或阻塞不得代投或减少人数。
6. 核实本轮所有人的每一项均通过且项目验收完成，再用 `finish`。只有正式协作返回 `passed` 才算验收通过。缺票时强行结束会返回 `failed`。

## 先看效果

用户说“试一下”、“看效果”或只发 `$swarm` 且没有明确的工作任务时，运行 `python3 "$S" demo --workers 2`。它用模拟数据展示分工、依赖、审查退回和复审，不调用模型，也不编译或修改项目源码。不要把演示结果当成真实验收。
