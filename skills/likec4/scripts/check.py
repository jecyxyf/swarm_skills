"""只读检查项目图册。审查工作树复用主项目的依赖和已核对的工具。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

SKILL = Path(__file__).resolve().parents[1]
TEMPLATE = SKILL / "assets/模板"
BOOK = Path("docs/architecture")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local(path):
    require(path.resolve() == path, f"路径包含链接，保留原状 {path}")
    return path


def read(path):
    return json.loads(local(path).read_text(encoding="utf-8"))


def compatible(book):
    """只在自己的模板上运行脚本，不接管已有的其他图册。"""
    local(book)
    for name in ("project.json", "likec4.config.json", "README.md"):
        require(local(book / name).is_file(), f"已有图册缺少 {name}，请先比对模板，不覆盖")
    tools = [p.relative_to(TEMPLATE) for p in (TEMPLATE / "工具").iterdir() if p.name != "messages.json"]
    for name in ["package.json", "package-lock.json", "likec4.app.config.mjs", *tools]:
        target = local(book / name)
        require(target.is_file() and target.read_bytes() == (TEMPLATE / name).read_bytes(),
                f"图册工具或版本与模板不同，需先合并 {target}")
    for root, dirs, files in os.walk(book):
        if Path(root) == book and "node_modules" in dirs:
            dirs.remove("node_modules")
        for name in dirs + files:
            p = Path(root) / name
            require(not p.is_symlink(), f"图册包含链接，保留原状 {p}")
    local(book / "node_modules")
    require(read(book / "project.json").get("sourceRoot") == "../..",
            "project.json 需要 sourceRoot 指向项目根目录 ../..")


def dependencies(book):
    local(book / "node_modules")
    for name, version in read(TEMPLATE / "package.json")["devDependencies"].items():
        package = book / "node_modules" / name / "package.json"
        require(package.is_file() and read(package)["version"] == version,
                f"请核对 {book} 的本地依赖，需要 {name} {version}")


def check(root, workspace, allow_empty=False):
    home, book = root / BOOK, workspace / BOOK
    compatible(home)
    if book != home:
        compatible(book)
    dependencies(home)
    programs = read(book / "project.json")["programs"]
    require(allow_empty or programs, "仅有入门图。请按源码登记程序和真实入口，空项目才使用 --allow-empty")
    cli = home / "node_modules/likec4/bin/likec4.mjs"
    for script, *args in [(home / "工具/sync.mjs", "--check"),
                          (cli, "validate", "--max-warnings", "0")]:
        subprocess.run(["node", str(local(script)), *args], cwd=book, check=True, timeout=120)
    print("通过图册检查。请继续核实实际调用、权限、消息和异常分支。" if programs else
          "空项目入门图通过检查，尚未登记程序。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="要审查的 Git 工作树根目录")
    parser.add_argument("--allow-empty", action="store_true", help="仅检查空项目的入门图")
    args = parser.parse_args()
    try:
        check(Path.cwd(), args.workspace.resolve(), args.allow_empty)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        sys.exit(f"LikeC4 检查未通过，{exc}")
