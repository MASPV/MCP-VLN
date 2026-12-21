"""Shared task supervisor. Only the worker imports flight and vision packages."""

import json
import math
import os
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
from threading import Lock
if __package__:
    from . import runlog
    from .language import MIN_STANDOFF_M
    from .runlog import new_run_id, run_path, save_json
else:
    import runlog
    from language import MIN_STANDOFF_M
    from runlog import new_run_id, run_path, save_json


ROOT = Path(__file__).resolve().parent


class ControlBusy(ValueError):
    """Another controller owns the shared simulator."""


@contextmanager
def dispatch_lock():
    """Serialize launches and manual operations in processes using this checkout."""
    runlog.RUNS.mkdir(parents=True, exist_ok=True)
    with (runlog.RUNS / ".dispatch.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError) as exc:
            raise ControlBusy("模拟器正在切换或无人机正在执行其他操作，请稍后重试。") from exc
        yield


def worker_alive(pid):
    if os.name == "nt":
        import _winapi
        try:
            handle = _winapi.OpenProcess(0x100000, False, pid)
        except PermissionError:
            return True
        except OSError:
            return False
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def shared_id():
    try:
        info = json.loads((runlog.RUNS / ".current.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    task_id = info["task_id"]
    run_path(task_id)  # validate before using a record written by another process
    return task_id if worker_alive(info["pid"]) else None


class Tasks:
    def __init__(self, python=sys.executable, env=None):
        self.python = str(python)
        self.env = env
        self.lock = Lock()
        self.active = None

    def current_id(self):
        with self.lock:
            if self.active is not None and self.active[1].poll() is None:
                return self.active[0]
        return None

    def start(self, instruction, target_profile=None, cloud_budget=8, device="auto", map_prior=None,
              auto_map_prior=True, navigation_mode="open", standoff_m=None):
        instruction = instruction.strip()
        if not 1 <= len(instruction) <= 1000:
            raise ValueError("请输入 1 到 1000 字的单地标指令。")
        if not 0 <= cloud_budget <= 100:
            raise ValueError("云端请求上限应在 0 到 100 之间。")
        if map_prior is not None and not 1 <= len(map_prior.strip()) <= 200:
            raise ValueError("地点先验须为 1 到 200 字的地名、地址或编号。")
        if map_prior is not None and not auto_map_prior:
            raise ValueError("手动指定地点和关闭地点检索只能选一项。")
        if navigation_mode == "map_only" and (not auto_map_prior or target_profile is not None):
            raise ValueError("地图直达需要启用地图目录，且不使用视觉测试类别 target_profile。")
        if standoff_m is not None and (not math.isfinite(standoff_m) or standoff_m < MIN_STANDOFF_M):
            raise ValueError(f"悬停距离须至少为 {MIN_STANDOFF_M:g} 米。")
        with dispatch_lock(), self.lock:
            owner = self.active[0] if self.active and self.active[1].poll() is None else shared_id()
            if owner:
                return {"accepted": False, "active_task_id": owner, "reason": "vehicle_busy"}
            run_id = new_run_id()
            directory = run_path(run_id)
            directory.mkdir(parents=True, exist_ok=False)
            save_json(directory / "status.json", {"phase": "queued"})
            command = [
                self.python, "-X", "utf8", "-u", str(ROOT / "main.py"), "--mode", navigation_mode,
                "--instruction", instruction, "--no-preview", "--run-id", run_id,
                "--cloud-budget", str(cloud_budget), "--device", device,
            ]
            if target_profile is not None:
                command.extend(("--target", target_profile))
            if map_prior is not None:
                command.extend(("--map-prior", map_prior.strip()))
            if not auto_map_prior:
                command.append("--no-map-prior")
            if standoff_m is not None:
                command.extend(("--standoff", str(standoff_m)))
            try:
                with (directory / "worker.log").open("wb") as log:
                    worker = subprocess.Popen(
                        command, cwd=ROOT.parent, env=self.env, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
            except OSError:
                save_json(directory / "result.json", {"status": "error", "message": "无法启动任务进程。"})
                raise
            self.active = run_id, worker
            try:
                save_json(runlog.RUNS / ".current.json", {"task_id": run_id, "pid": worker.pid})
            except OSError:
                (directory / "cancel.request").touch()
                raise
            return {"accepted": True, "task_id": run_id, "phase": "queued"}

    def status(self, task_id):
        path = run_path(task_id)
        if not path.is_dir():
            return {"task_id": task_id, "phase": "unknown"}
        status_file = path / "status.json"
        result_file = path / "result.json"
        status = json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else {}
        if result_file.exists():
            result = json.loads(result_file.read_text(encoding="utf-8"))
            return {"task_id": task_id, "phase": "finished", "status": result["status"],
                    "message": result.get("message"), "result_file": str(result_file),
                    "navigation_mode": result.get("mode"),
                    "map_lookup": result.get("map_lookup"),
                    "final_standoff_m": result.get("final_standoff_m"),
                    "arrival_method": result.get("arrival_method"),
                    "final_map_distance_m": result.get("final_map_distance_m"),
                    "run_log": str(path / "run.log")}
        with self.lock:
            if self.active is not None and self.active[0] == task_id:
                exit_code = self.active[1].poll()
                if exit_code is not None:
                    return {"task_id": task_id, "phase": "finished", "status": "worker_exited",
                            "exit_code": exit_code, "run_log": str(path / "worker.log")}
        return {"task_id": task_id, **status, "cancel_requested": (path / "cancel.request").exists()}

    def cancel(self, task_id):
        path = run_path(task_id)
        with self.lock:
            if self.active is None or self.active[0] != task_id or self.active[1].poll() is not None:
                return {"task_id": task_id, "requested": False, "reason": "task_not_running"}
            (path / "cancel.request").touch()
        return {"task_id": task_id, "requested": True}
