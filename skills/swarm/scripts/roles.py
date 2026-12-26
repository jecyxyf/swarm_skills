"""Resolve local and relay model requests before approval. No credentials in roles."""
import json
import os
from pathlib import Path
import shutil

import relay


def local_catalog():
    cache = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "models_cache.json"
    if not cache.is_file():
        raise ValueError("没有本地模型列表，请先在 Codex 中刷新模型。")
    models = {m["slug"]: relay.capabilities(m, "Codex")
              for m in json.loads(cache.read_text())["models"]
              if m.get("supported_in_api") is not False and m.get("visibility") != "hide"}
    return dict(updated=cache.stat().st_mtime, models=models)


KINDS = {"simple": "简单任务", "complex": "复杂任务", "planning": "规划任务", "review": "审查任务"}
INDEPENDENT = {"planning", "review"}


def shortlist(plan):
    """The coordinator supplies checked generation and comparative ranks, never inferred from IDs."""
    rows = plan.get("candidates")
    if not isinstance(rows, list) or not rows:
        raise ValueError("总指挥需先核对最新模型和速度、智能依据，在计划中提供 candidates。")
    seen = set()
    families = {}
    latest = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
                "model", "family", "latest", "speed", "intelligence", "evidence"}:
            raise ValueError("候选模型需填写 model、family、latest、speed、intelligence、evidence。")
        if any(not isinstance(row[k], str) or not row[k].strip() for k in ("model", "family", "evidence")):
            raise ValueError("请填写模型、所属系列和版本与排名依据。")
        if type(row["latest"]) is not bool or any(type(row[k]) is not int or row[k] < 1
                                                 for k in ("speed", "intelligence")):
            raise ValueError("latest 需为布尔值，速度和智能排名从 1 开始，同等或无法区分时并列。")
        name = row["model"]
        if name != name.strip() or name == "auto" or name in seen:
            raise ValueError("候选模型 ID 无效或重复。")
        seen.add(name)
        family = row["family"].strip().casefold()
        if families.setdefault(name.removeprefix("relay:"), family) != family:
            raise ValueError("同一模型通过不同渠道接入时必须填写相同系列。")
        if row["latest"]:
            latest.append(dict(row, family=family))
    return latest


def ranked(pool, kind):
    keys = ("speed", "intelligence") if kind == "simple" else ("intelligence", "speed")
    return sorted(pool, key=lambda r: (r[keys[0]], r[keys[1]], r["model"]))


def assign(pool, tasks, worker, reviewer):
    """Choose executors first. Reserve an independent family if the winners used all of them."""
    execution = [t for t in tasks if t["kind"] not in INDEPENDENT]
    independent = [t for t in tasks if t["kind"] in INDEPENDENT]
    if not pool:
        raise ValueError("没有已核实为最新一代且当前可用的候选模型，请刷新目录并重新选模。")

    def workers(excluded=None):
        selected = {}
        for task in execution:
            pin = task.get("model", worker)
            choices = [r for r in pool if r["family"] != excluded and pin in ("auto", r["model"])]
            if not choices:
                return None
            selected[task["id"]] = ranked(choices, task["kind"])[0]
        return selected

    assigned = workers()
    if assigned is None:
        raise ValueError("指定执行模型未列入最新可用候选，请重新核对。")
    used = {r["family"] for r in assigned.values()}
    # Prefer the most intelligent independent model. If none are left,
    # try each reserved family without ever overriding a pinned executor.
    ordered = ranked(pool, "review")
    for judge in sorted(ordered, key=lambda r: r["family"] in used):
        if reviewer not in ("auto", judge["model"]):
            continue
        selected = assigned if judge["family"] not in used else workers(judge["family"])
        if selected is None:
            continue
        families = {m["family"] for m in selected.values()}
        outside = [r for r in ordered if r["family"] not in families]
        best = outside[0]
        if judge["intelligence"] != best["intelligence"]:
            continue
        top = {r["model"]: r for r in outside if r["intelligence"] == best["intelligence"]}
        if any(t.get("model", "auto") != "auto" and t["model"] not in top for t in independent):
            continue
        return {**selected, **{t["id"]: top.get(t.get("model"), best) for t in independent}, "reviewer": judge}
    raise ValueError("规划和审查需要执行方以外系列中智能排名最高的模型，请核对候选和指定模型。")


def resolve(cfg, plan, tasks):
    if not shutil.which("codex"):
        raise ValueError("缺少 codex 命令")
    candidates = shortlist(plan)
    catalogs = {}
    for row in candidates:
        source = "relay" if row["model"].startswith("relay:") else "codex"
        if source not in catalogs:
            catalogs[source] = relay.load(refresh=True) if source == "relay" else local_catalog()
    pool = []
    for row in candidates:
        prefix = row["model"].startswith("relay:")
        name = row["model"].removeprefix("relay:")
        item = catalogs["relay" if prefix else "codex"]["models"].get(name)
        if item and (not prefix or relay.allowed(name, item["owner"])):
            pool.append(row)

    raw_tasks = plan["tasks"]
    selected = assign(pool, [dict(r, kind=t["kind"]) for r, t in zip(raw_tasks, tasks)],
                      cfg["workers"]["model"], cfg["reviewer"]["model"])
    reasons = {}

    def choose(tid, kind, options, raw):
        row = selected[tid]
        name = row["model"]
        switched = (options["model"] != "auto" and
                    name.startswith("relay:") != options["model"].startswith("relay:"))
        effort = raw.get("effort", "auto" if switched else options["reasoning"])
        tier = raw.get("service_tier", "auto" if switched else options["service_tier"])
        if name.startswith("relay:"):
            role = relay.select(catalogs["relay"], name.removeprefix("relay:"), effort, tier)
        else:
            item = catalogs["codex"]["models"][name]
            role = dict(provider="codex", **relay.resolve_settings(name, item, effort, tier))
        if kind in INDEPENDENT:
            reason = "独立于执行方，第三方智能优先"
        elif raw.get("model", options["model"]) != "auto":
            reason = "指定模型"
        else:
            reason = "速度优先，智能次之" if kind == "simple" else "智能优先，速度次之"
            if row != ranked(pool, kind)[0]:
                reason = "为独立审查预留一个系列后，" + reason
        if effort == "auto" and role["reasoning"] != "xhigh":
            reason += "。未声明 xhigh，使用 " + role["reasoning"]
        if tier == "auto" and role["service_tier"] == "default":
            reason += "。未声明 Fast，使用普通速度"
        reasons[tid] = reason
        return role

    for raw, task in zip(raw_tasks, tasks):
        kind = task["kind"]
        options = cfg["reviewer" if kind in INDEPENDENT else "workers"]
        task["role"] = choose(task["id"], kind, options, raw)
    first = next((t for t in tasks if t["kind"] not in INDEPENDENT), tasks[0])
    cfg["workers"] = dict(first["role"], max=cfg["workers"]["max"])
    cfg["reviewer"] = choose("reviewer", "review", cfg["reviewer"], {})
    host = relay.settings().host if "relay" in catalogs else None
    return host, reasons, pool


def relay_flags(role, catalog_path):
    # Codex drops the requested speed tier for an unknown model. Describe only
    # this job's approved settings, without loading remote prompt templates.
    tier = role["service_tier"]
    speed = [] if tier == "default" else [tier]
    model = dict(slug=role["model"], display_name=role["model"], description="Swarm Relay",
                 default_reasoning_level=role["reasoning"],
                 supported_reasoning_levels=[dict(effort=role["reasoning"], description=role["reasoning"])],
                 additional_speed_tiers=speed,
                 service_tiers=[dict(id="priority" if t == "fast" else t, name=t.title(), description=t)
                                for t in speed],
                 base_instructions="按分配的角色和任务范围工作。保护用户文件和隐私，不读取密钥。用工具核实结果，按要求输出 JSON。",
                 shell_type="unified_exec", apply_patch_tool_type="freeform", visibility="list",
                 supported_in_api=True, priority=1, support_verbosity=False,
                 truncation_policy=dict(mode="tokens", limit=10000), experimental_supported_tools=[])
    catalog_path.write_text(json.dumps({"models": [model]}), encoding="utf-8")
    provider = ('model_providers.swarm_relay={name="Swarm Relay", base_url="' + relay.settings().base_url
                + '", env_key="' + relay.KEY_ENV
                + '", wire_api="responses", supports_websockets=false, request_max_retries=0, stream_max_retries=0}')
    return ["--ignore-user-config", "--no-read-memories", "--web-search", "disabled",
            "-c", "model_catalog_json=" + json.dumps(str(catalog_path), ensure_ascii=False),
            "-c", 'model_provider="swarm_relay"', "-c", provider,
            "-c", 'shell_environment_policy.exclude=["' + relay.KEY_ENV + '"]']
