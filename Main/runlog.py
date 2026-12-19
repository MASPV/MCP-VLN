"""Run directories and logs shared by the CLI and MCP server."""

import json
import re
import sys
import os
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4


RUNS = Path(__file__).resolve().parents[1] / "MainLOG"


def new_run_id():
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:12]


def run_path(run_id):
    if not re.fullmatch(r"[0-9]{8}_[0-9]{6}_[a-f0-9]{12}", run_id):
        raise ValueError("任务 ID 格式不正确。")
    return RUNS / run_id


def save_json(path, data):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


class Tee:
    def __init__(self, console, file, lock):
        self.console = console
        self.file = file
        self.lock = lock
        self.encoding = getattr(console, "encoding", "utf-8")

    def write(self, message):
        with self.lock:
            self.file.write(message)
            self.file.flush()
            return self.console.write(message)

    def flush(self):
        with self.lock:
            self.file.flush()
            self.console.flush()

    def isatty(self):
        return self.console.isatty()


@contextmanager
def run_logging(directory):
    directory.mkdir(parents=True, exist_ok=True)
    lock = Lock()
    with (directory / "run.log").open("a", encoding="utf-8") as file:
        with redirect_stdout(Tee(sys.stdout, file, lock)), redirect_stderr(Tee(sys.stderr, file, lock)):
            yield


@contextmanager
def flight_lock():
    """Prevent two CLI or MCP workers from controlling the same local vehicle."""
    RUNS.mkdir(parents=True, exist_ok=True)
    with (RUNS / ".flight.lock").open("a+b") as file:
        file.seek(0, os.SEEK_END)
        if file.tell() == 0:
            file.write(b"0")
            file.flush()
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("已有导航任务占用无人机。") from None
        yield
