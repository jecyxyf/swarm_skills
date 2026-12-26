"""用临时项目测试。设 SWARM_LIKEC4_E2E=1 可跑 npm、Chrome 和 Git 工作树。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
INSTALL = [sys.executable, "-B", str(SKILL / "scripts/install.py")]
CHECK = [sys.executable, "-B", ".agents/skills/likec4/scripts/check.py"]


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "测试项目"
        self.root.mkdir()
        self.rules = self.root / "AGENTS.md"
        self.book = self.root / "docs/architecture"
        self.skills = self.root / ".agents/skills"
        # 常规用例无需 Node.js 和网络。
        self.bin = self.base / "tools"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        self.stub("node", "print('v24.0.0')")
        self.stub("npm", """
import json, sys
from pathlib import Path
if sys.argv[1] == 'ci':
    assert '--ignore-scripts' in sys.argv
    for k, v in json.loads(Path('package.json').read_text())['devDependencies'].items():
        target = Path('node_modules') / k
        target.mkdir(parents=True)
        (target/'package.json').write_text(json.dumps(dict(version=v)))
else:
    assert sys.argv[1:3] == ['run','build']
    Path('dist').mkdir()
    Path('dist/index.html').touch()
""")

    def stub(self, name, code):
        path = self.bin / name
        path.write_text("#!" + sys.executable + "\n" + code + "\n")
        path.chmod(0o700)

    def call(self, *args, cwd=None, fails=False):
        proc = subprocess.run(args, cwd=cwd or self.root, env=self.env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        self.assertEqual(bool(proc.returncode), fails, proc.stdout)
        return proc.stdout

    def test_preview_changes_nothing(self):
        self.call(*INSTALL, "--bundle", "--claude", "--dry-run")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bundle_and_repeated_install(self):
        self.rules.write_bytes(b"original\r\n")
        args = [*INSTALL, "--bundle", "--claude", "--rules", "AGENTS.md"]
        self.call(*args)
        for name in ("swarm", "likec4"):
            installed = self.skills / name
            self.assertTrue((installed / "SKILL.md").is_file())
            self.assertEqual((self.root / ".claude/skills" / name).resolve(), installed)
        self.assertTrue((self.book / ".gitignore").is_file())
        self.assertNotIn("Demo", [p.name for p in self.book.iterdir()])
        self.assertTrue((self.book / "dist/index.html").exists())
        self.assertTrue(self.rules.read_bytes().startswith(b"original\r\n"))
        self.assertEqual(self.rules.read_text().count("<!-- swarm-likec4 -->"), 1)
        state = self.skills / "swarm/.state"
        state.mkdir()
        (state / "lock").write_text("keep")
        (self.book / "README.md").write_text("人工维护")
        (self.book / "project.json").write_text('{"sourceRoot":"../..","summary":"保留"}')
        snapshot = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        self.call(*args)
        self.assertEqual(snapshot, {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()})

    def test_standalone_preserves_rule_edits(self):
        self.call(*INSTALL, "--rules", "GEMINI.md")
        self.call(sys.executable, "-B", ".agents/skills/likec4/scripts/install.py")
        self.assertFalse(self.rules.exists())
        self.assertFalse((self.skills / "swarm").exists())
        rules = self.root / "GEMINI.md"
        rules.write_text(rules.read_text().replace("不得验收通过", "须重新检查"))
        self.assertIn("规则块", self.call(*INSTALL, "--rules", "GEMINI.md", fails=True))
        self.assertIn("须重新检查", rules.read_text())

    def test_existing_handbook_is_never_replaced(self):
        self.book.mkdir(parents=True)
        (self.book / "README.md").write_text("原图册")
        self.assertIn("已有图册", self.call(*INSTALL, "--bundle", fails=True))
        self.assertEqual((self.book / "README.md").read_text(), "原图册")
        self.assertFalse(self.skills.exists())
        self.assertFalse(self.rules.exists())

    def test_skill_collision_is_detected_before_writes(self):
        dst = self.skills / "likec4"
        dst.mkdir(parents=True)
        (dst / "SKILL.md").write_text("定制技能")
        self.assertIn("已有技能不同", self.call(*INSTALL, "--bundle", fails=True))
        self.assertFalse((self.skills / "swarm").exists())
        self.assertFalse(self.book.exists())
        self.assertEqual((dst / "SKILL.md").read_text(), "定制技能")

    def test_symlinks_and_old_node_stop_before_writes(self):
        external = self.base / "external"
        external.mkdir()
        for p in (self.root / "docs", self.root / ".agents", self.rules):
            p.symlink_to(external)
            self.assertIn("链接", self.call(*INSTALL, "--bundle", fails=True))
            p.unlink()
        self.assertEqual(list(external.iterdir()), [])
        self.stub("node", "print('v20.19.0')")
        self.assertIn("22.23.3", self.call(*INSTALL, fails=True))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_failed_download_can_be_retried(self):
        npm = self.bin / "npm"
        original = npm.read_text()
        self.stub("npm", "raise SystemExit(2)")
        self.call(*INSTALL, "--bundle", fails=True)
        self.assertFalse(self.rules.exists())
        self.assertFalse(self.skills.exists())
        self.assertFalse(self.book.exists())
        npm.write_text(original)
        self.call(*INSTALL, "--bundle")
        self.assertTrue(self.rules.exists())

    @unittest.skipUnless(os.getenv("SWARM_LIKEC4_E2E") == "1", "按需执行真实导出测试")
    def test_offline_page_worktree_and_source_changes(self):
        self.env = dict(os.environ, CI="1")
        self.call("git", "init", "-q")
        self.call(*INSTALL, "--bundle")
        self.assertIn("入门图", self.call(*CHECK, fails=True))
        self.call(*CHECK, "--allow-empty")
        (self.root / "app.py").write_text("def ping():\n    return 'OK'\n")
        project = {"programs": ["Cli"], "sourceRoot": "../..", "resources": [
            dict(id="service", title="服务", summary="提供状态")], "links": [["Cli", "service", "请求"]],
            "summary": "查询状态", "plans": ["first"], "protocols": ["ping"]}
        method = dict(signature="ping()", purpose="状态", access="本地", inputs=[], returns="OK",
                      errors="无", anchor="def ping():")
        entry = dict(path="app.py", status="已实现", summary="入口", methods=[method])
        module = dict(id="api", title="接口", summary="检查状态", files=[entry])
        app = dict(title="命令行", root=".", summary="查询", modules=[module], links=[])
        msg = dict(title="查询", summary="设计", data={})
        wire = dict(title="通信", summary="设计", left="Cli", right="service", fields={"ok": "在线"},
                    steps=[dict(label="ping", request=msg, reply=dict(msg, data=dict(ok=True)))])
        plan = dict(title="第一阶段", summary="查询", goals=[["查看", "状态"]],
                    process=[["调用", "查询", "CliTree"]], interfaces=[["ping()", "查询", "wire_ping"]],
                    verification=[["本地", "返回 OK"]])
        for path, data in [("project.json", project), ("架构/Cli/接口.json", app),
                           ("通讯协议/ping.json", wire), ("计划/first.json", plan)]:
            target = self.book / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(data, ensure_ascii=False))
        self.call(*CHECK, fails=True)
        self.call("npm", "run", "export", cwd=self.book)
        images = [path for group in ("架构", "计划", "通讯协议") for path in (self.book / group).rglob("*.png")]
        self.assertEqual(len(images), 5)
        self.call(*CHECK)
        self.call("git", "add", "app.py", "docs/architecture")
        self.call("git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "seed")
        tree = self.root / ".agents/skills/swarm/.state/run/tree-review"
        self.call("git", "worktree", "add", "--detach", str(tree))
        self.call(*CHECK, "--workspace", str(tree))
        self.assertFalse((tree / "docs/architecture/node_modules").exists())
        self.assertFalse(self.call("git", "status", "--porcelain", cwd=tree))
        plan["summary"] = "工作树修改"
        plan_path = tree / "docs/architecture/计划/first.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False))
        self.call(*CHECK, "--workspace", str(tree), fails=True)
        self.call("node", str(self.book / "工具/sync.mjs"), "--worktree", cwd=tree / "docs/architecture")
        self.call(*CHECK, "--workspace", str(tree))
        self.assertNotIn("工作树修改", (self.book / "计划/first.json").read_text())
        (tree / "app.py").write_text("def other(): pass\n")
        self.assertIn("未找到源码片段", self.call(*CHECK, "--workspace", str(tree), fails=True))
        (tree / "app.py").unlink()
        self.assertIn("未找到对应源码", self.call(*CHECK, "--workspace", str(tree), fails=True))
        self.call(*CHECK)
        stale = self.book / "架构/model.c4"
        stale.write_text("人工改动")
        self.assertIn("与登记表不一致", self.call(*CHECK, fails=True))
        self.assertEqual(stale.read_text(), "人工改动")
