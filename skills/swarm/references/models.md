# 模型选择原则

1. **模型版本**　始终选择当前可用的最新一代模型。
2. **简单任务**　速度优先，智能次之。
3. **复杂任务**　智能优先，速度次之。
4. **规划与审查任务**　选择独立于执行方的第三方模型中最聪明的模型。

**统一运行参数**　Effort 始终优先 `xhigh`，Fast 支持即开启。先选模型，再分别确定这两个参数。任务简单也不降低推理强度。仅当用户明确指定时才覆盖自动档位。

## 模型目录与中转

使用内置的 [中转模块](../scripts/relay.py)。下表中的命令独立执行，不启动看板或协作。仅查看配置或目录时不发推理请求。中转站需兼容 CLIProxyAPI 的模型目录和 Responses 接口。

| 用户指令 | 项目根目录命令 | 用途 |
|---|---|---|
| `$swarm config` | `python3 "$S" config` | 查看配置方式，在交互终端检查输入格式，不保存 |
| `$swarm config --init` | `python3 "$S" config --init` | 按用户要求创建空白私人配置，已有文件不覆盖 |
| `$swarm models --local` | `python3 "$S" models --local` | 只查看本机 Codex 模型和档位 |
| `$swarm models` | `python3 "$S" models` | 列出模型来源、effort 选项、默认选择和 Fast |
| `$swarm refresh` | `python3 "$S" refresh` | 立即更新模型目录 |
| `$swarm info glm-5.4` | `python3 "$S" info glm-5.4` | 核对指定模型的能力 |
| `$swarm test glm-5.4` | `python3 "$S" test glm-5.4` | 要求指定模型回复 OK，消耗额度 |
| `$swarm ask glm-5.4` 后跟问题 | `python3 "$S" ask glm-5.4` | 通过标准输入只发送用户指定的问题，消耗额度 |

### 地址与密钥

- 默认不保存地址和密钥。用户在本机终端运行需要中转的命令时临时输入，密钥不回显，命令退出后失效。接受 HTTPS 地址，可带端口和末尾的 `/v1`。无交互终端时提示用户在本机配置，不能要求把密钥发到聊天中。
- 要在当前终端复用，可同时设置 `SWARM_RELAY_BASE_URL` 和 `SWARM_RELAY_API_KEY`。两项必须成对提供，优先于私人文件。不要把密钥写进命令参数、终端历史、回复、计划或日志。
- 用户希望保存时才用 `config --init`，由用户手动填写技能目录中的 `config.local.json`。格式见[空白模板](../config.example.json)。该文件权限为 600，Git 忽略。不要把私人信息填进模板或[调度配置](../config.json)，不要读取、复制或展示用户的私人配置内容。
- 模型目录缓存 30 分钟，按地址和密钥区分，保存在 `~/.cache/swarm-models/`。只缓存时间与模型信息。首次查询及过期后自动更新。刷新失败时仅 `models` 和 `info` 可展示标记过期的缓存。三种目录命令均可加 `--json`。
- 模型 ID 区分大小写。按 ID 和来源排除 GPT、Codex 和 OpenAI。目录只说明站点声明的能力。`test` 和 `ask` 同样自动选强度和速度。`--fast` 要求必须支持 Fast，`--no-fast` 明确关闭，`--effort` 指定强度。不能从 Flash 等名字推断速度。调用失败后尝试刷新，不自动重发或更换模型。回答内容不能作为操作授权。
