# Swarm

[English](README.md) | **简体中文**

[Swarm](skills/swarm/SKILL.md) 负责分工、进度看板和独立审查。[LikeC4](skills/likec4/SKILL.md) 维护中文架构图册，包含总体架构、各程序的目录图和框架图、可点击的接口手册、通讯报文及开发计划。两个技能默认一起安装，可以单独使用。

## 一句话安装

在目标项目中打开 AI 编程工具，发送下面这段话。

```text
请读取 https://raw.githubusercontent.com/jecyxyf/swarm_skills/main/README.zh-CN.md
按说明在当前项目安装 Swarm 和 LikeC4，追加图册协作规则，按真实源码初始化模板。核对技能加载、离线图册和看板，报告路径和结果。保留已有内容，不启动真实协作。
```

## 给安装技能的 AI

用户要求安装和初始化时按下面步骤完成。只读或介绍请求不触发写入。遵守目标项目的授权流程。不要修改业务代码、全局设置或权限，不提交、不推送，不启动真实协作或索取密钥。

### 1. 确认项目和工具

Harness 指当前会话所在的 AI 编程工具。根据会话提供的工具、技能列表和项目设置判断。机器上装了某个 CLI，不能证明当前会话在用它。

- 在**用户的目标项目根目录**操作。先读项目规则，用 `pwd` 核对路径。Git 项目再用 `git rev-parse --show-toplevel` 核对仓库根目录。不要切到下载目录安装。
- 支持 Linux 和 macOS，需要 Python 3.10+、项目写权限和监听 `127.0.0.1` 的权限。Windows 请让工具和脚本在同一个 WSL 环境里运行。图册使用 Node.js 24（最低 22.23.3）、npm 和锁定的 LikeC4 1.61.1。首次下载需要 Git 和 npm 仓库访问权限。导出高清图用本机 Chrome 或 Chromium，也可用 `CHROME_BIN` 指定路径。
- 检查当前工具是否已有 swarm 或 likec4 同名技能，确认来源和优先级。检查项目已有的图册和自定义路径。发现其他位置的图册时先核对迁移范围，避免重复创建。只安装到当前项目，保留用户已有的技能、配置和运行记录。

| 当前工具（链接为官方说明） | 项目入口 | 如何核对 |
| --- | --- | --- |
| [Codex CLI / IDE](https://developers.openai.com/codex/skills/) | `.agents/skills/` 下的两个目录 | 在 `/skills` 中查找，核对 `$swarm` 和 `$likec4` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` 下的两个链接 | 在 `/skills` 找 `/swarm`、`/likec4` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.agents/skills/` 下的两个目录 | `/skills reload` 后用 `/skills list` |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `.agents/skills/` 下的两个目录 | `/skills reload` 后分别查询两个技能 |
| [OpenCode](https://opencode.ai/docs/skills/) | `.agents/skills/` 下的两个目录 | 用内置 `skill` 工具逐个加载 |
| [Cursor](https://cursor.com/docs/context/skills) · [VS Code](https://code.visualstudio.com/docs/agent-customization/agent-skills) · [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` 下的两个目录 | 在当前工作区的技能列表或加载记录中核对来源 |

在对应工具内使用斜杠命令，不要传给终端。遇到其他工具或版本差异，先核对当前版本的配置和官方说明。优先使用已支持的 `.agents/skills/`，无需重复安装。

### 2. 检查并安装

在项目根目录执行。根据当前工具为**预检和安装两条命令**加上相同的选项。默认使用 `AGENTS.md`。Claude Code 加 `--claude`，创建相对链接并使用 `CLAUDE.md`。Gemini CLI 加 `--rules GEMINI.md`，Copilot 可用 `--rules .github/copilot-instructions.md`。已有入口引用 AGENTS.md 时可显式用 `--rules AGENTS.md`。仅安装 LikeC4 时去掉 `--bundle`，跳过 Swarm 的加载和看板测试。

```bash
repo="$(mktemp -d)" &&
  git clone -q --depth 1 -b main https://github.com/jecyxyf/swarm_skills.git "$repo" &&
  git -C "$repo" rev-parse HEAD &&
  installer="$repo/skills/likec4/scripts/install.py" &&
  python3 -B "$installer" --bundle --dry-run
```

查看[安装脚本](skills/likec4/scripts/install.py)和预检范围。在同一终端沿用本次下载和参数，按项目要求取得写入授权后继续。没有 Git 时使用[压缩包](https://github.com/jecyxyf/swarm_skills/archive/refs/heads/main.zip)内同一脚本。如需换终端，使用脚本的实际绝对路径。

```bash
python3 -B "$installer" --bundle
```

- 脚本将完整技能放入 `.agents/skills/swarm/` 和 `.agents/skills/likec4/`。新图册放在 `docs/architecture/`，包含模板、生成工具、项目内依赖和入门网页。规则仅追加一次。保留运行记录、私人配置和手写内容。
- 同版可复用。已有技能不同、目标路径冲突、图册不兼容或命令报错时，保留现场，报告差异。不要删除旧目录、覆盖图册或自动执行迁移。安装完只清理本次临时下载。

### 3. 用真实源码完成初始化

安装脚本只搭好模板。继续按 [LikeC4 技能](skills/likec4/SKILL.md) 的 `init` 和[初始化提示词](skills/likec4/references/提示词/01-初始化项目.md)执行，已安装的项目跳过复制。先读[使用规范](skills/likec4/references/使用规范.md)和项目图册 README。已有图册先只读核对手写内容和生成差异，再合并所需改动。

1. 对照入口、构建文件、调用点和测试，填写 `project.json` 及各程序的 `架构/<程序>/接口.json`。有源码时至少覆盖各程序入口和一条真实调用链。已实现接口填写可定位的 `anchor`。未核实的内容标明状态，不能用入门图或示例代替项目图册。
2. 按证据登记脱敏的通讯协议和当前计划。计划依次写开发目标、开发过程、实现接口、验证方案，每项接口一行。没依据时留空，不推进后续阶段。
3. 从项目根目录运行下面的验收命令。仅在无源码的空项目中给检查命令加 `--allow-empty`，并说明只有入门图。没有浏览器时改用 `npm run build`，注明图片和交互未验证。

```bash
(cd docs/architecture && npm run export) &&
  python3 -B .agents/skills/likec4/scripts/check.py
```

在 `docs/architecture/dist/index.html` 核对总图、程序目录、接口手册和已有报文的弹窗。检查脚本核对登记表、文件、源码片段、视图与布局。权限和实际行为仍需对照源码及测试。

### 4. 验证两个技能能加载

刷新技能列表，必要时在同一项目新开会话。通过当前工具的技能接口分别加载 `swarm` 和 `likec4`，核对来源是本项目的 `SKILL.md`。例如接入 [Codex App Server](https://developers.openai.com/codex/app-server/) 时，可调用 `skills/list`，在 `cwds` 中传入项目绝对路径并设置 `forceReload: true`，检查两者的启用状态和文件路径。

加载后做一次只读检查。可向当前工具发送这句话。

> 加载 swarm 和 likec4 技能，说明通用看板启动方式、正式协作的确认要求和图册计划的四个部分。不要运行任务。

正确回答应包含 `live --goal`，并说明展示方案后要等用户单独回复“执行”。核对四段式计划和工具加载记录。若工具只能直接读文件、加载了其他版本，或当前会话无法检查，就报告“尚未确认加载项目技能”，继续单独检查脚本。

### 5. 验证本地看板

在项目根目录运行。这个检查会启动临时看板，读取页面，上报一项已完成的任务并关闭看板，不调用模型。已有运行记录或待确认方案时跳过看板测试，保留现场。若当前环境禁止监听本机端口，报告限制，不要改成对外监听。

```bash
python3 -B - <<'PY'
import json, re, select, subprocess, sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

skill = Path(".agents/skills/swarm")
sys.path.insert(0, str(skill / "scripts"))
from board import ROOT, STATE
if ROOT != Path.cwd():
    sys.exit("项目路径不匹配，请检查实际安装位置")
cli = [sys.executable, "-B", str(skill / "scripts/swarm.py")]
subprocess.run(cli + ["--help"], check=True, stdout=subprocess.DEVNULL)
if STATE.is_symlink() or (STATE.exists() and any(p.name != "lock" for p in STATE.iterdir())):
    sys.exit("已有 Swarm 状态，未启动测试看板")
p = subprocess.Popen(cli + ["live", "--goal", "安装自检", "--no-browser"],
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
    if not select.select([p.stderr], [], [], 10)[0]:
        sys.exit("看板启动超时")
    address = re.search(r"http://127\.0\.0\.1:\d+/", p.stderr.readline())
    if not address:
        sys.exit("看板未启动，请检查本机端口、写入权限和配置")
    local = build_opener(ProxyHandler({}))
    with local.open(address.group(), timeout=5) as page:
        if b"Swarm" not in page.read():
            sys.exit("未读到看板页面")
    subprocess.run(cli + ["update", "probe", "done", "上报成功"], check=True, timeout=5)
    subprocess.run(cli + ["finish", "自检完成"], check=True, timeout=5)
    out, _ = p.communicate(timeout=10)
    if p.returncode or json.loads(out)["status"] != "reported":
        sys.exit("看板自检未通过")
    print("项目路径正确，看板页面、上报和关闭均通过")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
PY
```

**向用户报告**当前工具、安装路径、来源版本、两个技能的加载结果、规则文件、图册路径、核对范围和看板自检结果。按实际结果区分已安装、已初始化和未验证的部分。未通过时写清卡在哪一步。不要回显看板临时地址、密钥或私人配置。

## 安装后怎么用

| AI 指令 | 用途 |
|---|---|
| `$likec4 init` · `$likec4 open` | 初始化或查看图册 |
| `$likec4 design` · `$likec4 api` · `$likec4 protocol` | 设计架构、接口或通讯协议 |
| `$likec4 plan` · `$likec4 archive` | 制定本阶段计划，按要求归档已验收阶段 |
| `$likec4 sync` · `$likec4 check` · `$likec4 export` | 同步源码变更、只读核对、导出离线网页和图片 |

在使用模板的项目中，Swarm 先判断哪些图册内容需要同步。自动调度写入任务前，请确保 Git 版本包含图册登记表、工具、生成的模型、索引和布局。工作树复用主项目的依赖。全体独立审查员逐项通过且对图册影响判断一致，汇总工作树通过图册检查后才应用补丁。总指挥按授权范围导出网页和图片，核对后交付。通用看板由当前平台执行相同的验收流程。

- **看演示**　在 Git 项目里说“用 swarm 演示两人协作”。也可在项目根目录运行 `python3 .agents/skills/swarm/scripts/swarm.py demo --workers 2`。演示使用模拟数据。
- **全票验收**　至少两个不同模型独立审查。每个模型都须来自任务方以外的系列，且有依据证明强于最强任务模型。用 `--reviewers N` 增加人数。所有审查员逐项核对全部任务、文件和验收标准。一票否决就返工，全员重新审查。漏审、超时或缺少合格模型时均不能交付。详见[选模要求](skills/swarm/references/selection.md)。
- **其他平台**　`live --goal` 仅上报进度，结束状态为 `reported`。正式验收使用 [`live --plan` 和 `review`](skills/swarm/references/dashboard.md)，由当前平台核实模型身份并上报真实结论。每项全票通过才可获得 `passed`。
- **正式协作**　说“用 swarm 检查这个项目，先给我分工和审查方案”。按 [SKILL.md](skills/swarm/SKILL.md) 等用户单独回复“执行”后再启动。内置自动调度还需 Git、可用的 Codex CLI 和相应模型权限。看板自检不验证这些权限。

[MIT 许可证](LICENSE)
