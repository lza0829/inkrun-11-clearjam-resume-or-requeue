"""印程清障放行 fixtures 公共辅助。

只用标准库；每个脚本起独立 uvicorn（独立端口、临时 sqlite 库），
跑完即停。脚本目录与被测代码隔离，全部以 `python -I` 运行。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

BACKEND = "/workspace/backend"
VENV_PY = "/workspace/.venv/bin/python"


def enc(path: str) -> str:
    """urllib 请求行只能是 ASCII：逐段百分号编码中文路由，保留 / ? & = 等。"""
    return urllib.parse.quote(path, safe="/?&=.")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base: str):
        self.base = base

    def call(self, method: str, path: str, body=None, expect_error: bool = False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + enc(path), data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                payload = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                payload = {"detail": raw}
            if not expect_error:
                raise AssertionError(f"{method} {path} 意外失败 {e.code}: {payload}")
            return e.code, payload

    def get(self, path):
        return self.call("GET", path)[1]

    def post(self, path, body=None, expect_error=False):
        return self.call("POST", path, body, expect_error)

    def put(self, path, body=None, expect_error=False):
        return self.call("PUT", path, body, expect_error)


class Server:
    def __init__(self, db_path: str | None = None):
        self.port = free_port()
        if db_path:
            self.db_path = db_path
            self.db_dir = os.path.dirname(db_path)
        else:
            self.db_dir = tempfile.mkdtemp(prefix="inkrun-fixture-")
            self.db_path = os.path.join(self.db_dir, "inkrun.db")
        self.proc = None
        self.api = Api(f"http://127.0.0.1:{self.port}/api")

    def start(self):
        # -I 隔离模式忽略 PYTHONPATH 且不把 cwd/脚本目录自动入 sys.path；
        # 但 -m 解析会以 cwd 为 sys.path[0]，故用 cwd=backend + -m uvicorn
        env = dict(os.environ, INKRUN_DB=self.db_path)
        self.proc = subprocess.Popen(
            [VENV_PY, "-I", "-m", "uvicorn", "app.main:app",
             "--host", "127.0.0.1", "--port", str(self.port),
             "--log-level", "warning"],
            cwd=BACKEND, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        deadline = time.time() + 20
        health = f"http://127.0.0.1:{self.port}/api" + enc("/健康")
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(health, timeout=3) as r:
                    if r.status == 200:
                        return self
            except Exception:
                pass
            if self.proc.poll() is not None:
                out = self.proc.stdout.read() if self.proc.stdout else ""
                raise RuntimeError(f"服务提前退出:\n{out}")
            time.sleep(0.15)
        self.stop()
        raise RuntimeError("服务启动超时")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


def check(cond: bool, msg: str):
    if not cond:
        raise AssertionError(msg)


def set_clear_mode(api: Api, mode: str):
    pol = api.get("/策略")
    code, next_pol = api.put("/策略", {**pol, "clear_mode": mode})
    check(code == 200 and next_pol["clear_mode"] == mode, f"清障档位切到{mode}失败")
    return next_pol


def make_hung_job(api: Api, title: str = "挂起笔", head: str = "head-a") -> int:
    """入队→开打→报卡纸，返回挂起作业号；卡纸灯亮、机头卡纸。"""
    code, job = api.post("/作业", {"title": title, "head_id": head, "pages": 2})
    jid = job["id"]
    api.post(f"/作业/{jid}/开打")
    api.post("/纸道/卡纸", {"jammed": True, "note": "fixture 报卡纸"})
    job = api.get("/作业")
    row = next(j for j in job if j["id"] == jid)
    check(row["status"] == "挂起", f"作业#{jid} 应挂起，实为{row['status']}")
    return jid


def snapshot(api: Api):
    return {
        "jobs": api.get("/作业"),
        "locks": api.get("/独占"),
        "heads": api.get("/机头"),
        "paper": api.get("/纸道"),
        "seam": api.get("/合缝"),
    }


def assert_seam_clean(api: Api, where: str):
    seam = api.get("/合缝")
    check(seam["一致"], f"{where} 合缝撕裂: {seam['问题']}")


def run(main_fn):
    try:
        main_fn()
    except AssertionError as e:
        print(f"FAIL {os.path.basename(sys.argv[0])}: {e}")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR {os.path.basename(sys.argv[0])}: {type(e).__name__}: {e}")
        sys.exit(2)
    print(f"PASS {os.path.basename(sys.argv[0])}")
