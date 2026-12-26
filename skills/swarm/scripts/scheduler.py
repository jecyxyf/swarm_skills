"""Single coordinator loop for parallel tasks, feedback and delivery."""
import json
import time

from agent import Job, Workspace
from board import SKILL, FINISHED
from monitor import Monitor
import relay
import handbook
import reviews

DEMO = {
    "goal": "Rattle 项目 · 开发环境验收",
    "tasks": [
        {"id": "setup", "title": "核对工具链", "brief": "核对本机编译器和 Bazel 配置"},
        {"id": "docs", "title": "检查项目文档", "brief": "核对项目规则与官方技能链接"},
        {"id": "build", "title": "编译示例程序", "brief": "检查编译输出路径", "depends_on": ["setup"]},
        {"id": "smoke", "title": "运行与验收", "brief": "核对示例输出和交付物", "depends_on": ["build", "docs"]}
    ]
}


class DemoJob:
    """Time-based fixture; never starts Codex or touches the user's source tree."""
    def __init__(self, board, key, task, prompt, role, cwd):
        self.key, self.cwd, self.task = key, cwd, task
        self.review = task is None
        if self.review:
            self.checks = json.loads(prompt.splitlines()[-1])["review_items"]
        self.started = self.last = time.monotonic()
        self.tokens, self.note = 0, "准备演示"
        self.duration = 4 if self.review else {"setup": 6, "docs": 9, "build": 7, "smoke": 5}[task["id"]]

    def poll(self):
        self.last = time.monotonic()
        ratio = (self.last - self.started) / self.duration
        self.note = ("复核依据" if self.review else "检查文件") if ratio < .6 else "整理结果"
        if ratio < 1:
            return None
        if self.review:
            reject = self.key == "review-1-reviewer-2-1"
            items = []
            for check in self.checks:
                redo = reject and check["id"] == "task:smoke"
                items.append(dict(id=check["id"], status="revise" if redo else "pass",
                                  evidence="缺少独立文件验证" if redo else "演示依据齐全"))
            return dict(status="revise" if reject else "pass", items=items,
                        summary="请补充独立文件验证。" if reject else "演示检查通过。",
                        revise=["smoke"] if reject else [])
        tid = self.task["id"]
        summary = {"setup": "工具链路径检查完毕。", "docs": "两份技能和开发指南已核对。",
                   "build": "已核对 build.sh 输出目录。", "smoke": "程序输出 Hello, Rattle!"} [tid]
        if tid == "smoke" and self.task["attempt"] > 1:
            summary += " 已补充独立文件检查。"
        return {"status": "done", "summary": summary, "messages":
                [{"to": "smoke", "text": "请从 bin/program 验收。"}] if tid == "build" else []}

    def signal(self, sig):
        pass

    def stop(self):
        pass


class Scheduler:
    def __init__(self, board, data, cfg, dashboard):
        self.board, self.d, self.cfg, self.ui = board, data, cfg, dashboard
        self.tasks = {t["id"]: t for t in data["tasks"]}
        self.jobs = {}
        self.space = Workspace(board.path, data["tasks"], data["writes"])
        self.monitor = Monitor(cfg["scheduler"]["stall_timeout_seconds"])
        self.policy = cfg["scheduler"]
        self.judges = {j["id"]: j for j in data["reviewers"]}
        self.stop_requested = False
        self.recheck = set()
        self.recheck_review = False
        self.capacity = data["limit"]

    def post(self, sender, message, dest="all"):
        self.board.post(sender, message, dest)

    def finish(self, status, result):
        self.d.update(status=status, result=result, ended=time.time())
        self.post("coordinator", result)
        self.board.save(self.d)

    def context(self, task, dest):
        role = "worker" if task else "reviewer"
        recipients = {"all", dest} if task else {"all", dest, "reviewer"}
        messages = [e for e in self.board.read()["events"] if e["dest"] in recipients
                    and (task or e["sender"] not in self.judges)]
        brief = {"goal": self.d["goal"], "task": task, "tasks": self.d["tasks"],
                 "acceptance": self.d.get("acceptance", []), "risks": self.d.get("risks", []),
                 "approved_files": task["files"] if task and self.d["writes"] else [],
                 "previous_review": self.d["review"], "messages": messages[-25:]}
        if not task:
            brief.update(reviewer_id=dest, round=self.d["round"], review_items=self.d["review_items"])
        if self.d.get("likec4"):
            brief["likec4"] = "需核对源码和图册。独立审查提供 updated、unaffected 或 stale 及具体依据。"
            if task and task["files"]:
                brief["likec4_sync"] = str(handbook.ROOT / handbook.BOOK / "工具/sync.mjs")
        return (SKILL / "prompts" / (role + ".md")).read_text() + "\n" + json.dumps(brief, ensure_ascii=False)

    def launch(self, member):
        dest = member["id"]
        member["attempt"] += 1
        member["status"] = "running"
        task = self.tasks.get(dest)
        if task is None:
            key = f"review-{self.d['round']}-{dest}-{member['attempt']}"
            self.d["status"] = "reviewing"
            self.post("coordinator", f"开始第 {self.d['round']} 轮独立审查", dest)
        else:
            key = f"work-{dest}-{task['attempt']}"
            self.post("coordinator", task["title"], dest)
        cwd = self.space.make(key, task)
        role = member.get("role", self.cfg["workers"])
        cls = DemoJob if self.d["demo"] else Job
        extra = {"likec4": True} if self.d.get("likec4") and task is None else {}
        self.jobs[dest] = cls(self.board, key, task, self.context(task, dest), role, cwd, **extra)

    def fail_job(self, dest, job, error):
        task = job.task
        member = task or self.judges[dest]
        retries = task["failures"] if task else member["attempt"] - 1
        reason = str(error)[:600]
        self.post(dest, reason, "coordinator")
        if not self.d["demo"] and job.role["provider"] == "relay":
            try:
                relay.recheck(job.role, refresh=True)
            except (ValueError, OSError) as exc:
                member.update(status="failed", summary=reason)
                self.finish("failed", f"{dest} 调用失败，中转模型需重新确认。{exc}")
                return
        if retries >= self.policy["max_retries"]:
            member.update(status="failed", summary=reason)
            self.finish("failed", dest + " 达到重试上限。" + reason)
            return
        member.update(status="pending", summary=reason)
        if task:
            task["failures"] = retries + 1
            if self.policy["auto_scale"] and isinstance(error, TimeoutError):
                self.capacity = max(1, self.capacity // 2)
                self.post("coordinator", f"暂时将并发降至 {self.capacity}，成功后逐步恢复。")
        self.post("coordinator", f"重新分配，第 {retries + 1} 次重试", dest)

    def invalidate(self, ids):
        for item in self.tasks.values():
            if item["id"] in ids or ids.intersection(item["ancestors"]):
                if item["id"] in self.jobs:
                    self.recheck.add(item["id"])
                else:
                    item.update(status="pending", failures=0)
                if item["id"] not in ids:
                    self.space.patches.pop(item["id"], None)

    def accept(self, dest, job, result):
        task = job.task
        if not task:
            judge = self.judges[dest]
            judge.update(reviews.validate(self.d, result))
            self.post(dest, judge["summary"])
            return
        summary = result["summary"].strip()
        if not summary:
            raise ValueError("任务缺少结果说明")
        if result["status"] != "done":
            raise RuntimeError(summary)
        self.space.collect(task, job.cwd)
        task.update(status="done", summary=summary[:6000])
        self.capacity = min(self.d["limit"], self.capacity + 1)
        self.post(task["id"], summary)
        for msg in result.get("messages", [])[:10]:
            if msg["to"] in ("all", "reviewer") or msg["to"] in self.tasks or msg["to"] in self.judges:
                self.post(task["id"], msg["text"], msg["to"])
        if task["id"] in self.recheck:
            self.recheck.remove(task["id"])
            self.invalidate({task["id"]})

    def restart_review(self):
        for dest in self.judges:
            job = self.jobs.pop(dest, None)
            if job:
                job.stop()
                self.judges[dest]["status"] = "stopped"
                self.d["tokens"] += job.tokens
                self.space.release(job.cwd)
        self.d["round"] += 1
        self.d["status"] = "running"
        self.recheck_review = False
        reviews.reset(self.d)

    def review(self):
        rejected = [j for j in self.judges.values() if j["revise"]]
        if rejected:
            self.d["review"] = reviews.feedback(rejected)
            if self.d["round"] >= self.policy["max_review_rounds"]:
                self.finish("failed", "达到审查轮数上限，未应用补丁。" + self.d["review"])
                return
            for judge in rejected:
                for tid in judge["revise"]:
                    self.post(judge["id"], "返工要求 · " + reviews.feedback([judge]), tid)
            self.invalidate({tid for j in rejected for tid in j["revise"]})
            self.restart_review()
            return

        for judge in self.judges.values():
            if judge["status"] == "pending":
                self.launch(judge)
        if self.jobs:
            return
        if not reviews.unanimous(self.d):
            self.finish("failed", "未获全体审查员逐项一致通过，或图册结论不一致，未应用补丁。")
            return

        if self.d.get("likec4"):
            workspace = self.space.make(f"handbook-{self.d['round']}", None)
            try:
                handbook.validate(workspace, self.d["tasks"], self.d["reviewers"][0])
            finally:
                self.space.release(workspace)
            self.post("coordinator", "汇总工作树的 LikeC4 检查通过。")
        # Do not apply if a stop, pause or change arrived while the last votes were checked.
        with self.board.mailbox() as rows:
            if rows or self.stop_requested:
                return
            self.space.apply()
            self.d["review"] = reviews.feedback(self.judges.values())
            self.finish("passed", f"{len(self.judges)} 名审查员逐项一致通过。\n" + self.d["review"])

    def handle(self, action, payload):
        if action == "stop":
            self.stop_requested = True
        elif action == "open":
            self.ui.show()
        elif action == "pause" and not self.monitor.paused_at:
            self.before_pause = self.d["status"]
            self.monitor.pause(self.jobs.values())
            self.d.update(status="paused", paused_at=time.time())
            self.post("coordinator", "任务已暂停")
        elif action == "resume" and self.monitor.paused_at:
            delay = self.monitor.resume(self.jobs.values())
            self.d["suspended"] += delay
            self.d.update(status=self.before_pause, paused_at=None)
            self.post("coordinator", "恢复执行")
        elif action == "scale":
            self.d["limit"] = payload
            self.capacity = payload
            self.post("coordinator", f"并发上限调整为 {payload}，已启动任务继续运行。")
        elif action == "send":
            dest = payload["to"]
            self.post("coordinator", payload["text"], dest)
            if dest in self.tasks:
                self.invalidate({dest})
            if self.d["status"] == "reviewing" or (self.monitor.paused_at and self.before_pause == "reviewing"):
                self.recheck_review = True

    def tick(self):
        if self.recheck_review:
            self.restart_review()
        for dest, job in list(self.jobs.items()):
            try:
                result = job.poll()
                if result is None:
                    self.monitor.check(job)
                    continue
            except (ValueError, KeyError, RuntimeError, TimeoutError) as exc:
                job.stop()
                self.fail_job(dest, job, exc)
            else:
                del self.jobs[dest]
                try:
                    self.accept(dest, job, result)
                except (ValueError, TypeError, KeyError, AttributeError) as exc:
                    self.fail_job(dest, job, exc)
                except RuntimeError as exc:
                    if not job.task:
                        raise
                    self.fail_job(dest, job, exc)
            self.jobs.pop(dest, None)
            self.d["tokens"] += job.tokens
            self.space.release(job.cwd)
            if self.d["status"] in FINISHED:
                return
        if all(t["status"] == "done" for t in self.tasks.values()):
            self.review()
            return
        for task in self.tasks.values():
            if len(self.jobs) >= self.capacity:
                break
            if task["status"] == "pending" and all(self.tasks[k]["status"] == "done" for k in task["depends_on"]):
                self.launch(task)
        if not self.jobs:
            raise RuntimeError("任务依赖无法推进")

    def run(self):
        self.post("coordinator", "演示模式 · 模拟任务，不调用模型" if self.d["demo"] else "任务已拆分，等待执行")
        self.d["status"] = "running"
        try:
            while self.d["status"] not in FINISHED:
                # A following scale request must observe the new limit before
                # deciding whether it needs a fresh confirmation.
                with self.board.pending() as rows:
                    for action, payload in rows:
                        self.handle(action, payload)
                    if rows:
                        self.board.save(self.d)
                if self.stop_requested:
                    self.finish("stopped", "已停止，未应用未审查的修改。")
                    break
                if not self.monitor.paused_at:
                    self.tick()
                    self.d["active"] = {k: {"note": v.note, "elapsed": int(time.monotonic() - v.started)}
                                        for k, v in self.jobs.items()}
                self.board.save(self.d)
                if self.d["status"] not in FINISHED:
                    time.sleep(.35)
        finally:
            for job in self.jobs.values():
                job.stop()
            for path in list(self.space.paths):
                self.space.release(path)
            self.d["active"] = {}
            for task in [*self.tasks.values(), *self.judges.values()]:
                if task["status"] == "running":
                    task["status"] = "stopped"
            self.board.save(self.d)
