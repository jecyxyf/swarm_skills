## 总指挥如何准备选模依据

- 先拆任务并标明 `kind`。常规、步骤明确的任务用 `simple`，需要推理或综合判断的用 `complex`（省略时的默认值）。独立规划和阶段审查分别用 `planning` 和 `review`。总指挥负责确认前的分工草案，正式规划和独立审查都要等确认后才能派出。最终审查由调度器自动安排。
- 只查询获准使用的来源。本机用 `models --local --json`，中转用 `refresh --json`，中转 ID 加 `relay:` 前缀。要求非 GPT 中转时只列满足条件的中转候选。不要加入未经授权的来源或让用户自己打分。
- 从当前能胜任任务的模型中，对照发布说明、可核实的目录信息和可比实测，按真实系列核对最新一代。总指挥填写 `candidates`。每项用 `model` 标明完整 ID，`family` 填真实模型系列，同一系列的别名、档位和不同接入渠道使用同一标识。只有已核实的最新一代才标 `latest: true`。聚合中转站名称不能代替模型系列。
- `speed` 和 `intelligence` 分别填相对排名，1 最优，允许并列。`evidence` 写明版本和比较依据及不确定性。速度不明时并列并注明未测。不要把连通性、模型名、Fast 或推理档位当成能力排名。无法核实版本或第三方推理能力时，先查证并说明缺口，不编造结论。
- 预检按[四条选模原则](models.md)排序。为所有终审员预留不同模型，默认两名。每名终审员的 `intelligence` 数值必须小于本次所有任务模型的最小值，且不属于任何任务模型系列。两名审查员之间可以并列。排除别名，不能用同一模型的不同渠道或档位占两席。规划和阶段复核也会产生待验收的内容，使用执行方以外的模型，不能兼任终审。指定人选不自动替换，缺少合格人选时停止预检。
- 自动模式下不用传模型或档位。只在用户明确指定时用 `model`、`effort`、`service_tier` 覆盖单项任务。指定模型也要在本次最新候选中，不能破坏独立审查。强度从 `xhigh`、`high`、`medium`、`low`、`minimal`、`none` 依次选可用档。速度优先 `fast`，未声明则用 `default`，不自动选择 `ultrafast`。
- `check` 和 `start` 各复核一次目录。脚本核对可用性、档位和分工，不会从目录自动测出速度和智能。方案需展示比较依据、实际请求档位和回退原因。任务失败时刷新中转目录，原模型或档位不可用时停止，变更须重新确认。

### 只读预检示例

下列型号和排名是虚构示例。实际运行前，总指挥按当次目录和可靠依据替换候选。

```bash
S=.agents/skills/swarm/scripts/swarm.py
python3 "$S" check --workers 2 --plan - <<'JSON'
{
  "goal": "核对项目编译说明",
  "candidates": [
    {"model":"example-a","family":"A","latest":true,"speed":1,"intelligence":3,"evidence":"示例 A，最新一代，响应最快"},
    {"model":"example-b","family":"B","latest":true,"speed":2,"intelligence":1,"evidence":"示例 B，最新一代，复杂推理最强"},
    {"model":"example-c","family":"C","latest":true,"speed":3,"intelligence":2,"evidence":"示例 C，最新一代，推理能力排名第二"}
  ],
  "acceptance": ["列出脚本与文档中的命令及行号", "逐项说明产物路径是否一致"],
  "risks": ["只核对文字和脚本，不验证本机编译是否成功"],
  "tasks": [
    {"id":"build","kind":"simple","title":"检查脚本","brief":"只读 build.sh 和 BUILD.bazel，列出构建目标及产物。"},
    {"id":"docs","kind":"simple","title":"检查说明","brief":"只读 AGENTS.md，列出编译和运行命令及出处。"},
    {"id":"compare","kind":"complex","title":"核对一致性","brief":"对比脚本与文档，列出不一致项及证据。","depends_on":["build","docs"]}
  ]
}
JSON
```

在此停下，展示预检结果并等待用户回复。确认后才把示例命令的 `check` 换成 `start --plan-id 本次编号 --confirm 执行`，其余参数和 JSON 保持一致。预检不调用模型，只在本项目的 `.state/` 保存一份待确认方案的校验值。新预检、启动或 `cleanup` 会让旧编号失效。
