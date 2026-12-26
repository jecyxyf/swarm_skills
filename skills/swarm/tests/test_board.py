"""Run with python3 -B -m unittest discover -s .agents/skills/swarm/tests."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SKILL = Path(__file__).resolve().parents[1]
# Git may live outside /bin and /usr/bin, e.g. a user install or Homebrew.
GIT_PATH = os.pathsep.join((os.defpath, str(Path(shutil.which("git") or "/usr/bin/git").parent)))


def candidate(model, family, speed, intelligence, latest=True):
    return dict(model=model, family=family, speed=speed, intelligence=intelligence,
                latest=latest, evidence="测试目录和对比样本")


class CliCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.skill = self.root / ".agents/skills/swarm"
        shutil.copytree(SKILL, self.skill, ignore=shutil.ignore_patterns(".state", "__pycache__", "config.local.json"))
        self.cli = [sys.executable, "-B", str(self.skill / "scripts/swarm.py")]
        self.state = self.skill / ".state"
        # Deliberately hide Codex, git, node and the user's configuration.
        self.env = dict(PATH="/nonexistent", HOME=str(self.root), LANG="C.UTF-8")

    def call(self, *args, code=0):
        p = subprocess.run([*self.cli, *args], env=self.env, capture_output=True,
                           text=True, timeout=10)
        self.assertEqual(p.returncode, code, p.stderr)
        return p.stdout

    def launch(self, *args):
        args = args or ("live", "--goal", "不依赖平台")
        p = subprocess.Popen([*self.cli, *args, "--no-browser"],
                             env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.stderr.close)
        self.addCleanup(self.stop, p)
        address = p.stderr.readline().split()[-1]
        self.assertIn("127.0.0.1:", address)
        self.url, self.key = address.split("#")
        return p, self.state / (self.state / "latest").read_text()

    def wait_for(self, condition):
        for _ in range(30):
            state = json.loads(self.call("status"))
            if condition(state):
                return state
            time.sleep(.04)
        self.fail("未达到预期状态")

    def exited(self, p, code, run):
        stdout, stderr = p.communicate(timeout=8)
        self.assertEqual(p.returncode, code, stderr)
        self.assertFalse((self.state / "latest").exists())
        self.call("status", code=2)
        result = json.loads(stdout)
        self.assertEqual(result["id"], run.name)
        if result["artifacts"] is None:
            self.assertFalse(run.exists())
        else:
            self.assertEqual(result["artifacts"], str(run / "results"))
            self.assertEqual(list(run.iterdir()), [run / "results"])
        return result

    @staticmethod
    def stop(p):
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=5)


class BoardTest(CliCase):
    def external(self):
        plan = dict(goal="外部验收", tasks=[dict(id="build", title="构建", brief="核对产物", files=["app.py"])],
                    candidates=[candidate("worker", "a", 1, 3), candidate("judge", "b", 2, 1),
                                candidate("peer", "c", 3, 2)], acceptance=["产物可用"])
        path = self.root / "plan.json"
        path.write_text(json.dumps(plan))
        p, run = self.launch("live", "--plan", str(path))
        self.call("update", "extra", "done", "未知任务", "--model", "worker", code=2)
        self.call("update", "build", "done", "换模型", "--model", "judge", code=2)
        self.call("update", "build", "done", "已构建", "--model", "worker")
        state = self.wait_for(lambda s: s["status"] == "reviewing")
        self.items = [dict(id=item["id"], status="pass", evidence=item["label"]) for item in state["review_items"]]
        return p, run

    def vote(self, n, round_no, *, model=None, reject=False, code=0):
        path = self.root / "report.json"
        items = [dict(i) for i in self.items]
        if reject:
            items[1]["status"] = "revise"
        path.write_text(json.dumps(dict(status="revise" if reject else "pass", summary="逐项核实",
                                        items=items, revise=["build"] if reject else [])))
        self.call("review", f"reviewer-{n}", "--round", str(round_no), "--report", str(path),
                  "--model", model or ("judge" if n == 1 else "peer"), code=code)

    def test_external_requires_every_vote_on_current_work(self):
        p, run = self.external()
        self.vote(1, 1, model="peer", code=2)
        self.vote(1, 1)
        self.vote(1, 1, code=2)
        self.vote(2, 1, reject=True)
        state = self.wait_for(lambda s: s["round"] == 2)
        self.assertEqual(state["tasks"][0]["status"], "pending")
        self.assertTrue(all(not j["votes"] for j in state["reviewers"]))
        self.call("update", "build", "done", "已修正", "--model", "worker")
        self.wait_for(lambda s: s["status"] == "reviewing")
        self.vote(1, 1, code=2)
        self.vote(2, 2)
        self.call("finish", "还缺一人")
        self.assertEqual(self.exited(p, 1, run)["status"], "failed")

    def test_external_unanimous_with_no_codex(self):
        p, run = self.external()
        self.vote(1, 1)
        self.call("update", "build", "done", "有新改动", "--model", "worker")
        self.wait_for(lambda s: s["round"] == 2)
        self.vote(2, 1, code=2)
        self.vote(2, 2)
        self.vote(1, 2)
        self.call("finish", "交付")
        result = self.exited(p, 0, run)
        self.assertEqual(result["status"], "passed")
        self.assertEqual([len(j["votes"]) for j in result["reviewers"]], [3, 3])

    def test_config_is_opt_in_and_never_overwritten(self):
        path = self.skill / "config.local.json"
        self.assertIn("默认临时输入", self.call("config"))
        self.assertFalse(path.exists())
        self.call("models", code=2)
        self.assertFalse(path.exists())
        self.call("config", "--init")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.read_bytes(), (self.skill / "config.example.json").read_bytes())
        config = dict(base_url="https://relay.example.test", api_key="test-only")
        path.write_text(json.dumps(config))
        self.call("config", "--init", code=2)
        self.assertEqual(json.loads(path.read_text()), config)
        self.assertNotIn("test-only", self.call("config"))

    def test_concurrent_clients(self):
        p, run = self.launch()
        self.call("cleanup", code=2)
        self.call("update", "bad/id", "running", "invalid", code=2)
        self.call("pause", code=2)
        self.call("update", "docs", "running", "检查", "--model", "local")
        self.call("update", "build", "running", "开始检查")
        self.call("send", "docs", "请注意输出目录", "--from", "build")
        self.call("update", "build", "done", "检查完成")
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: self.call("send", "all", str(i)), range(20)))
        self.call("update", "docs", "done", "完成")
        status = self.wait_for(lambda s: len(s["tasks"]) == 2 and
                               all(t["status"] == "done" for t in s["tasks"]))
        self.assertEqual(status["tasks"][0]["model"], "local")
        events = [json.loads(line) for line in (run / "board.jsonl").read_text().splitlines()]
        self.assertEqual([e["id"] for e in events], list(range(1, len(events) + 1)))
        self.assertCountEqual([e["body"] for e in events if e["body"].isdigit()],
                              list(map(str, range(20))))
        self.assertTrue(any(e["sender"] == "build" and e["dest"] == "docs" for e in events))
        self.assertFalse(list(run.glob("*.db*")))
        self.assertFalse((run / "commands.json").exists())
        self.call("finish", "已交付")
        result = self.exited(p, 0, run)
        self.assertEqual(result["status"], "reported")
        self.assertIn("未进行开发验收", result["result"])

    def test_delta_and_replay(self):
        p, run = self.launch()
        with self.assertRaises(HTTPError) as err:
            urlopen(self.url + "state", timeout=3)
        self.assertEqual(err.exception.code, 403)

        def read(since=0, updated=0):
            headers = {"X-Swarm": self.key, "X-Swarm-Updated": str(updated)}
            with urlopen(Request(self.url + "state?since=" + str(since), headers=headers),
                         timeout=3) as response:
                return json.load(response)

        self.call("update", "build", "running", "检查")
        self.call("update", "build", "done", "结束")
        self.call("finish", "完成")
        # The server stays up briefly for the final paint.
        for _ in range(30):
            state = read()
            if state["status"] == "reported":
                break
            time.sleep(.03)
        self.assertEqual(state["status"], "reported")
        self.assertNotIn("pid", state)
        self.assertEqual(state["events"][1]["states"]["build"], "running")
        self.assertEqual(read(2)["events"], state["events"][2:])
        self.assertEqual(read(4, state["updated"]), {"unchanged": True})
        self.exited(p, 0, run)

    def test_recovery_only_removes_unused_profiles(self):
        p, run = self.launch()
        profile = run / "browser-12345678"
        profile.mkdir()
        (profile / ".swarm-profile").write_text(run.name)
        unrelated = run / "browser-abcdefgh"
        unrelated.mkdir()
        link = run / "browser-99999999"
        link.symlink_to(unrelated, target_is_directory=True)
        patch = run / "results/keep.patch"
        patch.write_text("keep")
        p.send_signal(signal.SIGKILL)
        p.wait(timeout=3)
        self.assertEqual(json.loads(self.call("status"))["status"], "stopped")
        owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)",
                                  "--user-data-dir=" + str(profile)])
        self.addCleanup(self.stop, owner)
        self.call("cleanup")
        self.assertTrue(profile.is_dir())
        self.stop(owner)
        self.launch()
        self.assertFalse(profile.exists())
        self.assertTrue(link.is_symlink())
        self.assertTrue(unrelated.is_dir())
        self.assertEqual(patch.read_text(), "keep")
        self.assertFalse((run / "state.json").exists())
        self.assertFalse((run / "board.jsonl").exists())

    def test_incomplete_work_cannot_pass(self):
        p, run = self.launch()
        self.call("update", "build", "blocked", "缺少依赖")
        self.call("finish", "结束")
        self.assertEqual(self.exited(p, 1, run)["status"], "failed")

    def test_startup_failure_cleans_partial_run(self):
        config = self.skill / "config.json"
        cfg = json.loads(config.read_text())
        cfg["dashboard"]["host"] = "invalid"
        config.write_text(json.dumps(cfg))
        result = json.loads(self.call("live", "--goal", "启动失败", "--no-browser", code=1))
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(result["artifacts"])
        self.assertEqual(list(self.state.iterdir()), [self.state / "lock"])

    def test_only_applied_patch_is_removed(self):
        with patch.object(sys, "path", [str(SKILL / "scripts"), *sys.path]):
            import agent
        with patch.object(agent, "ROOT", self.root), patch.dict(
                os.environ, {**self.env, "PATH": GIT_PATH}, clear=True):
            agent.git(self.root, "init", "-q")
            target = self.root / "demo.txt"
            target.write_text("old\n")
            agent.git(self.root, "add", "demo.txt")
            agent.git(self.root, "-c", "user.name=Tester", "-c", "user.email=test@example.org",
                      "commit", "-qm", "seed")
            task = dict(id="code", files=["demo.txt"], ancestors=[])
            run = self.state / "20260101-000000-123456"
            results = run / "results"
            results.mkdir(parents=True)
            other = results / "other.patch"
            other.write_text("keep")
            space = agent.Workspace(run, [task], True)
            tree = space.make("code", task)
            (tree / "demo.txt").write_text("new\n")
            space.collect(task, tree)
            space.release(tree)
            saved = results / "code.patch"
            target.write_text("local edit\n")
            with self.assertRaises(ValueError):
                space.apply()
            self.assertEqual(target.read_text(), "local edit\n")
            self.assertEqual(saved.read_bytes(), space.patches["code"])
            target.write_text("old\n")
            space.apply()
            self.assertEqual(target.read_text(), "new\n")
            self.assertFalse(saved.exists())
            self.assertEqual(other.read_text(), "keep")

    def test_stop_keeps_deliverables_only(self):
        p, run = self.launch()
        files = {"build.patch": "unapplied", "work-build-1.json": "report"}
        for name, text in files.items():
            (run / "results" / name).write_text(text)
        for name in ["worker.json", "reviewer.json", "logs/work-build-1.input",
                     "logs/work-build-1.jsonl", "logs/review-1-1.stderr", ".swarm-tmp-test"]:
            (run / name).write_text("private")
        self.call("stop")
        self.assertEqual(self.exited(p, 130, run)["status"], "stopped")
        self.call("cleanup")
        for name, text in files.items():
            self.assertEqual((run / "results" / name).read_text(), text)

    def test_pause_preserves_state_until_stop(self):
        self.env["PATH"] = GIT_PATH
        subprocess.run(["git", "init", "-q", str(self.root)], env=self.env, check=True)
        p, run = self.launch("demo", "--workers", "2")
        self.call("pause")
        self.wait_for(lambda s: s["status"] == "paused")
        self.call("cleanup", code=2)
        self.assertTrue((run / "state.json").is_file())
        self.assertTrue((run / "board.jsonl").is_file())
        self.call("resume")
        self.wait_for(lambda s: s["status"] == "running")
        self.call("stop")
        self.exited(p, 130, run)

    def test_next_launch_recovers_crash_without_touching_history(self):
        p, run = self.launch()
        p.kill()
        p.wait(timeout=3)
        (run / "commands.json").write_text("incomplete")
        (run / "state.json").write_text("incomplete")
        old = self.state / "20250101-000000-000000"
        old.mkdir()
        (old / "swarm.db").write_text("legacy")
        external = self.root / "outside"
        external.mkdir()
        (external / "untouched.jsonl").write_text("safe")
        (self.state / "20250102-000000-000000").symlink_to(external)
        p, second = self.launch()
        self.assertFalse(run.exists())
        self.assertEqual((old / "swarm.db").read_text(), "legacy")
        self.assertEqual((external / "untouched.jsonl").read_text(), "safe")
        p.terminate()
        self.exited(p, 130, second)


class ApprovalTest(CliCase):
    def setUp(self):
        super().setUp()
        self.env["PATH"] = str(self.root) + os.pathsep + GIT_PATH
        self.env["CODEX_HOME"] = str(self.root)
        self.calls = self.root / "calls"
        self.pending = self.state / "pending-approval"
        self.plan = {
            "goal": "核对项目说明",
            "acceptance": ["给出具体行号", "列出差异"],
            "risks": "可能遗漏外部依赖",
            "candidates": [candidate("solver", "alpha", 2, 4), candidate("judge", "beta", 3, 1),
                           candidate("other", "alpha", 1, 5), candidate("peer", "gamma", 4, 2)],
            "tasks": [
                dict(id="docs", title="说明", brief="核对文档和脚本"),
                dict(id="verify", title="复核", brief="比对脚本", depends_on=["docs"]),
            ],
        }
        self.path = self.root / "plan.json"
        self.plan_args = ("--plan", str(self.path))
        self.save_plan()
        # A local stand-in records exactly what the worker and reviewer received.
        self.save_catalog()
        stub = self.root / "codex"
        stub.write_text("#!" + sys.executable + "\n" + r'''
import json, os, sys, time
from pathlib import Path
home = Path(os.environ["HOME"])
assert "SWARM_RELAY_BASE_URL" not in os.environ
request = json.loads(sys.stdin.read().splitlines()[-1])
model = sys.argv[sys.argv.index("--model") + 1]
if "SWARM_RELAY_API_KEY" in os.environ:
    config = next(a for a in sys.argv if a.startswith("model_catalog_json="))
    path = Path(json.loads(config.split("=", 1)[1]))
    spec, = json.loads(path.read_text())["models"]
    assert spec["slug"] == model
    assert spec["default_reasoning_level"] == sys.argv[sys.argv.index("--effort") + 1]
    assert [tier["id"] for tier in spec["service_tiers"]] == (["priority"] if "--service-tier" in sys.argv else [])
with (home / "flags").open("a") as f:
    print(json.dumps([sys.argv[1:], "SWARM_RELAY_API_KEY" in os.environ]), file=f)
with (home / "calls").open("a") as f:
    print(json.dumps([model, request["acceptance"], request["risks"]]), file=f)
if (home / "wait").exists():
    time.sleep(20)
if request["task"] is None:
    assert sys.argv[sys.argv.index("--sandbox") + 1] == "read-only"
    assert not any(m["sender"].startswith("reviewer-") for m in request["messages"])
    assert "items" in json.loads(Path(sys.argv[sys.argv.index("--output-schema") + 1]).read_text())["required"]
    items = [dict(id=item["id"], status="pass", evidence="已核对 " + item["label"])
             for item in request["review_items"]]
    result = dict(status="pass", summary="审查通过", revise=[], items=items)
    scenario = home / ("behavior-" + model)
    mode = scenario.read_text() if scenario.exists() else ""
    if mode == "slow":
        time.sleep(20)
    if mode in ("wait", "wait-reject"):
        while scenario.exists():
            time.sleep(.02)
        if mode == "wait-reject":
            mode = "reject"
    if mode == "omit":
        items.pop()
    if mode == "retry":
        scenario.unlink()
        items[0]["evidence"] = " "
    if mode == "duplicate":
        items.append(items[0])
    if mode == "inconsistent":
        items[0]["status"] = "revise"
    if mode == "reject" or mode == "once" and request["round"] == 1:
        items[0].update(status="revise", evidence="补充回归测试")
        result.update(status="revise", summary="退回", revise=[request["tasks"][0]["id"]])
    if "likec4" in request:
        schema = Path(sys.argv[sys.argv.index("--output-schema") + 1])
        assert "likec4" in json.loads(schema.read_text())["required"]
        if (home / "verdict").exists():
            result["likec4"] = (home / "verdict").read_text()
        if mode == "unaffected":
            result["likec4"] = "unaffected"
else:
    if request["approved_files"]:
        target = Path(request["approved_files"][0])
        target.write_text('{"summary":"同步"}' if target.name == "project.json" else "approved")
    result = dict(status="done", summary="有依据", messages=[])
Path(sys.argv[sys.argv.index("--output-last-message") + 1]).write_text(json.dumps(result))
''')
        stub.chmod(0o700)
        self.git("init", "-q")
        (self.root / "docs.md").write_text("before")
        self.git("add", "docs.md")
        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.org",
                 "commit", "-qm", "seed")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], env=self.env,
                       check=True, capture_output=True)

    def save_plan(self):
        self.path.write_text(json.dumps(self.plan))

    def save_catalog(self):
        cache = {"models": [dict(slug=row["model"], supported_reasoning_levels=[
            {"effort": e} for e in ["low", "high", "xhigh"]],
            additional_speed_tiers=["fast", "ultrafast"]) for row in self.plan["candidates"]]}
        (self.root / "models_cache.json").write_text(json.dumps(cache))

    def number(self, text):
        match = re.search(r"方案编号 ([0-9a-f]{16})", text)
        self.assertIsNotNone(match, text)
        return match[1]

    def check(self, *args):
        return self.number(self.call("check", *self.plan_args, *args))

    def start_review(self, *args, retries=0, rounds=3, timeout=5):
        config = self.skill / "config.json"
        settings = json.loads(config.read_text())
        settings["scheduler"].update(max_review_rounds=rounds, max_retries=retries, stall_timeout_seconds=timeout)
        config.write_text(json.dumps(settings))
        self.plan["tasks"][0]["files"] = ["docs.md"]
        self.save_plan()
        return self.launch("start", *self.plan_args, *args, "--plan-id", self.check(*args),
                           "--confirm", "执行", "--approve-writes")

    def test_need_two_distinct_stronger_models_and_bound_roster(self):
        for args in [("--reviewers", "1"), ("--reviewers", "3"),
                     ("--reviewer-model", "judge", "--reviewer-model", "judge"),
                     ("--worker-model", "judge")]:
            self.call("check", *self.plan_args, *args, code=2)
        self.plan["tasks"][0]["model"] = "solver"
        self.plan["candidates"][-1]["intelligence"] = 4
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        self.plan["candidates"][-1]["intelligence"] = 5
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        self.plan["candidates"].append(candidate("senior", "epsilon", 6, 1))
        self.save_plan()
        self.save_catalog()
        number = self.check()
        self.plan["candidates"][-1]["intelligence"] = 3
        self.save_plan()
        self.call("start", *self.plan_args, "--plan-id", number, "--confirm", "执行", code=2)
        self.assertFalse(self.calls.exists())

    def test_reviewer_identity_across_providers_cannot_count_twice(self):
        args = self.relay_fixture()
        self.plan["candidates"].pop()
        self.plan["candidates"].append(candidate("review", "gamma", 3, 1))
        self.save_catalog()
        self.save_plan()
        self.call("check", *self.plan_args, *args, code=2)
        self.assertFalse(self.calls.exists())

    def test_three_parallel_reviews_no_early_application(self):
        self.plan["candidates"].append(candidate("third", "zeta", 2, 3))
        self.save_catalog()
        hold = self.root / "behavior-third"
        hold.write_text("wait")
        p, run = self.start_review("--reviewers", "3", "--reviewer-model", "third")
        state = self.wait_for(lambda s: sum(j["status"] == "done" for j in s["reviewers"]) == 2)
        self.assertEqual(state["status"], "reviewing")
        self.assertEqual(state["reviewers"][0]["status"], "running")
        self.assertEqual((self.root / "docs.md").read_text(), "before")
        hold.unlink()
        result = self.exited(p, 0, run)
        self.assertEqual(result["status"], "passed")
        self.assertEqual((self.root / "docs.md").read_text(), "approved")
        self.assertEqual(len(result["reviewers"]), 3)
        for judge in result["reviewers"]:
            self.assertEqual(set(judge["votes"]), {"task:docs", "task:verify", "file:docs.md",
                                                   "acceptance:1", "acceptance:2"})

    def test_single_veto_forces_every_reviewer_back(self):
        (self.root / "behavior-peer").write_text("once")
        p, run = self.start_review()
        result = self.exited(p, 0, run)
        self.assertEqual(result["round"], 2)
        self.assertEqual(result["status"], "passed")
        models = [json.loads(x)[0] for x in self.calls.read_text().splitlines()]
        self.assertCountEqual(models, ["solver", "solver", "judge", "peer"] * 2)
        self.assertEqual(len(list((run / "results").glob("review-2-*.json"))), 2)

    def test_two_passes_cannot_override_third_veto(self):
        self.plan["candidates"].append(candidate("third", "zeta", 2, 3))
        self.save_catalog()
        hold = self.root / "behavior-third"
        hold.write_text("wait-reject")
        p, run = self.start_review("--reviewers", "3", rounds=1)
        self.wait_for(lambda s: sum(j["status"] == "done" for j in s["reviewers"]) == 2)
        hold.unlink()
        result = self.exited(p, 1, run)
        self.assertEqual(result["status"], "failed")
        self.assertEqual((self.root / "docs.md").read_text(), "before")
        self.assertEqual(len([j for j in result["reviewers"] if j["status"] == "done"]), 2)

    def test_only_invalid_ballot_is_retried_before_unanimity(self):
        (self.root / "behavior-peer").write_text("retry")
        p, run = self.start_review(retries=1)
        result = self.exited(p, 0, run)
        self.assertEqual(result["status"], "passed")
        self.assertEqual([j["attempt"] for j in result["reviewers"]], [1, 2])
        self.assertEqual(result["round"], 1)
        self.assertTrue(all(v["evidence"].strip() for j in result["reviewers"] for v in j["votes"].values()))

    def test_missing_duplicate_contradictory_or_timed_out_votes_block_delivery(self):
        for mode in ("omit", "duplicate", "inconsistent", "slow", "reject"):
            with self.subTest(mode=mode):
                (self.root / "behavior-peer").write_text(mode)
                p, run = self.start_review(rounds=1, timeout=1)
                result = self.exited(p, 1, run)
                self.assertEqual(result["status"], "failed")
                self.assertEqual((self.root / "docs.md").read_text(), "before")
                self.assertTrue((run / "results/docs.patch").is_file())
                self.assertIn({"omit": "漏审", "duplicate": "重复", "inconsistent": "不一致",
                               "slow": "未收到进程事件", "reject": "达到审查轮数上限"}[mode], result["result"])

    def test_message_during_review_invalidates_all_prior_votes(self):
        hold = self.root / "behavior-peer"
        hold.write_text("wait")
        p, run = self.start_review()
        self.wait_for(lambda s: s["reviewers"][0]["status"] == "done")
        self.call("send", "reviewer", "补充验证")
        self.wait_for(lambda s: s["round"] == 2 and s["reviewers"][0]["status"] == "done")
        self.assertEqual((self.root / "docs.md").read_text(), "before")
        hold.unlink()
        result = self.exited(p, 0, run)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["round"], 2)

    def test_ranked_tasks_and_independent_planning_are_actually_dispatched(self):
        self.plan["tasks"] = [
            dict(id="design", kind="planning", title="规划", brief="制定接口"),
            dict(id="docs", kind="simple", title="说明", brief="整理用法", depends_on=["design"]),
            dict(id="code", kind="complex", title="实现", brief="核对算法", depends_on=["docs"]),
            dict(id="audit", kind="review", title="复核", brief="检查边界", depends_on=["code"]),
        ]
        self.plan["candidates"].append(candidate("planner", "delta", 3, 3))
        self.save_plan()
        self.save_catalog()
        preview = self.call("check", *self.plan_args)
        for task, model in [("design", "planner"), ("docs", "other"), ("code", "solver"), ("audit", "planner")]:
            row = next(line for line in preview.splitlines() if "@" + task in line)
            self.assertIn(f"{model} | xhigh | fast", row)
        self.assertIn("速度优先，智能次之", preview)
        self.assertIn("智能优先，速度次之", preview)
        self.assertIn("测试目录和对比样本", preview)
        self.assertFalse(self.calls.exists())
        p, run = self.launch("start", *self.plan_args, "--plan-id", self.number(preview), "--confirm", "执行")
        self.assertEqual(self.exited(p, 0, run)["status"], "passed")
        models = [json.loads(x)[0] for x in self.calls.read_text().splitlines()]
        self.assertEqual(models[:4], ["planner", "other", "solver", "planner"])
        self.assertCountEqual(models[4:], ["judge", "peer"])
        for line in (self.root / "flags").read_text().splitlines():
            argv, key = json.loads(line)
            self.assertFalse(key)
            self.assertEqual(argv[argv.index("--effort") + 1], "xhigh")
            self.assertEqual(argv[argv.index("--service-tier") + 1], "fast")

    def test_latest_available_only_and_confirmed_selection_cannot_drift(self):
        self.plan["tasks"][0]["kind"] = "simple"
        self.plan["candidates"][2]["latest"] = False
        self.plan["candidates"].append(candidate("unavailable", "extra", 1, 1))
        self.save_plan()
        preview = self.call("check", *self.plan_args)
        self.assertNotIn("other", preview)
        self.assertNotIn("unavailable", preview)
        self.assertIn("solver | xhigh | fast", preview)
        start = ("start", *self.plan_args, "--plan-id", self.number(preview), "--confirm", "执行")
        self.plan["tasks"][0]["kind"] = "complex"
        self.save_plan()
        self.call(*start, code=2)
        self.plan["tasks"][0]["kind"] = "simple"
        self.save_plan()
        cache = self.root / "models_cache.json"
        data = json.loads(cache.read_text())
        data["models"][0]["additional_speed_tiers"] = []
        cache.write_text(json.dumps(data))
        self.call(*start, code=2)
        self.assertFalse(self.calls.exists())
        self.assertIn("未声明 Fast", self.call("check", *self.plan_args))

    def test_ties_use_secondary_rank_and_reviewer_must_be_strongest_outside(self):
        self.plan["tasks"][0]["kind"] = "simple"
        self.plan["candidates"] = [
            candidate("a", "alpha", 1, 3), candidate("b", "beta", 1, 2),
            candidate("c", "gamma", 3, 1), candidate("d", "delta", 2, 1)]
        self.save_catalog()
        self.save_plan()
        preview = self.call("check", *self.plan_args)
        for role, model in [("@docs", "b"), ("@verify", "b"), ("@reviewer-1", "d"), ("@reviewer-2", "c")]:
            row = next(line for line in preview.splitlines() if role in line)
            self.assertIn(f"| {model} | xhigh | fast", row)
        self.call("check", *self.plan_args, "--reviewer-model", "a", code=2)

    def test_reserve_independent_family_without_overriding_explicit_assignment(self):
        self.plan["tasks"][0]["kind"] = "simple"
        self.plan["candidates"] = [candidate("swift", "alpha", 1, 2), candidate("deep", "beta", 2, 1),
                                   candidate("inspector", "gamma", 3, 1)]
        self.save_catalog()
        self.save_plan()
        preview = self.call("check", *self.plan_args)
        self.assertEqual(preview.count("| swift | xhigh | fast"), 2)
        self.assertIn("| deep | xhigh | fast", preview)
        self.assertIn("为独立审查预留", preview)
        self.plan["tasks"][0]["model"] = "swift"
        self.plan["tasks"][1]["model"] = "deep"
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        self.assertFalse(self.calls.exists())

    def test_no_self_review_or_unsubstantiated_ranking(self):
        self.call("check", *self.plan_args, "--worker-model", "solver", "--reviewer-model", "other", code=2)
        judge = self.plan["candidates"][1]
        judge["family"] = " ALPHA "
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        judge["family"] = "beta"
        for field, bad in [("evidence", " "), ("speed", 0), ("intelligence", True), ("latest", "yes")]:
            old = judge[field]
            judge[field] = bad
            self.save_plan()
            self.call("check", *self.plan_args, code=2)
            judge[field] = old
        self.plan["candidates"].append(candidate("relay:solver", "other", 1, 1))
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        self.assertFalse(self.calls.exists())

    def test_catalog_and_direct_relay_selection_have_auto_fast(self):
        self.relay_fixture()
        before = self.call("models", "--local", "--json")
        self.assertFalse((self.root / "fetches").exists())
        self.assertEqual({m["service_tier"] for m in json.loads(before)["models"]}, {"fast"})
        self.plan["tasks"][0]["kind"] = "simple"
        self.plan["tasks"][1].pop("model")
        self.save_plan()
        preview = self.call("check", *self.plan_args)
        self.assertIn("reader | high | default", preview)
        self.assertIn("writer | xhigh | default", preview)
        self.assertIn("review | xhigh | fast", preview)
        self.assertIn("未声明 xhigh", preview)
        self.assertIn("未声明 Fast", preview)
        self.assertNotIn("本机 Codex", preview)
        self.assertEqual(len((self.root / "fetches").read_text().splitlines()), 2)

    def test_preview_and_one_use_readonly_confirmation(self):
        overrides = ("--worker-model", "other", "--worker-reasoning", "low",
                     "--reviewer-service-tier", "default")
        preview = self.call("check", *self.plan_args, *overrides)
        number = self.number(preview)
        for text in ["核对项目说明", "并发上限 2", "首批 1", "other | low", "独立审查员",
                     "judge | xhigh | default", "只读", "核对文档和脚本",
                     "比对脚本 | docs", "给出具体行号", "可能遗漏外部依赖", "执行"]:
            self.assertIn(text, preview)
        self.assertNotIn("solver | xhigh", preview)
        self.assertRegex(self.pending.read_text(), r"^[a-f0-9]{64}$")
        start = ("start", *self.plan_args, *overrides, "--no-browser")
        self.call(*start, code=2)
        self.call(*start, "--approve-writes", code=2)
        self.call(*start, "--plan-id", number, "--confirm", "同意", code=2)
        self.call(*start, "--plan-id", "incorrect", "--confirm", "执行", code=2)
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.state / "latest").exists())
        confirmed = (*start, "--plan-id", number, "--confirm", "执行")
        p, run = self.launch(*confirmed)
        self.assertEqual(self.exited(p, 0, run)["status"], "passed")
        self.assertFalse(self.pending.exists())
        self.call(*confirmed, code=2)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual([c[0] for c in calls[:2]], ["other", "other"])
        self.assertCountEqual([c[0] for c in calls[2:]], ["judge", "peer"])
        for _, acceptance, risks in calls:
            self.assertEqual(acceptance, self.plan["acceptance"])
            self.assertEqual(risks, [self.plan["risks"]])

    def test_confirmation_is_bound_to_scope_and_effective_settings(self):
        first = self.check()
        current = self.check()
        start = ("start", *self.plan_args, "--no-browser", "--confirm", "执行", "--approve-writes")
        self.call(*start, "--plan-id", first, code=2)
        start = (*start, "--plan-id", current)
        for flag, value in [("--workers", "1"), ("--worker-model", "other"),
                            ("--reviewer-model", "other"), ("--worker-service-tier", "default"),
                            ("--reviewer-reasoning", "low")]:
            self.call(*start, flag, value, code=2)
        for obj, key, value in [(self.plan, "goal", "新目标"), (self.plan, "risks", "其他风险"),
                                (self.plan, "acceptance", "省略验收"),
                                (self.plan["tasks"][1], "depends_on", []),
                                (self.plan["tasks"][0], "files", ["docs.md"]),
                                (self.plan["tasks"][0], "brief", "修改任务")]:
            old = obj.get(key)
            obj[key] = value
            self.save_plan()
            self.call(*start, code=2)
            if old is None:
                del obj[key]
            else:
                obj[key] = old
        self.save_plan()
        self.git("switch", "-qc", "different")
        self.call(*start, code=2)
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.state / "latest").exists())
        self.check()
        self.call("cleanup")
        self.assertFalse(self.pending.exists())

    def test_write_requires_both_confirmations(self):
        self.plan["tasks"][0]["files"] = ["docs.md"]
        self.save_plan()
        preview = self.call("check", *self.plan_args)
        self.assertIn("docs.md", preview)
        start = ("start", *self.plan_args, "--plan-id", self.number(preview))
        self.call(*start, "--approve-writes", code=2)
        self.call(*start, "--confirm", "执行", code=2)
        self.assertFalse(self.calls.exists())
        p, run = self.launch(*start, "--approve-writes", "--confirm", "执行")
        self.assertEqual(self.exited(p, 0, run)["status"], "passed")
        self.assertEqual((self.root / "docs.md").read_text(), "approved")

    def test_likec4_gates_the_actual_combined_worktree(self):
        book = self.root / "docs/architecture/project.json"
        book.parent.mkdir(parents=True)
        book.write_text("{}")
        check = self.skill.parent / "likec4/scripts/check.py"
        check.parent.mkdir(parents=True)
        self.plan["tasks"][0]["files"] = ["docs.md"]
        self.save_plan()
        self.call("check", *self.plan_args, code=2)
        check.write_text("""
import sys
from pathlib import Path
workspace = Path(sys.argv[sys.argv.index('--workspace') + 1])
assert (workspace / 'docs.md').read_text() == 'approved'
assert Path('docs.md').read_text() == 'before'
if Path('fail-check').exists():
    sys.exit('图册不一致')
assert '同步' in (workspace / 'docs/architecture/project.json').read_text()
""")
        self.call("check", *self.plan_args, code=2)
        self.git("add", "docs/architecture")
        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit", "-qm", "handbook")

        def review(code):
            preview = self.call("check", *self.plan_args)
            self.assertIn("LikeC4", preview)
            p, run = self.launch("start", *self.plan_args, "--plan-id", self.number(preview),
                                 "--approve-writes", "--confirm", "执行")
            result = self.exited(p, code, run)
            if code:
                self.assertEqual((self.root / "docs.md").read_text(), "before")
                self.assertEqual(book.read_text(), "{}")
            return result["result"]

        self.assertIn("未确认 LikeC4", review(1))
        verdict = self.root / "verdict"
        verdict.write_text("updated")
        dissent = self.root / "behavior-peer"
        dissent.write_text("unaffected")
        self.assertIn("图册结论不一致", review(1))
        dissent.unlink()
        self.assertIn("未找到", review(1))
        verdict.write_text("unaffected")
        failure = self.root / "fail-check"
        failure.touch()
        self.assertIn("图册不一致", review(1))
        failure.unlink()
        verdict.write_text("updated")
        self.plan["tasks"][1]["files"] = ["docs/architecture/project.json"]
        self.save_plan()
        review(0)
        self.assertEqual((self.root / "docs.md").read_text(), "approved")
        self.assertEqual(json.loads(book.read_text()), {"summary": "同步"})

    def test_scale_requires_fresh_confirmation_including_web_requests(self):
        (self.root / "wait").touch()
        p, run = self.launch("start", *self.plan_args, "--plan-id", self.check(), "--confirm", "执行")
        self.call("scale", "1")
        self.wait_for(lambda d: d["limit"] == 1)
        self.call("scale", "3", code=2)
        req = Request(self.url + "command", data=b'{"action":"scale","payload":2}',
                      headers={"Origin": self.url.rstrip("/"), "X-Swarm": self.key})
        with self.assertRaises(HTTPError) as err:
            urlopen(req, timeout=3)
        self.assertEqual(err.exception.code, 400)
        self.assertIn("增员", json.load(err.exception)["error"])
        number = self.number(self.call("scale", "2"))
        self.call("scale", "2", "--plan-id", number, "--confirm", "好", code=2)
        self.assertEqual(json.loads(self.call("status"))["limit"], 1)
        self.call("scale", "2", "--plan-id", number, "--confirm", "执行")
        self.wait_for(lambda d: d["limit"] == 2)
        self.call("scale", "1")
        self.wait_for(lambda d: d["limit"] == 1)
        self.call("scale", "2", "--plan-id", number, "--confirm", "执行", code=2)
        self.call("scale", "2")
        self.call("stop")
        self.exited(p, 130, run)

    def test_incomplete_proposal_is_rejected(self):
        for key in ("acceptance", "risks"):
            saved = self.plan.pop(key)
            self.save_plan()
            self.call("check", *self.plan_args, code=2)
            self.plan[key] = saved
        self.assertFalse(self.pending.exists())
        self.assertFalse(self.calls.exists())

    def relay_fixture(self):
        # Stub only the HTTPS boundary in the isolated copy. No actual account or network.
        with (self.skill / "scripts/relay.py").open("a") as stub:
            stub.write('''
def request(secret, path, payload=None):
    assert payload is None and secret == "fixture-secret"
    with (Path.home() / "fetches").open("a") as log:
        print(path, file=log)
    return json.loads((Path.home() / "catalog").read_text())[path]
''')
        self.env["SWARM_RELAY_BASE_URL"] = "https://relay.example.test/v1/"
        self.env["SWARM_RELAY_API_KEY"] = "fixture-secret"
        self.remote = {
            "models": {"data": [{"id": slug, "owned_by": "provider"} for slug in
                                ["writer", "reader", "review", "peer-review", "gpt-example"]]},
            "models?client_version=cpa": {"models": [
                dict(slug="writer", supported_reasoning_levels=["high", "xhigh"]),
                dict(slug="reader", supported_reasoning_levels=["medium", "high"]),
                dict(slug="review", supported_reasoning_levels=["high", "xhigh"], additional_speed_tiers=["fast"]),
                dict(slug="peer-review", supported_reasoning_levels=["high", "xhigh"], additional_speed_tiers=["fast"]),
                dict(slug="gpt-example", supported_reasoning_levels=["xhigh"]),
            ]},
        }
        (self.root / "catalog").write_text(json.dumps(self.remote))
        self.plan["candidates"] = [candidate("relay:writer", "alpha", 2, 3),
                                   candidate("relay:reader", "beta", 1, 4),
                                   candidate("relay:review", "gamma", 3, 1),
                                   candidate("relay:peer-review", "epsilon", 4, 2)]
        self.plan["tasks"][1].update(model="relay:reader")
        self.save_plan()
        return ("--worker-model", "relay:writer", "--reviewer-model", "relay:review",
                "--reviewer-service-tier", "fast")

    def test_relay_per_task_approval_and_dispatch(self):
        args = self.relay_fixture()
        (self.root / "models_cache.json").unlink()
        preview = self.call("check", *self.plan_args, *args)
        for value in ["执行员 @docs", "执行员 @verify", "中转 / provider", "relay.example.test", "工具输出",
                      "writer | xhigh | default", "reader | high | default", "review | xhigh | fast"]:
            self.assertIn(value, preview)
        self.assertNotIn("fixture-secret", preview)
        self.assertNotIn("gpt", preview)
        self.assertFalse(self.calls.exists())
        p, run = self.launch("start", *self.plan_args, *args, "--plan-id", self.number(preview),
                             "--confirm", "执行")
        self.assertEqual(self.exited(p, 0, run)["status"], "passed")
        flags = (self.root / "flags").read_text()
        self.assertNotIn("fixture-secret", flags)
        requests = [json.loads(line) for line in flags.splitlines()]
        self.assertEqual(len(requests), 4)
        requests[2:] = sorted(requests[2:], key=lambda r: r[0][r[0].index("--model") + 1])
        expected = [("writer", "xhigh"), ("reader", "high"), ("peer-review", "xhigh"), ("review", "xhigh")]
        for (argv, has_key), (model, effort) in zip(requests, expected):
            self.assertTrue(has_key)
            self.assertIn('model_provider="swarm_relay"', argv)
            self.assertTrue(any('base_url="https://relay.example.test/v1"' in arg for arg in argv))
            self.assertIn('shell_environment_policy.exclude=["SWARM_RELAY_API_KEY"]', argv)
            self.assertEqual(argv[argv.index("--model") + 1], model)
            self.assertEqual(argv[argv.index("--effort") + 1], effort)
            self.assertEqual("--service-tier" in argv, model in {"review", "peer-review"})
        self.assertEqual(len((self.root / "fetches").read_text().splitlines()), 4)

    def test_relay_new_host_requires_new_approval(self):
        args = self.relay_fixture()
        number = self.check(*args)
        self.env["SWARM_RELAY_BASE_URL"] = "https://other.example.test"
        self.call("start", *self.plan_args, *args, "--plan-id", number, "--confirm", "执行", code=2)
        self.assertFalse(self.calls.exists())
        self.assertIn("other.example.test", self.call("check", *self.plan_args, *args))

    def test_relay_catalog_commands_without_codex(self):
        self.relay_fixture()
        self.env["PATH"] = "/nonexistent"
        items = json.loads(self.call("models", "--json"))["models"]
        self.assertEqual([m["model"] for m in items], ["peer-review", "reader", "review", "writer"])
        self.assertIn("xhigh", self.call("info", "writer"))
        self.assertEqual(len((self.root / "fetches").read_text().splitlines()), 2)
        self.call("refresh")
        self.assertEqual(len((self.root / "fetches").read_text().splitlines()), 4)
        self.assertFalse(self.state.exists())

    def test_relay_prevents_silent_downgrade_and_invalid_overrides(self):
        args = self.relay_fixture()
        self.call("start", *self.plan_args, *args, code=2)
        self.assertFalse((self.root / "fetches").exists())
        for option in [("--worker-model", "relay:gpt-example"), ("--worker-effort", "low"),
                       ("--worker-service-tier", "fast")]:
            self.call("check", *self.plan_args, *args, *option, code=2)
        number = self.check(*args)
        self.remote["models?client_version=cpa"]["models"][0]["supported_reasoning_levels"] = ["high"]
        (self.root / "catalog").write_text(json.dumps(self.remote))
        self.call("start", *self.plan_args, *args, "--plan-id", number, "--confirm", "执行", code=2)
        self.assertFalse(self.calls.exists())
        self.assertIn("writer | high | default", self.call("check", *self.plan_args, *args))

    def test_mixed_jobs_keep_secret_out_of_local_process(self):
        self.relay_fixture()
        self.plan["candidates"].extend([candidate("other", "alpha", 1, 3),
                                        candidate("judge", "delta", 3, 1)])
        self.save_plan()
        args = ("--worker-model", "other", "--reviewer-model", "judge",
                "--worker-effort", "low", "--reviewer-effort", "high")
        preview = self.call("check", *self.plan_args, *args)
        self.assertIn("本机 Codex | other | low", preview)
        self.assertIn("reader | high | default", preview)
        p, run = self.launch("start", *self.plan_args, *args, "--plan-id", self.number(preview),
                             "--confirm", "执行")
        self.assertEqual(self.exited(p, 0, run)["status"], "passed")
        flags = [json.loads(line) for line in (self.root / "flags").read_text().splitlines()]
        self.assertEqual([has_key for _, has_key in flags[:2]], [False, True])
        self.assertCountEqual([has_key for _, has_key in flags[2:]], [False, True])


if __name__ == "__main__":
    unittest.main()
