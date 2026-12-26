"""Shared checklist and unanimous review rules for scheduled and external runs."""


def checklist(tasks, acceptance, likec4=False):
    items = []
    for task in tasks:
        tid = task["id"]
        items.append(dict(id="task:" + tid, label=task["title"], task=tid))
        for path in task["files"]:
            items.append(dict(id="file:" + path, label=path, task=tid))
    for index, text in enumerate(acceptance, 1):
        items.append(dict(id=f"acceptance:{index}", label=text))
    if likec4:
        items.append(dict(id="likec4", label="LikeC4 图册与源码一致"))
    return items


def reset(data):
    if any(j.get("revise") for j in data["reviewers"]):
        data["last_rejection"] = dict(round=data["round"] - 1, reviewers=[dict(j) for j in data["reviewers"]])
    for judge in data["reviewers"]:
        judge.update(status="pending", summary="", votes={}, revise=[], likec4=None, attempt=0)


def validate(data, report):
    """Do not trust a top-level pass or rely on the model enforcing its schema."""
    expected = {item["id"]: item for item in data["review_items"]}
    if not isinstance(report, dict) or not isinstance(report.get("items"), list) or not expected:
        raise ValueError("审查报告缺少逐项结论")
    if not isinstance(report.get("summary"), str) or not report["summary"].strip():
        raise ValueError("审查报告缺少总结")
    votes = {}
    rejected = set()
    for item in report["items"]:
        if not isinstance(item, dict) or set(item) != {"id", "status", "evidence"}:
            raise ValueError("每项需提供 id、status 和 evidence")
        key = item["id"]
        if not isinstance(key, str) or key not in expected or key in votes:
            raise ValueError("审查项无效或重复")
        if (item["status"] not in ("pass", "revise") or not isinstance(item["evidence"], str)
                or not item["evidence"].strip()):
            raise ValueError(f"{key} 缺少有效结论或依据")
        votes[key] = dict(status=item["status"], evidence=item["evidence"].strip())
        if item["status"] == "revise":
            rejected.add(key)
    if votes.keys() != expected.keys():
        raise ValueError("漏审 " + "、".join(sorted(expected.keys() - votes.keys())))
    revise = report.get("revise")
    task_ids = {task["id"] for task in data["tasks"]}
    if (not isinstance(revise, list) or not all(isinstance(t, str) and t in task_ids for t in revise)
            or len(set(revise)) != len(revise) or bool(revise) != bool(rejected)
            or any(expected[k].get("task") and expected[k]["task"] not in revise for k in rejected)
            or report.get("status") != ("revise" if rejected else "pass")):
        raise ValueError("总评、逐项结论与返工任务不一致")
    allowed = {"summary", "items", "status", "revise"}
    if data.get("likec4"):
        allowed.add("likec4")
        verdict = report.get("likec4")
        if verdict not in ("updated", "unaffected", "stale") or (verdict == "stale") != ("likec4" in rejected):
            raise ValueError("独立审查未确认 LikeC4 一致性或与图册结论不符")
    if set(report) - allowed:
        raise ValueError("报告含清单外的字段")
    return dict(votes=votes, revise=revise, summary=report["summary"].strip(),
                likec4=report.get("likec4"), status="blocked" if rejected else "done")


def unanimous(data):
    judges = data["reviewers"]
    required = {item["id"] for item in data["review_items"]}
    return (len(judges) >= 2 and bool(required)
            and all(j["status"] == "done" and j["votes"].keys() == required
                    and all(v["status"] == "pass" for v in j["votes"].values()) for j in judges)
            and (not data.get("likec4") or {j["likec4"] for j in judges} in ({"updated"}, {"unaffected"})))


def feedback(judges):
    lines = []
    for judge in judges:
        if not judge["votes"]:
            continue
        lines.append(f'{judge["id"]} ({judge["role"]["model"]}) · {judge["summary"]}')
        for key, vote in judge["votes"].items():
            if vote["status"] == "revise":
                lines.append(f'{key} · {vote["evidence"]}')
    return "\n".join(lines)


def reopen(tasks, ids):
    """An item may have consumers that must also be redone."""
    for task in tasks:
        if task["id"] in ids or ids.intersection(task["ancestors"]):
            task.update(status="pending", failures=0)
