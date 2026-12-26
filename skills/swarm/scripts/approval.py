"""A one-use link between a visible proposal and the exact request to run it.

The coordinator checks the human reply. The CLI checks the supplied reply
and proposal identity. Callers serialize access with the project or mailbox lock.
"""
import hashlib
import json
import re
import secrets
import unicodedata

from roles import KINDS

PENDING = "pending-approval"
SCALE = "pending-scale"


def details(plan, key, label):
    values = plan.get(key)
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list) or not values or any(
            not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"请在计划中填写{label} {key}，使用非空文字或文字列表。")
    return [v.strip() for v in values]


def cell(value):
    # Keep submitted text inside one table cell, including in a terminal.
    text = "".join(ch if unicodedata.category(ch) not in {"Cc", "Cf", "Zl", "Zp"}
                   else repr(ch)[1:-1] for ch in str(value))
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;")


def role_row(label, role, reason):
    source = f"中转 / {role['owner']}" if role["provider"] == "relay" else "本机 Codex"
    return (f"| {label} | 1 | {cell(source)} | {cell(role['model'])} | "
            f"{cell(role['reasoning'])} | {cell(role['service_tier'])} | {cell(reason)} |")


def describe(data):
    tasks = data["tasks"]
    limit = data["limit"]
    files = any(t["files"] for t in tasks)
    count = f"并发上限 {limit}"
    if "id" not in data:
        first = sum(not t["depends_on"] for t in tasks)
        count = f"首批 {min(first, limit)}，{count}"
    policy = data["scheduler"]
    judges = data["reviewers"]
    roles = [person["role"] for person in [*tasks, *judges]]
    reasons = data["model_reasons"]
    workers = []
    for task in tasks:
        kind, tid = task["kind"], task["id"]
        label = {"planning": "规划员", "review": "阶段复核员"}.get(kind, "执行员")
        workers.append(role_row(f"{label} @{tid}（{KINDS[kind]}）", task["role"], reasons[tid]))
    lines = [
        "## Swarm 执行方案",
        "",
        f"- **目标**　{cell(data['goal'])}",
        f"- **项目**　{cell(data['project'])}　分支 {cell(data['branch'])}　版本 {data['base'] or '尚无提交'}",
        f"- **范围**　{'可写，仅限下表所列文件' if files else '全程只读，不修改项目文件'}",
        "",
        "### 分工和模型",
        "",
        "| 角色 | 人数 | 来源 | 请求模型 | 推理强度 | 速度档位 | 选择理由 |",
        "|---|---|---|---|---|---|---|",
        "| 总指挥 | 1 | 当前会话 | 沿用当前模型 | 沿用当前设置 | 沿用当前设置 | 协调和核对授权 |",
        *workers,
        *(role_row("独立审查员 @" + j["id"], j["role"], reasons[j["id"]]) for j in judges),
        "",
        f"共 {len(tasks)} 项任务，{count}。无依赖的任务可并行，其余等前置任务完成后开始。",
        f"终审由 {len(judges)} 个不同模型并行完成，每项都需全票通过。返工后全部重审。",
        "",
        "| 顺序 | 成员 ID | 任务 | 执行步骤与约束 | 依赖 | 修改文件 |",
        "|---|---|---|---|---|---|",
    ]
    for i, task in enumerate(tasks, 1):
        deps = "、".join(task["depends_on"]) or "无"
        paths = "<br>".join(cell(f) for f in task["files"]) or "只读"
        lines.append(f"| {i} | {task['id']} | {cell(task['title'])} | {cell(task['brief'])} | {deps} | {paths} |")
    if data.get("candidates"):
        lines += ["", "### 本次可用的最新一代候选（总指挥核对，1 为首位）", "",
                  "| 模型 | 系列 | 速度排名 | 智能排名 | 版本与排名依据 |", "|---|---|---|---|---|"]
        for row in data["candidates"]:
            lines.append(f"| {cell(row['model'])} | {cell(row['family'])} | {row['speed']} | "
                         f"{row['intelligence']} | {cell(row['evidence'])} |")
    lines += ["", "### 验收标准", ""]
    lines.extend("- " + cell(item) for item in data["acceptance"])
    lines.append("- 每名审查员逐项核对任务、文件和验收标准并写出依据。否决即返工，漏审或超时不能交付。")
    if data.get("likec4"):
        lines.append("- 独立核对 LikeC4 图册与源码。在汇总工作树检查登记表、源码定位、生成结果和视图，未通过不应用补丁。")
    lines += ["", "### 风险及注意事项", ""]
    lines.extend("- " + cell(item) for item in data["risks"])
    if any(r["provider"] == "relay" for r in roles):
        host = data.get("relay_host") or "本次已确认的中转站"
        lines.append(f"- 中转任务的提示词、协作消息、工具输出及相关项目内容会发送到 {cell(host)}。")
    lines.append(f"- 正式运行会消耗模型额度。失败最多重试 {policy['max_retries']} 次，"
                 f"最多审查 {policy['max_review_rounds']} 轮。Fast 可能增加用量，实际服务档位可能调整。")
    if files:
        lines.append("- 审查通过后才应用补丁。遇到冲突保留补丁，不覆盖本地修改。")
    return "\n".join(lines)


def signature(number, data):
    encoded = json.dumps([number, data], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def present(path, data, report):
    number = secrets.token_hex(8)
    # Only the fingerprint is kept. A new check supersedes the previous one.
    path.unlink(missing_ok=True)
    with path.open("x", encoding="ascii") as pending:
        pending.write(signature(number, data))
    print(f"{report}\n\n方案编号 {number}。本次预检未调用模型。\n\n请核对方案，确认后单独回复「执行」。", flush=True)


def consume(path, data, number, reply):
    if reply != "执行" or not number:
        raise ValueError("需要先展示方案，等用户单独回复「执行」后再提交 --plan-id 和 --confirm。")
    if (not re.fullmatch("[0-9a-f]{16}", number) or path.is_symlink() or not path.is_file()
            or path.read_text(encoding="ascii") != signature(number, data)):
        raise ValueError("方案编号无效、已使用或计划有变。请重新展示最新方案并等待用户确认。")
    path.unlink()


def scale(path, data, count, approval):
    """A raise within the original ceiling still needs a fresh user decision."""
    pending = path / SCALE
    if count <= data["limit"]:
        if approval and any(approval):
            raise ValueError("当前人数已改变，请重新核对。")
        pending.unlink(missing_ok=True)
        return True
    if approval is None:
        raise ValueError("增员需要重新确认。请让总指挥用 scale 展示增员方案。")
    change = {"id": data["id"], "before": data["limit"], "after": count,
              "workers": data["workers"], "reviewers": [j["role"] for j in data["reviewers"]]}
    if not any(approval):
        updated = dict(data, limit=count)
        present(pending, change, f"**增员申请**　并发上限从 {data['limit']} 人增至 {count} 人。"
                "其他范围不变，可能增加同时使用的模型额度。\n\n" + describe(updated))
        return False
    consume(pending, change, *approval)
    return True
