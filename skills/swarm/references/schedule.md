# Codex 自动调度（可选）

仅此模式的 `check` 和 `start` 需要 Git、Codex CLI 和可用的角色模型。本机模型使用原有登录，中转模型使用[中转配置](models.md)。总指挥沿用当前会话。

1. 读[总指挥职责](../prompts/coordinator.md)和当前项目的协作规则。用户明确要求并行执行时才调用真实执行员。不要让执行员再启动其他智能体。用户只要方案时只输出方案。
2. 按[选模规则和示例](selection.md)准备计划。计划必须包含 `goal`、`candidates`（总指挥核对的模型）、`tasks`、`acceptance`（验收标准）、`risks`（风险及注意事项）。后两项可用非空文字或文字列表。每项任务有唯一英文小写 ID，不能占用 `reviewer` 或 `reviewer-` 前缀，依赖项排在前面。每条验收标准单独列为数组一项。`kind` 填 `simple`、`complex`、`planning` 或 `review`。用 `brief` 写清输入、目标、具体步骤、约束和验收条件。省略 `files` 表示只读。写入时列出确切相对文件名，同一文件只交给一名执行员。
3. 用 `check --plan -` 预检配置和计划。`--workers N` 限制执行并发。终审另行并行，人数由 `config.json` 的 `reviewer.count` 指定，默认 2。可用 `--reviewers N` 设置本次人数，最少 2。可重复使用 `--reviewer-model` 指定不同模型，余下名额自动补足。若用户指定了模型、推理强度、档位，分别用 `--worker-model`、`--worker-effort`、`--worker-service-tier` 或对应的 `--reviewer-…` 参数。强度也可用原参数 `--worker-reasoning` 和 `--reviewer-reasoning`。单次设置不改全局配置。不能把请求的速度档位说成实测速度。
4. 将 `check` 的完整方案和编号展示给用户，按[确认流程](approval.md)等待。收到「执行」后由总指挥沿用原计划、原参数和该编号，使用 `start --plan - --plan-id 编号 --confirm 执行`。有文件修改时还要加 `--approve-writes`。用户只需回复「执行」，不用抄编号。脚本核对参数和一次性编号，总指挥负责核实聊天中的授权。编号失效或分支、提交、方案、人数、角色配置变化时，重新预检并等待新确认。不得让子进程自行提交、推送或对外发布。
5. 让命令持续运行，等到退出。看板自动弹出，任务进度、分工、消息和审查过程只在看板显示，聊天中仅处理需要用户决定的问题、用户主动询问和最终结果。结束、失败或停止都会关闭专用看板，暂停时保留窗口。关闭窗口不会停止任务，使用 `board` 重开。
6. 运行中可用 `status` 查进度。结束后根据启动命令输出的 `result`、`reviewers`、`review_items` 和 `artifacts` 核对报告、测试证据、审查结论及实际 Git 变更。只交付确实完成和验证的内容。未通过审查时不要直接应用暂存补丁。
