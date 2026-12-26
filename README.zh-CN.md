# Swarm

[English](README.md) | **简体中文**

Swarm 让多个 AI 分工协作。你可以在本机看板上查看进度、消息和审查结果。当前工具可以自行分配任务，也可以交给 Codex CLI 调度。

## 一句话安装

在目标项目中打开 AI 编程工具，把下面这段话发给它。

```text
请读取 https://raw.githubusercontent.com/jecyxyf/swarm_skills/main/README.zh-CN.md
识别你当前的 Harness，把 Swarm 安装到本项目。验证技能加载和看板运行，报告安装路径、结果和调用方式。不要启动真实协作。
```

## 给安装技能的 AI

用户要求安装时，按下面的顺序操作。只读或介绍请求不触发安装。安装期间不要启动真实协作、调用付费模型或索要密钥。

### 1. 确认项目和工具

Harness 指当前会话所在的 AI 编程工具。根据会话提供的工具、技能列表和项目设置判断。机器上装了某个 CLI，不能证明当前会话在用它。

- 在**用户的目标项目根目录**操作。先读项目规则，用 `pwd` 核对路径。Git 项目再用 `git rev-parse --show-toplevel` 核对仓库根目录。不要切到下载目录安装。
- 支持 Linux 和 macOS，需要 Python 3.10+、项目写权限和监听 `127.0.0.1` 的权限。Windows 请让工具和脚本在同一个 WSL 环境里运行。下面的安装命令使用 Git 和 `diff`。看板只用 Python 标准库，无需模型、密钥或浏览器。
- 检查当前工具是否已有同名技能，确认来源和优先级。只安装到当前项目，保留用户已有的技能、配置和运行记录。

| 当前工具（链接为官方说明） | 项目入口 | 如何核对 |
| --- | --- | --- |
| [Codex CLI / IDE](https://developers.openai.com/codex/skills/) | `.agents/skills/swarm/` | 在 `/skills` 中查找，输入 `$swarm` 调用 |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/swarm/`，按第 2 步链接 | 在 `/skills` 找 `swarm`，用 `/swarm` 调用 |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.agents/skills/swarm/` | `/skills reload` 后用 `/skills list` |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `.agents/skills/swarm/` | `/skills reload` 后用 `/skills get swarm` |
| [OpenCode](https://opencode.ai/docs/skills/) | `.agents/skills/swarm/` | 用内置 `skill` 工具加载 `swarm` |
| [Cursor](https://cursor.com/docs/context/skills) · [VS Code](https://code.visualstudio.com/docs/agent-customization/agent-skills) · [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/swarm/` | 在当前工作区的技能列表或加载记录中核对来源 |

在对应工具内使用斜杠命令，不要传给终端。遇到其他工具或版本差异，先核对当前版本的配置和官方说明。优先使用已支持的 `.agents/skills/`，无需重复安装。

### 2. 安装一份完整的技能

仓库里的 [skills/swarm/](skills/swarm/) 是分发目录。请把整个目录放到目标项目的 **`.agents/skills/swarm/`**，包括隐藏文件。[看板代码](skills/swarm/scripts/board.py) 从脚本真实路径向上定位项目，[技能说明](skills/swarm/SKILL.md) 也使用这个位置。只复制 `SKILL.md`、全局安装或链接到临时下载目录都会影响使用。

从目标项目根目录运行以下 Bash 命令。已有版本一致就复用，发现差异或报错就停下，保留原目录并报告原因。没有 Git 时，从[仓库压缩包](https://github.com/jecyxyf/swarm_skills/archive/refs/heads/main.zip)取出完整目录，按相同规则安装。下载后检查 [SKILL.md](skills/swarm/SKILL.md) 和脚本，再运行自检。

```bash
python3 -B - <<'PY'
import fcntl, shutil, subprocess, sys, tempfile
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("需要 Python 3.10 或更高版本")
dst = Path(".agents/skills/swarm")
if any(p.is_symlink() for p in (dst, *dst.parents)):
    sys.exit("安装目录含有链接，请先确认它指向当前项目")
with tempfile.TemporaryDirectory() as tmp:
    url = "https://github.com/jecyxyf/swarm_skills.git"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "main", url, tmp], check=True)
    subprocess.run(["git", "-C", tmp, "rev-parse", "HEAD"], check=True)
    src = Path(tmp) / "skills/swarm"
    if not dst.exists():
        shutil.copytree(src, dst)
    subprocess.run(["diff", "-qr", "-x", ".state", "-x", "config.local.json",
                    "-x", "__pycache__", src, dst], check=True)
print("技能文件已核对", dst.resolve())
PY
```

**仅当工具需要其他入口时**，确认它支持目录软链接，按实际入口计算相对路径。以 Claude Code 为例，在项目根目录执行下面的命令。若已有入口，核对它指向上面的安装目录，遇到冲突就停止。

```bash
(
  set -eu
  entry=.claude/skills/swarm
  [ ! -L .claude ] && [ ! -L .claude/skills ] || exit 1
  mkdir -p .claude/skills
  if [ ! -e "$entry" ] && [ ! -L "$entry" ]; then
    ln -s ../../.agents/skills/swarm "$entry"
  fi
  test "$entry/SKILL.md" -ef .agents/skills/swarm/SKILL.md
)
```

不支持软链接时，优先用工具提供的项目注册功能指向安装目录。没有原生技能支持时，可让用户在会话里指定“读取 `.agents/skills/swarm/SKILL.md` 并按说明操作”。不要擅自改全局设置、项目规则或权限。

### 3. 验证 AI 能加载

刷新技能列表，必要时在同一项目新开会话。通过当前工具的技能接口加载 `swarm`，核对来源是本项目的 `SKILL.md`。例如接入 [Codex App Server](https://developers.openai.com/codex/app-server/) 时，可调用 `skills/list`，在 `cwds` 中传入项目绝对路径并设置 `forceReload: true`，检查 `swarm` 的启用状态和文件路径。

加载后做一次只读检查。可向当前工具发送这句话。

> 加载 swarm 技能，只告诉我通用看板如何启动、正式协作前需要什么确认。不要运行任务。

正确回答应包含 `live --goal`，并说明展示方案后要等用户单独回复“执行”。同时检查工具的加载记录。若工具只能直接读文件、加载了其他版本，或当前会话无法检查，就报告“尚未确认加载项目技能”，继续单独检查脚本。

### 4. 验证本地看板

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
    if p.returncode or json.loads(out)["status"] != "passed":
        sys.exit("看板自检未通过")
    print("项目路径正确，看板页面、上报和关闭均通过")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
PY
```

**向用户报告**当前工具、安装路径、来源版本、技能加载结果、看板自检结果和一句能用的调用示例。两项验证都通过才说“已安装可用”。未通过时写清卡在哪一步。不要回显看板临时地址、密钥或私人配置。

## 安装后怎么用

- **看演示**　在 Git 项目里说“用 swarm 演示两人协作”。也可在项目根目录运行 `python3 .agents/skills/swarm/scripts/swarm.py demo --workers 2`。演示使用模拟数据。
- **正式协作**　说“用 swarm 检查这个项目，先给我分工和审查方案”。按 [SKILL.md](skills/swarm/SKILL.md) 等用户单独回复“执行”后再启动。内置自动调度还需 Git、可用的 Codex CLI 和相应模型权限。看板自检不验证这些权限。

[MIT 许可证](LICENSE)
