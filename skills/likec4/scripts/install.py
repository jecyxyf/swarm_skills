"""从目标项目根目录安装 LikeC4。先检查全部目标，再写入新文件。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from check import BOOK, SKILL, TEMPLATE, compatible, dependencies, local, read, require

START = "<!-- swarm-likec4 -->"
END = "<!-- /swarm-likec4 -->"
RULE = f"""{START}
## LikeC4 图册

- 设计或修改模块、接口、协议及开发计划前，先读 `.agents/skills/likec4/SKILL.md` 和 `docs/architecture/README.md`。遵守本项目授权规则。
- 计划按开发目标、开发过程、实现接口、验证方案编写，一个接口一行。仅处理指定阶段，验收后经用户要求才归档。
- 根据实际源码同步受影响的 JSON 登记表，区分已实现、设计、示例和待核实。保留手写文档，不直接改生成区域。
- 在图册目录运行 `npm run export`，从项目根目录运行 `python3 -B .agents/skills/likec4/scripts/check.py`。对照代码复核权限、调用与报文，未同步或检查失败不得验收通过。只读任务只报告差异。
{END}
"""
RULE_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md")
EXCLUDE = {".state", "__pycache__", "config.local.json", "node_modules", "dist", ".git"}


def sources(src):
    for root, dirs, files in os.walk(src):
        dirs[:] = [name for name in dirs if name not in EXCLUDE]
        for name in dirs + files:
            if name in EXCLUDE or name.endswith(".pyc"):
                continue
            path = local(Path(root) / name)
            if name in files:
                require(path.is_file(), f"技能包含特殊文件 {path}")
                yield path.relative_to(src)


def check_skill(src, dst):
    require((src / "SKILL.md").is_file(), f"找不到技能 {src}")
    local(dst)
    if src == dst:
        return
    files = set(sources(src))
    if dst.exists():
        require(dst.is_dir(), f"技能路径被占用 {dst}")
        different = files.symmetric_difference(sources(dst))
        different.update(p for p in files if (dst / p).is_file()
                         and (src / p).read_bytes() != (dst / p).read_bytes())
        require(not different, f"已有技能不同，保留原目录 {dst}，请核对 {sorted(different)[:5]}")


def rules_path(root, args):
    name = args.rules
    if not name and not args.claude:
        previous = [n for n in RULE_FILES if (root / n).is_file() and (root / n).resolve() == root / n
                    and START in (root / n).read_text(encoding="utf-8")]
        require(len(previous) <= 1, "多个规则文件已配置图册，请用 --rules 指定原入口")
        name = next(iter(previous), None)
    name = name or ("CLAUDE.md" if args.claude else "AGENTS.md")
    path = local(root / name)
    if path.exists():
        require(path.is_file(), f"规则路径不是文件 {path}")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if START in text or END in text:
        require(text.count(START) == text.count(END) == 1 and RULE.strip() in text,
                f"已有规则块不完整或已修改，请先核对 {path}")
        return path, False
    return path, True


def initialize(root, book):
    shutil.copytree(TEMPLATE, book, ignore=shutil.ignore_patterns(*EXCLUDE))
    config = read(book / "likec4.config.json")
    name = re.sub("[^a-z0-9-]+", "-", root.name.lower()).strip("-")
    config.update(name="project-" + name[:48] if name else "handbook", title=root.name + " · 架构图册")
    (book / "likec4.config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")


def install_deps(book):
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--include=dev",
                    "--workspaces=false"], cwd=book, check=True)
    dependencies(book)


def install(args):
    root = Path.cwd()
    if shutil.which("git"):
        location = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if location.returncode == 0:
            require(Path(location.stdout.strip()).resolve() == root, "请在目标 Git 项目根目录运行")
    book = local(root / BOOK)
    new = not book.exists() or (book.is_dir() and not any(book.iterdir()))
    if not new:
        compatible(book)
    skills = {}
    links = {}
    for name in (["swarm", "likec4"] if args.bundle else ["likec4"]):
        src = SKILL.parent / name
        dst = root / ".agents/skills" / name
        check_skill(src, dst)
        skills[dst] = src
        if args.claude:
            link = local(root / ".claude/skills") / name
            if link.is_symlink() or link.exists():
                require(link.is_symlink() and link.resolve() == dst, f"Claude 入口冲突 {link}")
            else:
                links[link] = dst
    rules, append = rules_path(root, args)
    require(shutil.which("node") and shutil.which("npm"), "缺少 Node.js 或 npm，建议使用 Node.js 24")
    node = subprocess.check_output(["node", "--version"], text=True).strip()
    version = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", node)
    require(version and tuple(map(int, version.groups())) >= (22, 23, 3),
            f"LikeC4 1.61.1 需要 Node.js 22.23.3 以上，当前为 {node}，建议使用 24")
    need_deps = not (book / "node_modules").exists()
    if not need_deps:
        dependencies(book)
    browser = os.getenv("CHROME_BIN") or next((path for path in (
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if os.access(path, os.X_OK)), None)
    if browser and not (Path(browser).is_file() and os.access(browser, os.X_OK)):
        browser = None
    print("Node.js", node, "npm", shutil.which("npm"), "浏览器", browser or "未检测到，请设置 CHROME_BIN")
    for dst in skills:
        print("复用" if dst.exists() else "安装", dst)
    for link in links:
        print("链接", link)
    print("追加规则" if append else "保留规则", rules)
    print("创建图册" if new else "保留图册", book, "安装依赖" if need_deps else "复用依赖")
    if args.dry_run:
        print("安装脚本", Path(__file__).resolve())
        return
    if new:
        # 新图册先在同一文件系统中构建。下载或构建失败时不留下半套模板。
        book.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=book.parent) as temp:
            stage = Path(temp) / "architecture"
            initialize(root, stage)
            install_deps(stage)
            subprocess.run(["npm", "run", "build", "--workspaces=false"], cwd=stage, check=True)
            local(book)
            stage.rename(book)
    elif need_deps:
        install_deps(book)
    for dst, src in skills.items():
        if not dst.exists():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*EXCLUDE, "*.pyc"))
    for link, dst in links.items():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(dst, link.parent), target_is_directory=True)
    if append:
        rules.parent.mkdir(parents=True, exist_ok=True)
        with rules.open("a", encoding="utf-8") as f:
            if f.tell():
                f.write("\n\n")
            f.write(RULE)
    print("安装完成。请按初始化提示词核对源码、填写登记表并导出验收。已有图册需先检查差异。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", action="store_true", help="同时安装同版本的 Swarm")
    parser.add_argument("--dry-run", action="store_true", help="只检查，列出范围")
    parser.add_argument("--claude", action="store_true", help="增加 Claude Code 入口，默认写入 CLAUDE.md")
    parser.add_argument("--rules", choices=RULE_FILES,
                        help="当前工具的项目规则文件")
    try:
        install(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        sys.exit(f"安装未完成，{exc}")
