#!/usr/bin/env python3
"""Project-only Swarm entry point."""
import sys
sys.dont_write_bytecode = True

import argparse
import json
import os
import re
import signal
import time
import uuid
from pathlib import Path

import approval
import handbook
from agent import git
import relay
import reviews
import roles
from board import Board, FINISHED, ROOT, SKILL, STATE, current, project_lock
from live import LiveBoard
from profiles import cleanup
from scheduler import Scheduler, DEMO
from server import Dashboard


def positive(value, label, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} 需要至少为 {minimum} 的整数")
    return value


def config(args):
    cfg = json.loads((SKILL / "config.json").read_text())
    for flag, key in (("worker", "workers"), ("reviewer", "reviewer")):
        options = {opt: getattr(args, flag + "_" + opt) for opt in ("model", "reasoning", "service_tier")
                   if getattr(args, flag + "_" + opt, None)}
        cfg[key].update(options)
    positive(cfg["workers"]["max"], "workers.max")
    review = cfg["reviewer"]
    count = review.get("count", 2) if args.reviewers is None else args.reviewers
    review["count"] = positive(count, "reviewer.count", 2)
    positive(cfg["scheduler"]["max_retries"], "max_retries", 0)
    for opt in ("max_review_rounds", "stall_timeout_seconds"):
        positive(cfg["scheduler"][opt], opt)
    return cfg


def plan_for(args):
    if args.command == "demo":
        return DEMO
    if args.plan == "-":
        return json.load(sys.stdin)
    return json.loads(Path(args.plan).read_text())


def normalize(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("goal"), str) or not plan["goal"].strip():
        raise ValueError("缺少目标 goal")
    if not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise ValueError("tasks 必须为非空数组")
    ordered, owners = {}, set()
    for raw in plan["tasks"]:
        if not isinstance(raw, dict) or set(raw) - {
                "id", "title", "brief", "files", "depends_on", "kind", "model", "effort", "service_tier"}:
            raise ValueError("任务仅支持 id、title、brief、files、depends_on、kind、model、effort、service_tier。")
        name = raw["id"]
        if (not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name) or
                name in {"reviewer", "coordinator", "all"} or name.startswith("reviewer-") or name in ordered):
            raise ValueError("任务 ID 重复或不合法 " + str(name))
        kind = raw.get("kind", "complex")
        if not isinstance(kind, str) or kind not in roles.KINDS:
            raise ValueError("任务 kind 只能是 simple、complex、planning 或 review。")
        if any(not isinstance(raw[k], str) or not raw[k].strip()
               for k in ("model", "effort", "service_tier") if k in raw):
            raise ValueError("任务模型、推理强度和速度档位必须是非空文字。")
        deps, files = raw.get("depends_on", []), raw.get("files", [])
        if not isinstance(deps, list) or not set(deps).issubset(ordered):
            raise ValueError(name + " 只能依赖排在前面的任务")
        if not isinstance(files, list):
            raise ValueError("files 必须为文件路径列表")
        for f in files:
            p = Path(f)
            if (not f or p.is_absolute() or ".." in p.parts or p.as_posix() != f or
                    any(part in (".git", ".state") for part in p.parts) or f == "." or
                    f.startswith((":", "-")) or not f.isprintable() or any(c in f for c in "*?[]") or
                    (ROOT / p).resolve() != ROOT / p or (ROOT / p).is_relative_to(SKILL)):
                raise ValueError("请输入安全、明确的项目相对文件路径 " + f)
            if f in owners:
                raise ValueError("同一文件只能分给一名执行员，请合并相关任务 " + f)
            owners.add(f)
        title, brief = raw["title"].strip(), raw["brief"].strip()
        if not title or not brief:
            raise ValueError("任务标题和说明不能为空")
        ancestors = set(deps)
        for dep in deps:
            ancestors.update(ordered[dep]["ancestors"])
        ordered[name] = dict(id=name, kind=kind, title=title, brief=brief, files=files, depends_on=deps,
                             ancestors=sorted(ancestors), status="pending", attempt=0, failures=0, summary="")
    return list(ordered.values())


def start(args):
    cfg = config(args)
    if args.command == "live" and not args.plan:
        if not args.goal.strip():
            raise ValueError("请输入看板目标")
        if args.reviewers is not None or args.reviewer_model:
            raise ValueError("正式验收需要 live --plan，单独 --goal 仅展示进度")
        return run(args, cfg, args.goal, [], False, 0)
    plan = plan_for(args)
    tasks = normalize(plan)
    if args.command == "live":
        return run(args, cfg, plan["goal"], tasks, False, 0, plan)
    writes = any(task["files"] for task in tasks)
    cap = cfg["workers"]["max"]
    default_limit = cap if args.command == "demo" else min(cap, len(tasks))
    limit = default_limit if args.workers is None else positive(args.workers, "--workers")
    if limit > cap:
        raise ValueError("本次人数超过 config.json 中 workers.max")
    return run(args, cfg, plan["goal"], tasks, writes, limit, plan)


def run(args, cfg, goal, tasks, writes, limit, plan=None):
    live = args.command == "live"
    with project_lock():
        branch = "" if live else (git(ROOT, "branch", "--show-current").decode().strip() or "HEAD")
        details = {}
        if live and plan:
            details["acceptance"] = approval.details(plan, "acceptance", "验收标准")
            if any(t["files"] for t in tasks) and handbook.enabled():
                details["likec4"] = True
            roles.resolve(cfg, plan, tasks, external=True)
        elif args.command == "demo":
            cfg["reviewers"] = [dict(id=f"reviewer-{i}", role=dict(model=f"模拟审查模型 {i}"))
                                for i in range(1, cfg["reviewer"]["count"] + 1)]
            details["acceptance"] = ["核实示例输出和独立文件"]
        if args.command in ("start", "check"):
            if args.command == "start" and (not args.plan_id or args.confirm != "执行"):
                raise ValueError("需要先展示方案，等用户单独回复「执行」后再提交 --plan-id 和 --confirm。")
            if set(plan) - {"goal", "tasks", "acceptance", "risks", "candidates"}:
                raise ValueError("计划仅支持 goal、tasks、acceptance、risks、candidates。")
            details = dict(acceptance=approval.details(plan, "acceptance", "验收标准"),
                           risks=approval.details(plan, "risks", "风险及注意事项"),
                           base=git(ROOT, "rev-parse", "--revs-only", "HEAD").decode().strip(),
                           scheduler=cfg["scheduler"])
            if writes and handbook.enabled():
                if not git(ROOT, "ls-files", "--", "docs/architecture/project.json"):
                    raise ValueError("图册尚未纳入 Git，写入工作树无法审查。请先将图册源文件和生成文件纳入项目版本。")
                details["likec4"] = True
            relay_host, reasons, candidates = roles.resolve(cfg, plan, tasks)
            details["model_reasons"] = reasons
            proposal = dict(goal=goal, project=str(ROOT), branch=branch, tasks=tasks,
                            candidates=candidates, relay_host=relay_host,
                            limit=limit, workers=cfg["workers"], reviewers=cfg["reviewers"], **details)
            pending = STATE / approval.PENDING
            if args.command == "check":
                approval.present(pending, proposal, approval.describe(proposal))
                return 0
            if writes and not args.approve_writes:
                raise ValueError("计划包含文件修改。请先确认实际文件范围，再添加 --approve-writes。")
            approval.consume(pending, proposal, args.plan_id, args.confirm)
            details["plan_id"] = args.plan_id
        cleanup()
        uid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        board = Board(STATE / uid)
        data = dict(id=uid, project=ROOT.name, branch=branch, demo=args.command == "demo",
                    pid=os.getpid(), goal=goal, live=live, tasks=tasks, status="starting", writes=writes,
                    created=time.time(), suspended=0, limit=limit, cap=limit, active={}, round=1,
                    review="", tokens=0, workers={} if live else cfg["workers"],
                    reviewers=cfg.get("reviewers", []), result="", **details)
        data["review_items"] = reviews.checklist(tasks, data.get("acceptance", []), data.get("likec4"))
        reviews.reset(data)
        dashboard = None
        try:
            board.create(data)
            dashboard = Dashboard(board, cfg["dashboard"])
            runner = LiveBoard(board, data, dashboard) if live else Scheduler(board, data, cfg, dashboard)
            def stop(*_):
                runner.stop_requested = True
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, stop)
            if args.no_browser:
                print("本机看板（仅本次有效） " + dashboard.url, file=sys.stderr, flush=True)
            else:
                dashboard.show()
            runner.run()
        except Exception as exc:
            data.update(status="failed", ended=time.time(), result=str(exc)[:1000])
            if dashboard:
                board.post("coordinator", data["result"])
                board.save(data)
        finally:
            try:
                if dashboard:
                    time.sleep(1.25)  # Let the browser display the last update.
                    dashboard.close()
            finally:
                if cleanup(board.path)["skipped"]:
                    print("部分临时文件仍在使用或无法清理，下次启动时重试。", file=sys.stderr)
        results = board.path / "results"
        output = dict(id=uid, status=data["status"], result=data["result"],
                      artifacts=str(results) if results.is_dir() else None)
        if data["reviewers"]:
            output.update(round=data["round"], reviewers=data["reviewers"], review_items=data["review_items"])
        print(json.dumps(output, ensure_ascii=False))
        return {"passed": 0, "reported": 0, "stopped": 130}.get(data["status"], 1)


def confirmation_flags(parser):
    parser.add_argument("--plan-id", help="本次预检或增员方案的一次性编号")
    parser.add_argument("--confirm", help="仅在用户对上述方案单独回复「执行」后传入其原话")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="项目内 Swarm 协作与看板")
    sub = parser.add_subparsers(dest="command", required=True)
    relay.register(sub)
    live = sub.add_parser("live", help="单独启动通用看板，无需 Codex")
    source = live.add_mutually_exclusive_group(required=True)
    source.add_argument("--goal", help="仅上报进度，不出具验收结论")
    source.add_argument("--plan", help="正式外部协作计划，含候选模型、任务和验收标准")
    live.add_argument("--reviewers", type=int, help="独立审查员人数，至少 2")
    live.add_argument("--reviewer-model", action="append", help="指定审查模型，可重复")
    live.add_argument("--no-browser", action="store_true", help="只在本机输出看板地址")
    update = sub.add_parser("update", help="向通用看板报告成员和任务进度")
    update.add_argument("id")
    update.add_argument("status", choices=["pending", "running", "blocked", "done", "failed"])
    update.add_argument("note")
    update.add_argument("--title")
    update.add_argument("--model")
    review = sub.add_parser("review", help="为通用看板上报一名审查员的整轮逐项结论")
    review.add_argument("id")
    review.add_argument("--round", type=int, required=True)
    review.add_argument("--model", required=True)
    review.add_argument("--report", required=True, help="JSON 报告文件，或 - 表示标准输入")
    sub.add_parser("finish").add_argument("summary")
    sub.add_parser("cleanup", help="补清已退出看板的临时数据和浏览器缓存")
    for cmd, help_text in (("start", "按已确认的编号和原计划执行"),
                           ("demo", "仅使用模拟数据演示"),
                           ("check", "生成详细方案和一次性编号，不调用模型")):
        p = sub.add_parser(cmd, help=help_text)
        if cmd != "demo":
            p.add_argument("--plan", required=True, help="计划 JSON 路径，或 - 表示标准输入")
        if cmd != "check":
            p.add_argument("--no-browser", action="store_true", help="只在本机输出看板地址")
        p.add_argument("--workers", type=int)
        p.add_argument("--reviewers", type=int, help="独立审查员人数，至少 2")
        if cmd == "start":
            confirmation_flags(p)
            p.add_argument("--approve-writes", action="store_true", help="用户已确认计划中列出的写入范围")
        for role in ("worker", "reviewer"):
            p.add_argument(f"--{role}-model", action="append" if role == "reviewer" else "store",
                           help="本机模型 ID 或 relay:中转模型ID，审查模型可重复指定")
            p.add_argument(f"--{role}-reasoning", f"--{role}-effort", help="默认 auto，优先 xhigh")
            p.add_argument(f"--{role}-service-tier", choices=["auto", "default", "fast", "ultrafast"],
                           help="默认 auto，模型支持 Fast 就开启")
    for name in ("pause", "resume", "stop", "board", "status"):
        sub.add_parser(name)
    scale = sub.add_parser("scale", help="降低并发，或预览并确认增员方案")
    scale.add_argument("count", type=int)
    confirmation_flags(scale)
    msg = sub.add_parser("send")
    msg.add_argument("to")
    msg.add_argument("text")
    msg.add_argument("--from", dest="sender", help="通用看板中发消息的成员 ID")
    args = parser.parse_args()
    if args.command == "models" and args.local:
        return relay.show(roles.local_catalog(), None, args.json, local=True)
    if hasattr(args, "handler"):
        return args.handler(args)
    if args.command == "cleanup":
        with project_lock():
            print(json.dumps(cleanup()))
        return 0
    if args.command in ("start", "demo", "check", "live"):
        return start(args)
    if not (STATE / "latest").is_file():
        raise ValueError("当前没有运行中的看板。任务结束后临时记录会自动清理。")
    board = current()
    state = board.read(with_events=args.command == "status")
    if args.command == "status":
        state.pop("pid", None)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    if state["status"] in FINISHED:
        raise ValueError("协作已结束，请查看启动命令的最终输出。")
    try:
        os.kill(state["pid"], 0)
    except ProcessLookupError:
        raise ValueError("调度进程已退出，下次启动时清理临时数据。") from None
    payload = None
    if args.command == "send":
        payload = {"to": args.to, "text": args.text}
        if args.sender:
            payload["sender"] = args.sender
    if args.command == "update":
        if (not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", args.id) or
                args.id in {"all", "coordinator", "reviewer"} or args.id.startswith("reviewer-")
                or not args.note.strip() or len(args.note) > 5000):
            raise ValueError("请使用小写英文成员 ID 和 1 至 5000 字的进度说明")
        payload = dict(id=args.id, title=args.title, status=args.status, note=args.note, model=args.model)
    if args.command == "review":
        report = json.load(sys.stdin) if args.report == "-" else json.loads(Path(args.report).read_text())
        payload = dict(id=args.id, model=args.model, round=args.round, report=report)
    if args.command == "finish":
        payload = args.summary
    if args.command == "scale":
        board.command("scale", args.count, approval_args=(args.plan_id, args.confirm))
        return 0
    board.command("open" if args.command == "board" else args.command, payload)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, TypeError, AttributeError, OSError, ValueError, RuntimeError) as exc:
        print("Swarm 启动或操作失败，" + str(exc), file=sys.stderr)
        sys.exit(2)
