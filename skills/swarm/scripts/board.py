"""One owner writes snapshots and posts. CLI and HTTP clients share a mailbox."""
from collections import deque
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import time

import approval
import reviews

SKILL = Path(__file__).resolve().parents[1]
ROOT = SKILL.parents[2]
STATE = SKILL / ".state"
FINISHED = {"passed", "reported", "failed", "stopped"}
RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")
MAILBOX_LOCK = "commands.lock"
TEMP_PREFIX = ".swarm-tmp-"


def current():
    name = (STATE / "latest").read_text().strip()
    if STATE.is_symlink() or not RUN_ID.fullmatch(name) or (STATE / name).is_symlink():
        raise ValueError("无效的运行目录")
    return Board(STATE / name)


def replace_text(path, text):
    """Readers always see either the previous complete file or the new one."""
    out = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                      prefix=TEMP_PREFIX, delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def project_lock():
    if STATE.is_symlink():
        raise ValueError("运行目录不能是链接")
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("当前项目已有运行中的 Swarm，请使用 board 查看。") from None
        yield


def interrupted(data):
    if data["status"] in FINISHED:
        return False
    try:
        os.kill(data["pid"], 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def mark_stopped(data):
    data.update(status="stopped", active={}, ended=data["updated"],
                result="上次看板异常退出，下次启动时清理临时数据。")
    for task in [*data["tasks"], *data.get("reviewers", [])]:
        if task["status"] == "running":
            task["status"] = "stopped"


class Board:
    def __init__(self, folder):
        self.path = folder
        self.snapshot = folder / "state.json"
        self.stream = folder / "board.jsonl"
        self.inbox = folder / "commands.json"
        self.events = None
        self._last = None
        self.data = None

    def create(self, data):
        self.path.mkdir(mode=0o700, parents=True)
        # Mark this run before writing any private data, even the first snapshot.
        (self.path / MAILBOX_LOCK).write_text(self.path.name, encoding="ascii")
        for sub in ("logs", "results"):
            (self.path / sub).mkdir(mode=0o700)
        self.stream.touch(mode=0o600)
        self.data = data
        self.events = []  # only the owner of the run appends to board.jsonl
        self.save(data)
        replace_text(self.path.parent / "latest", self.path.name)

    def save(self, data):
        body = json.dumps({k: v for k, v in data.items() if k != "updated"}, ensure_ascii=False)
        if body == self._last:
            return
        data["updated"] = time.time()
        replace_text(self.snapshot, json.dumps(data, ensure_ascii=False))
        self._last = body

    def post(self, sender, body, dest="all"):
        event = dict(id=len(self.events) + 1, ts=time.time(), sender=sender,
                     dest=dest, body=str(body)[:5000])
        # Save member states alongside the message for point-in-time replay.
        event["states"] = {task["id"]: task["status"] for task in self.data["tasks"]}
        event["states"]["coordinator"] = self.data["status"]
        event["states"].update({j["id"]: j["status"] for j in self.data["reviewers"]})
        if self.data["status"] == "paused":
            for name in self.data["active"]:
                event["states"][name] = "paused"
        with self.stream.open("a", encoding="utf-8") as out:
            out.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.events.append(event)

    def read(self, since=None, *, with_events=True):
        if not self.snapshot.exists() and (self.path / "swarm.db").is_file():
            data = self._legacy()
        else:
            data = json.loads(self.snapshot.read_text(encoding="utf-8"))
            if not with_events:
                data["events"] = []
            elif self.events is not None:
                start = -100 if since is None else since
                data["events"] = self.events[start:]
            else:
                with self.stream.open(encoding="utf-8") as stream:
                    lines = deque(stream, maxlen=100 if since is None else None)
                data["events"] = [json.loads(s) for s in lines if s.endswith("\n")]
                if since is not None:
                    data["events"] = data["events"][since:]
        if since is None:
            # Keep status output and workers' prompt context compact.
            data["events"] = [{k: v for k, v in e.items() if k != "states"} for e in data["events"]]
        if self.events is None and interrupted(data):
            mark_stopped(data)
        return data

    def _legacy(self):
        # Old runs are immutable. New runs never import or require sqlite3.
        import sqlite3
        from contextlib import closing
        uri = (self.path / "swarm.db").as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            data = json.loads(db.execute("SELECT body FROM state WHERE id=1").fetchone()[0])
            db.row_factory = sqlite3.Row
            data["events"] = [dict(row) for row in db.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT 100")][::-1]
        return data

    @contextmanager
    def mailbox(self):
        # The lock inode stays fixed while commands.json is atomically replaced.
        # A late client must not recreate files after the board has closed.
        with (self.path / MAILBOX_LOCK).open("r+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield json.loads(self.inbox.read_text(encoding="utf-8")) if self.inbox.exists() else []

    def command(self, action, payload=None, *, approval_args=None):
        with self.mailbox() as rows:
            data = self.read(with_events=False)
            if any(cmd in {"finish", "stop"} for cmd, _ in rows):
                raise ValueError("协作即将结束")
            names = {p["id"] for cmd, p in rows if cmd == "update"}
            self.validate(data, action, payload, names)
            if action == "review":
                if names or any(cmd == "review" and (p["id"] == payload["id"] or p["verdict"]["revise"])
                                for cmd, p in rows):
                    raise ValueError("有待处理的变更或已投票，请查看 status 后再上报")
                payload["verdict"] = reviews.validate(data, payload.pop("report"))
            if action == "scale" and not data["demo"]:
                if any(cmd == "scale" for cmd, _ in rows):
                    raise ValueError("正在调整人数，请等本次调整生效。")
                if not approval.scale(self.path, data, payload, approval_args):
                    return
            rows.append([action, payload])
            replace_text(self.inbox, json.dumps(rows, ensure_ascii=False))

    @staticmethod
    def validate(data, action, payload, names):
        if data["status"] in FINISHED:
            raise ValueError("本次协作已结束")
        live = data.get("live", False)
        allowed = {"send", "open", "stop"}
        allowed.update({"update", "finish", "review"} if live else {"pause", "resume", "scale"})
        if action not in allowed:
            raise ValueError("当前模式不支持该操作")
        judges = {j["id"]: j for j in data["reviewers"]}
        if action == "update" and judges:
            task = next((t for t in data["tasks"] if t["id"] == payload["id"]), None)
            if (not task or payload["model"] != task["role"]["model"]
                    or payload["title"] not in (None, task["title"])):
                raise ValueError("请按原计划上报任务 ID、--model 和标题")
        if action == "review":
            judge = judges.get(payload["id"])
            if (not judge or payload["model"] != judge["role"]["model"]
                    or payload["round"] != data["round"] or data["status"] != "reviewing"
                    or judge["status"] != "pending"):
                raise ValueError("任务未就绪、审查员或轮次不符，或已投票。请先查看 status")
        if action == "scale" and (type(payload) is not int or not 1 <= payload <= data["cap"]):
            raise ValueError("执行员人数应在 1 和本次授权上限之间。超过上限需重新预检和确认。")
        if action == "send":
            names.update(x["id"] for x in data["tasks"])
            names.update(judges)
            if "sender" in payload and (not live or payload["sender"] not in names):
                raise ValueError("请选择通用看板中已注册的成员")
            names.add("all")
            if judges:
                names.add("reviewer")
            if payload["to"] not in names:
                raise ValueError("收件人须为已有成员或 all")
            if not isinstance(payload["text"], str) or not 0 < len(payload["text"].strip()) <= 2000:
                raise ValueError("消息应为 1 至 2000 个字符")

    @contextmanager
    def pending(self):
        if not self.inbox.exists():
            yield []
            return
        with self.mailbox() as rows:
            yield rows
            self.inbox.unlink(missing_ok=True)
