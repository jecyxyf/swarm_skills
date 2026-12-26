"""Independent progress board. External tools own their tasks and processes."""
import time

import reviews


class LiveBoard:
    def __init__(self, board, data, dashboard):
        self.board, self.data, self.ui = board, data, dashboard
        self.stop_requested = False
        self.members = {task["id"]: task for task in data["tasks"]}
        self.judges = {j["id"]: j for j in data["reviewers"]}

    def restart(self, ids):
        reviews.reopen(self.data["tasks"], ids)
        self.data["round"] += 1
        self.data["status"] = "running"
        reviews.reset(self.data)

    def review(self, payload):
        judge = self.judges[payload["id"]]
        judge.update(payload["verdict"])
        self.board.post(judge["id"], judge["summary"])
        if judge["revise"]:
            self.data["review"] = reviews.feedback([judge])
            for tid in judge["revise"]:
                self.board.post(judge["id"], self.data["review"], tid)
            self.restart(set(judge["revise"]))

    def conclude(self, message):
        d = self.data
        if not self.members or any(t["status"] != "done" for t in d["tasks"]):
            d.update(status="failed", result="仍有未完成的任务，不能交付。")
        elif not self.judges:
            d.update(status="reported", result="进度已上报，未进行开发验收。" + message)
        elif not reviews.unanimous(d):
            d.update(status="failed", result="未获全体审查员逐项一致通过，不能交付。")
        else:
            d.update(status="passed", result=message, review=reviews.feedback(self.judges.values()))

    def update(self, report):
        name, status, note = report["id"], report["status"], report["note"]
        task = self.members.get(name)
        if self.judges and self.data["status"] == "reviewing":
            self.restart({name})
        if task is None:
            task = dict(id=name, title=name, brief=note, status="pending", model="",
                        summary="", files=[], depends_on=[], attempt=0)
            self.members[name] = task
            self.data["tasks"].append(task)
        if status == "running" and task["status"] != "running":
            task["attempt"] += 1
            task["started"] = time.time()
        task.update(status=status, summary=note, title=report["title"] or task["title"],
                    model=report["model"] or task.get("model", ""))
        if self.judges and all(t["status"] == "done" for t in self.members.values()):
            self.data["status"] = "reviewing"
        self.board.post(name, note)

    def run(self):
        d = self.data
        d["status"] = "running"
        self.board.post("coordinator", d["goal"])
        while not self.stop_requested:
            # Publish new member IDs before releasing the mailbox to the
            # next client, including an immediate "send --from" after "update".
            with self.board.pending() as rows:
                for action, payload in rows:
                    if action == "stop":
                        self.stop_requested = True
                        break
                    if action == "finish":
                        self.conclude(payload)
                        self.stop_requested = True
                        break
                    if action == "update":
                        self.update(payload)
                    elif action == "review":
                        self.review(payload)
                    elif action == "send":
                        self.board.post(payload.get("sender", "coordinator"), payload["text"], payload["to"])
                    elif action == "open":
                        self.ui.show()
                d["active"] = {t["id"]: dict(note=t["summary"], elapsed=int(time.time() - t["started"]))
                               for t in d["tasks"] if t["status"] == "running"}
                if self.stop_requested:
                    self.finish()
                    return
                self.board.save(d)
            time.sleep(.2)
        self.finish()

    def finish(self):
        d = self.data
        if d["status"] in ("running", "reviewing"):
            d.update(status="stopped", result="看板已停止，外部任务由各自的工具管理。")
        for task in d["tasks"]:
            if task["status"] == "running":
                task["status"] = "stopped"
        d.update(active={}, ended=time.time())
        self.board.post("coordinator", d["result"])
        self.board.save(d)
