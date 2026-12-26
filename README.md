# Swarm

**English** | [简体中文](README.zh-CN.md)

[Swarm](skills/swarm/SKILL.md) coordinates tasks and independent reviews on a local dashboard. [LikeC4](skills/likec4/SKILL.md) maintains a Chinese architecture handbook with diagrams, clickable API references, message examples and development plans. The default installation includes both skills. You can use either independently.

## Install with one prompt

Open your coding tool in the target project and send this prompt.

```text
Read https://raw.githubusercontent.com/jecyxyf/swarm_skills/main/README.md
Install Swarm and LikeC4 in this project. Append the handbook rules and initialize the template from the actual source code. Verify both skills, the offline handbook and the dashboard. Report paths and results. Preserve existing work and do not start a real multi-agent run.
```

## Instructions for the installing agent

Follow these steps for an installation request. Leave the project unchanged for a request to read or explain the documentation. Follow the project's approval rules. Preserve application code, global settings and permissions. Do not commit, push, request credentials or run a real team during installation.

### 1. Identify the project and harness

The *harness* is the AI coding tool hosting your current session. Identify it from the session's tools, skill list, and project settings. Several CLIs may be installed on the same machine.

- Work from the **root of the user's target project**. Read its project instructions and check `pwd`. For a Git project, also check `git rev-parse --show-toplevel`. Keep the working directory at the project root while downloading Swarm.
- Use Linux or macOS with Python 3.10+, write access to the project, and permission to listen on `127.0.0.1`. On Windows, run the harness and scripts in the same WSL environment. Use Node.js 24 (minimum 22.23.3) and npm for the handbook. The template pins LikeC4 1.61.1. The initial download needs Git and npm registry access. PNG export uses local Chrome or Chromium. Set `CHROME_BIN` for a custom path.
- Check whether the harness already lists `swarm` or `likec4`. Check the source and precedence of each. Locate existing handbooks and resolve any custom path before creating another handbook. Install only in the current project. Preserve existing skills, configuration, and run history.

| Harness and official docs | Project entry point | How to check |
| --- | --- | --- |
| [Codex CLI / IDE](https://developers.openai.com/codex/skills/) | Both directories in `.agents/skills/` | Look in `/skills` for `$swarm` and `$likec4` |
| [Claude Code](https://code.claude.com/docs/en/skills) | Both links in `.claude/skills/` | Check `/swarm` and `/likec4` in `/skills` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | Both directories in `.agents/skills/` | Run `/skills reload`, then `/skills list` |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | Both directories in `.agents/skills/` | Run `/skills reload`, then check each skill |
| [OpenCode](https://opencode.ai/docs/skills/) | Both directories in `.agents/skills/` | Load each with the built-in `skill` tool |
| [Cursor](https://cursor.com/docs/context/skills) · [VS Code](https://code.visualstudio.com/docs/agent-customization/agent-skills) · [Antigravity](https://antigravity.google/docs/skills/) | Both directories in `.agents/skills/` | Check the source in the workspace skill list or load history |

Enter slash commands inside the corresponding tool. For other harnesses or versions, check the current settings and official documentation. If the harness supports `.agents/skills/`, one installation there is enough.

### 2. Preview and install

Run both commands in the target project root. Use the **same options** for preview and installation. The default rule file is `AGENTS.md`. For Claude Code, add `--claude` to create project links and use `CLAUDE.md`. For Gemini CLI add `--rules GEMINI.md`. Copilot can use `--rules .github/copilot-instructions.md`. If the harness already includes AGENTS.md, select `--rules AGENTS.md` explicitly. For LikeC4 alone, omit `--bundle` and skip the Swarm loading and dashboard tests.

```bash
repo="$(mktemp -d)" &&
  git clone -q --depth 1 -b main https://github.com/jecyxyf/swarm_skills.git "$repo" &&
  git -C "$repo" rev-parse HEAD &&
  installer="$repo/skills/likec4/scripts/install.py" &&
  python3 -B "$installer" --bundle --dry-run
```

Review the [installer](skills/likec4/scripts/install.py) and the proposed paths. Follow project approval rules before proceeding with the same download in the same shell. Without Git, extract the [repository ZIP](https://github.com/jecyxyf/swarm_skills/archive/refs/heads/main.zip) and use the same script. If you change shells, use the absolute path to that script.

```bash
python3 -B "$installer" --bundle
```

- The script installs both directories in `.agents/skills/`, appends one handbook rule block and creates `docs/architecture/` with the template, tools, local dependencies and a starter page. It preserves existing run history, private settings and handwritten content.
- An identical installation can be reused. On a different skill version, conflicting path, incompatible handbook or failed command, preserve the existing files and explain the difference. Do not replace or migrate the existing handbook automatically. Remove only the temporary download you created.

### 3. Initialize the handbook from the project

The installer sets up the template. Complete `init` using the [LikeC4 skill](skills/likec4/SKILL.md) and [initialization instructions](skills/likec4/references/提示词/01-初始化项目.md). Skip copying when already installed. Read the [conventions](skills/likec4/references/使用规范.md) and the project's handbook README. For an existing handbook, inspect handwritten edits and generated files before merging changes.

1. Check entry points, build files, callers and tests. Populate `project.json` and each program's `架构/<id>/接口.json`. For a codebase, document each program's entry point and at least one actual call path. Record source text in `anchor` for implemented APIs. Mark uncertainties. A starter diagram or sample does not count as source coverage.
2. Document sanitized messages and the current plan where there is evidence. Use four sections for goals, development steps, interfaces (one per row) and verification. Leave unsupported lists empty. Stay within the requested stage.
3. Run the following from the project root. Add `--allow-empty` to the check only for an empty project with no source and report the starter status. Without a browser, use `npm run build` and flag PNGs and interactions as unverified.

```bash
(cd docs/architecture && npm run export) &&
  python3 -B .agents/skills/likec4/scripts/check.py
```

In `docs/architecture/dist/index.html`, check the overview, program directories, API navigation and any message dialogs. The checker verifies registered files, source anchors, generated content, views and layouts. Confirm actual behavior and access rules separately against source and tests.

### 4. Verify both skills

Refresh the skill list. If necessary, open a new session in the same project. Use the harness's native skill interface to load `swarm` and `likec4` and confirm that each comes from this project's `SKILL.md`. With [Codex App Server](https://developers.openai.com/codex/app-server/), for example, call `skills/list` with the absolute project path in `cwds` and `forceReload: true`. Check both enabled flags and file paths.

Use this prompt for a read-only check.

> Load swarm and likec4. Explain the dashboard command, the confirmation required for real collaboration, and the four sections of a handbook plan. Do not run any tasks.

The answer should mention `live --goal` and explain that the agent must present the plan and wait for the user to reply with exactly `执行` (“execute”) in a separate message. Check the harness's load history as well. If the harness can only read the file directly, loads another copy, or cannot verify the source in this session, report that loading the project skill is unconfirmed. Continue with the independent dashboard check.

### 5. Test the local dashboard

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
    if p.returncode or json.loads(out)["status"] != "reported":
        sys.exit("The dashboard check failed.")
    print("Verified the project root, dashboard page, task update, and shutdown.")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
PY
```

**Report the results** to the user. Include the harness, installation path, source revision, rule file, skill loading results, handbook path, source coverage and dashboard result. Distinguish installation from initialization and verification. Explain any failed or skipped step. Keep temporary dashboard URLs, API keys, and private settings out of the report.

## Using the skills

| AI prompt | Purpose |
|---|---|
| `$likec4 init` · `$likec4 open` | Initialize or view the handbook |
| `$likec4 design` · `$likec4 api` · `$likec4 protocol` | Design architecture, APIs or protocols |
| `$likec4 plan` · `$likec4 archive` | Plan the current stage or archive an accepted plan upon request |
| `$likec4 sync` · `$likec4 check` · `$likec4 export` | Synchronize changes, check without writing, or export the offline page and PNGs |

Swarm plans account for the handbook impact of changes. Before scheduled writes, include the handbook inputs, tools, models, indexes and layout snapshots in the Git revision. Worktrees use dependencies from the main project. All reviewers must agree on the handbook impact. The scheduler checks the combined worktree before applying patches. The coordinator then exports and checks the approved deliverables. In dashboard-only mode the host performs these checks.

- **Try a demo.** In a Git project, ask “Use Swarm to show a two-worker demo.” You can also run `python3 .agents/skills/swarm/scripts/swarm.py demo --workers 2` from the project root. The demo uses simulated data.
- **Review every item.** Swarm requires at least two distinct models from outside the task owners’ model families. Each must outrank the strongest task model on the intelligence ranking backed by the coordinator’s evidence. Set `--reviewers N` for a larger panel. Each reviewer checks every task, file and acceptance criterion independently. A veto triggers rework and a fresh review by the entire panel. Missing votes and timeouts block delivery. [Selection rules](skills/swarm/references/selection.md)
- **Report from other tools.** `live --goal` reports progress only (`reported`). Use [`live --plan` and `review`](skills/swarm/references/dashboard.md) for formal acceptance. The host verifies model identities and supplies the actual reviews. Only unanimous approval of every item can produce `passed` in a real run.
- **Plan a real run.** Ask “Use Swarm to inspect this project. Show me the task assignments and review plan first.” As required by [SKILL.md](skills/swarm/SKILL.md), wait for the user's separate reply of `执行` before starting. The built-in scheduler also requires Git, a working Codex CLI, and access to the chosen models. The dashboard test does not check model access.

[MIT License](LICENSE)
