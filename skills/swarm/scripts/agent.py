"""Codex process adapter. Children have no authority to approve or publish changes."""
import json
import os
import signal
import subprocess
import time

from board import ROOT
import relay
from roles import relay_flags


def git(cwd, *args, input=None):
    p = subprocess.run(["git", "--no-optional-locks", "-C", str(cwd), *args], input=input,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors="replace").strip()[:800] or "Git 操作失败")
    return p.stdout


def schema(review, likec4=False):
    fields = {"status": {"type": "string", "enum": ["pass", "revise"] if review else ["done", "blocked"]},
              "summary": {"type": "string"}}
    if review:
        if likec4:
            fields["likec4"] = {"type": "string", "enum": ["updated", "unaffected", "stale"]}
        fields["revise"] = {"type": "array", "items": {"type": "string"}}
        fields["items"] = {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"id": {"type": "string"}, "status": {"type": "string", "enum": ["pass", "revise"]},
                           "evidence": {"type": "string"}},
            "required": ["id", "status", "evidence"]}}
    else:
        fields["messages"] = {"type": "array", "items": {"type": "object",
            "properties": {"to": {"type": "string"}, "text": {"type": "string"}},
            "required": ["to", "text"], "additionalProperties": False}}
    return {"type": "object", "required": list(fields), "properties": fields, "additionalProperties": False}


def command(role, writable, schema_path, result_path, catalog_path):
    options = relay_flags(role, catalog_path) if role["provider"] == "relay" else []
    if role["service_tier"] != "default":
        options += ["--service-tier", role["service_tier"]]
    elif role["provider"] == "codex":
        options += ["-c", 'service_tier="default"']
    return ["codex", "exec", "--json", "--no-subagents", "--disable", "multi_agent_v2",
            "--ephemeral", "--sandbox", "workspace-write" if writable else "read-only",
            "--model", role["model"], "--effort", role["reasoning"], *options,
            "--output-schema", str(schema_path), "--output-last-message", str(result_path), "-"]


class Workspace:
    """Changes are staged per task. Apply once, after independent review."""
    def __init__(self, folder, tasks, writes):
        self.folder, self.tasks, self.writes = folder, tasks, writes
        self.paths = set()
        self.patches = {}
        if writes:
            if git(ROOT, "rev-parse", "--show-toplevel").decode().strip() != str(ROOT):
                raise ValueError("写入任务需要在项目 Git 根目录运行")
            self.base = git(ROOT, "rev-parse", "HEAD").strip().decode()
            self.check_base()

    def check_base(self):
        if git(ROOT, "rev-parse", "HEAD").strip().decode() != self.base or git(ROOT, "status", "--porcelain", "--untracked-files=no"):
            raise ValueError("工作区已有已跟踪文件修改或基准提交变化，保留补丁，暂不应用。")
        for task in self.tasks:
            for name in task["files"]:
                path = ROOT / name
                if path.resolve() != path or (path.exists() and not path.is_file()):
                    raise ValueError("目标路径是链接或特殊文件 " + name)
                if path.exists() and not git(ROOT, "ls-files", "--", name):
                    raise ValueError("目标已存在未跟踪文件 " + name)

    def make(self, key, task):
        if not self.writes:
            return ROOT
        path = self.folder / ("tree-" + key)
        git(ROOT, "worktree", "add", "--quiet", "--detach", str(path), self.base)
        self.paths.add(path)
        needed = set(self.patches) if task is None else set(task["ancestors"]) | {task["id"]}
        for item in self.tasks:
            tid = item["id"]
            if tid in needed and self.patches.get(tid):
                git(path, "apply", "--binary", "-", input=self.patches[tid])
        return path

    def collect(self, task, path):
        if not task["files"]:
            return
        files = task["files"]
        for name in files:
            target = path / name
            if target.resolve() != target or (target.exists() and not target.is_file()):
                raise ValueError("不可交付链接或特殊文件 " + name)
            if target.is_file() and not git(path, "ls-files", "--", name):
                git(path, "add", "--intent-to-add", "--", name)
        if git(path, "rev-parse", "HEAD").strip().decode() != self.base:
            raise ValueError("执行员改变了 Git 提交，终止应用")
        # Only this task's exact paths can enter the delivery patch.
        diff = git(path, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--", *files)
        self.patches[task["id"]] = diff
        (self.folder / "results" / (task["id"] + ".patch")).write_bytes(diff)

    def release(self, path):
        if path in self.paths:
            git(ROOT, "worktree", "remove", "--force", str(path))
            self.paths.remove(path)

    def apply(self):
        if self.writes:
            patch = b"".join(self.patches.get(task["id"], b"") for task in self.tasks)
            if patch:
                self.check_base()
                git(ROOT, "apply", "--check", "--binary", "-", input=patch)
                git(ROOT, "apply", "--binary", "-", input=patch)
                # Only discard exact copies after Git accepted the whole patch.
                for tid, content in self.patches.items():
                    saved = self.folder / "results" / (tid + ".patch")
                    try:
                        if not saved.is_symlink() and saved.read_bytes() == content:
                            saved.unlink()
                    except OSError:
                        # A cleanup failure must not trigger a second application.
                        pass


class Job:
    def __init__(self, board, key, task, prompt, role, cwd, *, likec4=False):
        self.cwd, self.task, self.key = cwd, task, key
        self.role = role
        self.review = task is None
        self.started = self.last = time.monotonic()
        self.tokens = 0
        self.note = "正在审查" if self.review else "正在执行"
        self.log = board.path / "logs" / (key + ".jsonl")
        self.err = self.log.with_suffix(".stderr")
        self.out = board.path / "results" / (key + ".json")
        schema_file = board.path / ("reviewer.json" if self.review else "worker.json")
        if not schema_file.exists():
            schema_file.write_text(json.dumps(schema(self.review, likec4)))
        env = dict(os.environ, GIT_LITERAL_PATHSPECS="1")
        # Avoid inherited parent-session identifiers. Keep the user's normal CLI login.
        env.pop("CODEX_THREAD_ID", None)
        env.pop(relay.KEY_ENV, None)
        env.pop(relay.URL_ENV, None)
        if role["provider"] == "relay":
            relay.recheck(role)
            env[relay.KEY_ENV] = relay.settings().secret
        command_line = command(role, bool(task and task["files"]), schema_file, self.out,
                               self.log.with_suffix(".models.json"))
        with self.log.open("xb") as output, self.err.open("xb") as error, self.log.with_suffix(".input").open("w+b") as f:
            f.write(prompt.encode())
            f.seek(0)
            self.proc = subprocess.Popen(command_line, cwd=cwd, stdin=f, stdout=output,
                                         stderr=error, start_new_session=True, env=env)
        self.pos = 0

    def poll(self):
        done = self.proc.poll() is not None
        with self.log.open("rb") as f:
            f.seek(self.pos)
            for raw in f:
                if not raw.endswith(b"\n") and not done:
                    break
                self.pos += len(raw)
                self.last = time.monotonic()
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                typ = ev.get("type", "")
                if typ == "turn.completed":
                    usage = ev.get("usage") or {}
                    self.tokens += sum(usage.get(k, 0) for k in ("input_tokens", "output_tokens"))
                if typ.startswith("item."):
                    kind = ev.get("item", {}).get("type")
                    self.note = {"command_execution": "检查与测试", "file_change": "更新文件",
                                 "agent_message": "整理结果"}.get(kind, self.note)
        if not done:
            return None
        if self.proc.returncode or not self.out.is_file():
            raise RuntimeError(f"未获得有效回复，Codex 退出码 {self.proc.returncode}")
        return json.loads(self.out.read_text())

    def signal(self, sig):
        if self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, sig)
            except ProcessLookupError:
                pass

    def stop(self):
        self.signal(signal.SIGCONT)
        self.signal(signal.SIGTERM)
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.signal(signal.SIGKILL)
            self.proc.wait()
