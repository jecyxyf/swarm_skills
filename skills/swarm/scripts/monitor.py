"""Pause and timeout accounting uses the monotonic clock."""
import signal
import time


class Monitor:
    def __init__(self, timeout):
        self.timeout = timeout
        self.paused_at = None

    def pause(self, jobs):
        if self.paused_at is None:
            self.paused_at = time.monotonic()
            for job in jobs:
                job.signal(signal.SIGSTOP)

    def resume(self, jobs):
        if self.paused_at is not None:
            delay = time.monotonic() - self.paused_at
            for job in jobs:
                job.started += delay
                job.last += delay
                job.signal(signal.SIGCONT)
            self.paused_at = None
            return delay
        return 0

    def check(self, job):
        silent = time.monotonic() - job.last
        if silent > self.timeout:
            raise TimeoutError(f"连续 {int(silent)} 秒未收到进程事件")
