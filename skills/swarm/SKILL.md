---
name: swarm
description: 用户要求 $swarm 协作、演示或控制看板，配置中转站、查询和刷新非 GPT 模型、查看 effort 和 Fast、测试模型或向指定中转模型提问时使用。正式协作先展示方案和各阶段的执行、审查模型，用户单独回复「执行」后才能启动。支持各平台上报和可选的 Codex 自动调度。询问设计、普通单人任务和 Docker Swarm 运维无需启动。
---

# Swarm 项目协作

总指挥使用当前会话。先区分中转命令、演示、运行任务和控制指令。以下命令都在项目根目录运行，`S=.agents/skills/swarm/scripts/swarm.py`。通用看板和中转命令只需要 Linux 或 macOS 上的 Python 3.10+。有桌面和 Chrome/Chromium 时看板自动打开独立窗口。没有桌面时或传入 `--no-browser` 时，命令在本机终端打印临时地址，请勿分享或写入日志。

## 按任务读取

- 先区分咨询、单独命令和正式协作。查询、配置、测试中转和选模型读[模型目录](references/models.md)。严禁泄露密钥，禁止通过中转调用 GPT。
- 单独看板、其他平台上报和模拟演示读[看板与演示](references/dashboard.md)。独立看板用 `python3 "$S" live --goal "目标"`。仅发 `$swarm` 或要求看效果时用 `demo --workers 2`。演示不调用模型。
- 暂停、增减员、消息、状态和清理读[控制](references/controls.md)和[交付与清理](references/delivery.md)。

## 正式协作

所有角色的 Agent 都必须以 YOLO 模式运行。

1. 先读项目规则、[总指挥职责](prompts/coordinator.md)和[确认要求](references/approval.md)。只要方案就停在方案。确认前仅总指挥做必要的只读检查和预检，不派人。使用其他平台时按[通用看板](references/dashboard.md)分工。
2. 使用 Codex 自动调度时先读[调度流程](references/schedule.md)、[模型原则](references/models.md)、[选模和计划示例](references/selection.md)、[交付边界](references/delivery.md)。只选可用的最新一代，简单任务优先速度，复杂任务优先智能，规划与独立审查使用执行方以外最聪明的系列。优先 xhigh，支持 Fast 即开启。用 `check --plan -` 预检。
3. 所有平台包括只读任务，都要在对话中展示完整分工、文件、模型、档位、验收和风险。等用户针对当前方案单独回复「执行」才能启动。自动调度须沿用原计划、参数和一次性编号，有写入时另加 `--approve-writes`。增员、改人选或档位、变更任务或范围都要重新确认。
4. 有 LikeC4 图册时，先读项目图册和同级 likec4 技能。影响架构、接口、协议或当前计划时将同步及生成文件纳入方案。验收对照实际源码、登记表和生成结果，未同步不得通过。只读任务仅报告差异。无图册时不自行安装。
