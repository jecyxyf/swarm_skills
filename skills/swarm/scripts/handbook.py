"""图册验收在审查的汇总工作树上进行，失败时不应用任何补丁。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from board import ROOT, SKILL

CHECK = SKILL.parent / "likec4/scripts/check.py"
BOOK = Path("docs/architecture")
INPUT = re.compile(r"(?:project|likec4\.config|架构/[^/]+/接口|通讯协议/[^/]+|计划/(?:归档/)?[^/]+)\.json")


def enabled():
    book = ROOT / BOOK
    if not (SKILL.parent / "likec4").is_dir() or not book.is_dir():
        return False
    if not CHECK.is_file() or CHECK.resolve() != CHECK or not (book / "project.json").is_file():
        raise ValueError("LikeC4 检查脚本或图册登记表缺失，请先核对安装。")
    return True


def validate(workspace, tasks, result):
    verdict = result.get("likec4")
    if verdict not in ("updated", "unaffected"):
        raise RuntimeError("独立审查未确认 LikeC4 一致性，暂不应用补丁。")
    inputs = []
    for task in tasks:
        for name in task["files"]:
            path = Path(name)
            if path.is_relative_to(BOOK) and INPUT.fullmatch(path.relative_to(BOOK).as_posix()):
                inputs.append(path)

    def content(path):
        if path.resolve() != path:
            raise RuntimeError(f"图册路径含链接 {path}")
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_bytes())
        except ValueError as exc:
            raise RuntimeError(f"图册登记表格式错误 {path}") from exc

    changed = any(content(ROOT / p) != content(workspace / p) for p in inputs)
    if (verdict == "updated" or inputs) and not changed:
        raise RuntimeError("未找到计划或审查中要求的 LikeC4 登记表变更，请补充同步后重新审查。")
    if verdict == "unaffected" and changed:
        raise RuntimeError("登记表有改动，请审查员核对 LikeC4 同步结果。")
    if not CHECK.is_file() or CHECK.resolve() != CHECK:
        raise RuntimeError("LikeC4 检查脚本已改变，请核对安装。")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
    proc = subprocess.run([sys.executable, "-B", str(CHECK), "--workspace", str(workspace)],
                          cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError("汇总工作树的 LikeC4 检查未通过，未应用补丁。\n" + proc.stdout[:700])
