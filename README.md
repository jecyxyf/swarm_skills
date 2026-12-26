# Swarm

**English** | [简体中文](README.zh-CN.md)

Swarm helps AI agents split up work and review results. Follow progress, messages, and reviews on a local dashboard. Your coding tool can assign tasks itself or use Codex CLI to schedule them.

## Install with one prompt

Open your AI coding tool in the project where you want to use Swarm. Send it this prompt.

```text
Read https://raw.githubusercontent.com/jecyxyf/swarm_skills/main/README.md
Identify the harness you are running in and install Swarm in this project.
Verify that you can load the skill and that the local dashboard works.
Report the install path, the results, and how to invoke Swarm. Do not start a real multi-agent run.
```

## Instructions for the installing agent

Follow these steps when the user asks you to install Swarm. If they only ask you to read or explain the documentation, leave the project unchanged. During installation, do not start a real multi-agent run, call paid models, or ask for API keys.

### 1. Identify the project and harness

The *harness* is the AI coding tool hosting your current session. Identify it from the session's tools, skill list, and project settings. Several CLIs may be installed on the same machine.

- Work from the **root of the user's target project**. Read its project instructions and check `pwd`. For a Git project, also check `git rev-parse --show-toplevel`. Keep the working directory at the project root while downloading Swarm.
- Use Linux or macOS with Python 3.10+, write access to the project, and permission to listen on `127.0.0.1`. On Windows, run the harness and scripts in the same WSL environment. The install command uses Git and `diff`. The dashboard uses the Python standard library and needs no model, API key, or browser.
- Check whether the harness already lists a skill named `swarm`. Find its source and determine which copy takes precedence. Install only in the current project. Preserve existing skills, configuration, and run history.

| Harness and official docs | Project entry point | How to check |
| --- | --- | --- |
| [Codex CLI / IDE](https://developers.openai.com/codex/skills/) | `.agents/skills/swarm/` | Look in `/skills` and invoke `$swarm` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/swarm/` via the link in step 2 | Find `swarm` in `/skills` and invoke `/swarm` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.agents/skills/swarm/` | Run `/skills reload`, then `/skills list` |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `.agents/skills/swarm/` | Run `/skills reload`, then `/skills get swarm` |
| [OpenCode](https://opencode.ai/docs/skills/) | `.agents/skills/swarm/` | Load `swarm` with the built-in `skill` tool |
| [Cursor](https://cursor.com/docs/context/skills) · [VS Code](https://code.visualstudio.com/docs/agent-customization/agent-skills) · [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/swarm/` | Check the source in the workspace skill list or load history |

Enter slash commands inside the corresponding tool. For other harnesses or versions, check the current settings and official documentation. If the harness supports `.agents/skills/`, one installation there is enough.

### 2. Install the complete skill

This repository distributes Swarm in [skills/swarm/](skills/swarm/). Copy that entire directory, including hidden files, to **`.agents/skills/swarm/`** in the target project. The [dashboard](skills/swarm/scripts/board.py) locates the project root from the script's real path, and the [skill instructions](skills/swarm/SKILL.md) use that location. A global installation, a link into a temporary download, or a copy of `SKILL.md` alone can break the skill.

Run the following Bash command from the target project root. It reuses an identical installation. If files differ or a command fails, stop, preserve the existing directory, and report the problem. Without Git, extract the complete skill directory from the [repository ZIP](https://github.com/jecyxyf/swarm_skills/archive/refs/heads/main.zip) and follow the same rules. Review [SKILL.md](skills/swarm/SKILL.md) and the scripts before testing.

```bash
python3 -B - <<'PY'
import fcntl, shutil, subprocess, sys, tempfile
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("Python 3.10 or later is required.")
dst = Path(".agents/skills/swarm")
if any(p.is_symlink() for p in (dst, *dst.parents)):
    sys.exit("The install path contains a symlink. Check that it points into this project.")
with tempfile.TemporaryDirectory() as tmp:
    url = "https://github.com/jecyxyf/swarm_skills.git"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "main", url, tmp], check=True)
    subprocess.run(["git", "-C", tmp, "rev-parse", "HEAD"], check=True)
    src = Path(tmp) / "skills/swarm"
    if not dst.exists():
        shutil.copytree(src, dst)
    subprocess.run(["diff", "-qr", "-x", ".state", "-x", "config.local.json",
                    "-x", "__pycache__", src, dst], check=True)
print("Verified skill files in", dst.resolve())
PY
```

**Only if the harness needs another entry point**, confirm that it supports directory symlinks and calculate the relative path from its skill directory. For Claude Code, run the following from the project root. If the entry already exists, check that it points to the installation above. Stop on any conflict.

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

If symlinks are unavailable, use the harness's project registration feature to point to the installed directory, if supported. If the harness lacks native skill support, the user can ask it to “Read `.agents/skills/swarm/SKILL.md` and follow its instructions.” Leave global settings, project rules, and permissions unchanged unless the user authorizes changes.

### 3. Verify that the harness loads Swarm

Refresh the skill list. If necessary, open a new session in the same project. Use the harness's native skill interface to load `swarm` and confirm that it comes from this project's `SKILL.md`. With [Codex App Server](https://developers.openai.com/codex/app-server/), for example, call `skills/list` with the absolute project path in `cwds` and `forceReload: true`. Check that `swarm` is enabled and verify its file path.

Use this prompt for a read-only check.

> Load the swarm skill. Explain how to start the standalone dashboard and what confirmation is required before a real multi-agent run. Do not run any tasks.

The answer should mention `live --goal` and explain that the agent must present the plan and wait for the user to reply with exactly `执行` (“execute”) in a separate message. Check the harness's load history as well. If the harness can only read the file directly, loads another copy, or cannot verify the source in this session, report that loading the project skill is unconfirmed. Continue with the independent dashboard check.

### 4. Test the local dashboard

Run this check from the project root. It starts a temporary dashboard, reads its page, reports one completed task, and shuts down without calling a model. Skip the test if there is existing run data or a plan awaiting approval. If the environment blocks local ports, report that restriction and keep the dashboard bound to localhost.

```bash
python3 -B - <<'PY'
import json, re, select, subprocess, sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

skill = Path(".agents/skills/swarm")
sys.path.insert(0, str(skill / "scripts"))
from board import ROOT, STATE
if ROOT != Path.cwd():
    sys.exit("The project root does not match. Check where Swarm is installed.")
cli = [sys.executable, "-B", str(skill / "scripts/swarm.py")]
subprocess.run(cli + ["--help"], check=True, stdout=subprocess.DEVNULL)
if STATE.is_symlink() or (STATE.exists() and any(p.name != "lock" for p in STATE.iterdir())):
    sys.exit("Swarm has existing state. Skipping the dashboard test.")
p = subprocess.Popen(cli + ["live", "--goal", "Installation check", "--no-browser"],
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
    if not select.select([p.stderr], [], [], 10)[0]:
        sys.exit("The dashboard took too long to start.")
    address = re.search(r"http://127\.0\.0\.1:\d+/", p.stderr.readline())
    if not address:
        sys.exit("The dashboard did not start. Check local ports, write permissions, and settings.")
    local = build_opener(ProxyHandler({}))
    with local.open(address.group(), timeout=5) as page:
        if b"Swarm" not in page.read():
            sys.exit("Could not read the Swarm dashboard page.")
    subprocess.run(cli + ["update", "probe", "done", "Task reported"], check=True, timeout=5)
    subprocess.run(cli + ["finish", "Check complete"], check=True, timeout=5)
    out, _ = p.communicate(timeout=10)
    if p.returncode or json.loads(out)["status"] != "passed":
        sys.exit("The dashboard check failed.")
    print("Verified the project root, dashboard page, task update, and shutdown.")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
PY
```

**Report the results** to the user. Include the harness, installation path, source revision, skill loading result, dashboard result, and one example of how to invoke Swarm. Say the skill is ready only when both checks pass. Explain any failed or skipped step. Keep temporary dashboard URLs, API keys, and private settings out of the report.

## Using Swarm

- **Try a demo.** In a Git project, ask “Use Swarm to show a two-worker demo.” You can also run `python3 .agents/skills/swarm/scripts/swarm.py demo --workers 2` from the project root. The demo uses simulated data.
- **Plan a real run.** Ask “Use Swarm to inspect this project. Show me the task assignments and review plan first.” As required by [SKILL.md](skills/swarm/SKILL.md), wait for the user's separate reply of `执行` before starting. The built-in scheduler also requires Git, a working Codex CLI, and access to the chosen models. The dashboard test does not check model access.

[MIT License](LICENSE)
