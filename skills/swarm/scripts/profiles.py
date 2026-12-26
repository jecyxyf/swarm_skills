"""Reclaim temporary board data and private Chrome profiles under the project lock."""
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sys
import time

import approval
from board import FINISHED, MAILBOX_LOCK, RUN_ID, STATE, TEMP_PREFIX, interrupted

PROFILE = re.compile(r"browser-[a-z0-9_]{8}")
MARKER = ".swarm-profile"


def busy(profile):
    lock = profile / "SingletonLock"
    if lock.is_symlink():
        host, _, pid = os.readlink(lock).rpartition("-")
        if host != socket.gethostname() or not pid.isdigit():
            return True
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            pass
        else:
            return True
    elif lock.exists():
        return True
    if not sys.platform.startswith("linux"):
        return False
    # A browser can already be running before its SingletonLock appears.
    flag = os.fsencode("--user-data-dir=" + str(profile))
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid == os.getuid() and flag in (proc / "cmdline").read_bytes().split(b"\0"):
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue
    return False


def remove_profile(profile, legacy=False):
    run = profile.parent
    if (run.parent != STATE or not RUN_ID.fullmatch(run.name) or
            not PROFILE.fullmatch(profile.name) or profile.resolve() != profile or
            not profile.is_dir() or profile.stat().st_uid != os.getuid()):
        return False
    marker = profile / MARKER
    if marker.is_file() and not marker.is_symlink():
        if marker.read_text() != run.name:
            return False
    elif not (legacy and (profile / "Local State").is_file() and
              (profile / "Default/Preferences").is_file()):
        return False
    if busy(profile):
        return False
    shutil.rmtree(profile)
    return True


def remove_empty(folder):
    try:
        folder.rmdir()
    except OSError as exc:
        if exc.errno not in (errno.ENOTEMPTY, errno.ENOENT, errno.EEXIST):
            raise


def discard_temps(folder):
    for path in folder.glob(TEMP_PREFIX + "*"):
        if path.is_file() and not path.is_symlink():
            path.unlink()


def clear_board(run):
    """Only runs created with a matching mailbox marker opt in to deletion."""
    lock = run / MAILBOX_LOCK
    if not lock.is_file() or lock.is_symlink():
        return
    with lock.open("r+", encoding="ascii") as mailbox:
        fcntl.flock(mailbox, fcntl.LOCK_EX)
        if mailbox.read() != run.name:
            return
        latest = STATE / "latest"
        if latest.is_file() and not latest.is_symlink() and latest.read_text().strip() == run.name:
            latest.unlink()
        for name in ("state.json", "board.jsonl", "commands.json", "worker.json", "reviewer.json", approval.SCALE):
            (run / name).unlink(missing_ok=True)
        discard_temps(run)
        logs = run / "logs"
        if not logs.is_symlink() and logs.is_dir():
            for path in logs.iterdir():
                if (path.suffix in {".input", ".stderr", ".jsonl", ".log"} or
                        path.name.endswith(".models.json")) and not path.is_dir():
                    path.unlink()
            remove_empty(logs)
        # Delivery files and unapplied patches may still be needed after exit.
        results = run / "results"
        if not results.is_symlink():
            remove_empty(results)
        lock.unlink()
    return True


def cleanup(only=None):
    """The project lock excludes active and paused runs, including during shutdown."""
    removed = skipped = cleared = 0
    if only is None:
        (STATE / approval.PENDING).unlink(missing_ok=True)
        discard_temps(STATE)
    for run in (only,) if only is not None else STATE.iterdir():
        if (run.parent != STATE or not RUN_ID.fullmatch(run.name) or run.is_symlink()
                or not run.is_dir() or run.stat().st_uid != os.getuid()):
            continue
        try:
            marker = run / MAILBOX_LOCK
            snapshot = run / "state.json"
            db = run / "swarm.db"
            legacy = not snapshot.exists() and db.is_file() and not db.is_symlink()
            if not legacy and not marker.exists() and snapshot.is_file():
                # Older unmarked runs retain their history.
                if snapshot.is_symlink():
                    continue
                data = json.loads(snapshot.read_text(encoding="utf-8"))
                if data["id"] != run.name or (data["status"] not in FINISHED and not interrupted(data)):
                    continue
            owned = not legacy and clear_board(run)
            if owned:
                cleared += 1
            for profile in run.glob("browser-*"):
                if remove_profile(profile, legacy):
                    removed += 1
                    owned = True
                else:
                    skipped += 1
            if owned:
                remove_empty(run)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError):
            skipped += 1
    return {"removed": removed, "cleared": cleared, "skipped": skipped}


def retire(profile):
    for delay in (.25, .5, 1, 1.5):
        time.sleep(delay)
        try:
            if not profile.exists() or remove_profile(profile):
                return True
        except OSError:
            continue
    return False
