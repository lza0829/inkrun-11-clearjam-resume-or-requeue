"""对拍：清障确认未落就杀 API，挂起区须退回清障前。

三段：
A. 外部写闩占住库（BEGIN IMMEDIATE），清障放行拿不到写锁——请求失败，状态分毫不动；
B. 清障飞行中 SIGKILL 服务进程——单事务未提交，重启同库后挂起区完全回到清障前；
C. 进程内确定性崩溃（放行事务中注入异常）——同样整体回滚，两档各一遍。
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error

sys.path.insert(0, os.path.dirname(__file__))
from _inkrun import (  # noqa: E402
    BACKEND, Server, check, make_hung_job, run, set_clear_mode, snapshot,
)


def fresh_baseline(api):
    snap = snapshot(api)
    hung = [j for j in snap["jobs"] if j["status"] == "挂起"]
    check(len(hung) == 1, f"基线应恰有一笔挂起，实为 {[j['status'] for j in snap['jobs']]}")
    j = hung[0]
    return j["id"], {
        "job_status": j["status"],
        "hang_cleared": j["hang_cleared"],
        "jammed": snap["paper"]["jammed"],
        "head_state": next(h for h in snap["heads"] if h["id"] == j["head_id"])["state"],
        "held": next(l for l in snap["locks"] if l["head_id"] == j["head_id"])["held"],
    }


def assert_rolled_back(api, jid, baseline, where):
    snap = snapshot(api)
    job = next(j for j in snap["jobs"] if j["id"] == jid)
    head = next(h for h in snap["heads"] if h["id"] == job["head_id"])
    lk = next(l for l in snap["locks"] if l["head_id"] == job["head_id"])
    check(job["status"] == baseline["job_status"], f"{where}: 作业态应回滚为{baseline['job_status']}")
    check(job["hang_cleared"] == baseline["hang_cleared"], f"{where}: hang_cleared 应回滚")
    check(snap["paper"]["jammed"] == baseline["jammed"], f"{where}: 卡纸灯应回滚")
    check(head["state"] == baseline["head_state"], f"{where}: 机头态应回滚")
    check(lk["held"] == baseline["held"], f"{where}: 独占闩应回滚")
    check(snap["seam"]["一致"], f"{where}: 回滚后合缝仍撕裂: {snap['seam']['问题']}")


def part_a(mode):
    """写锁占库：放行请求失败，状态不动。"""
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, mode)
        make_hung_job(api, head="head-a")
        jid, baseline = fresh_baseline(api)

        holder = sqlite3.connect(srv.db_path, timeout=0.1)
        try:
            holder.execute("BEGIN IMMEDIATE")  # 占写锁到事务结束
            code, _ = api.post(f"/作业/{jid}/清障放行", expect_error=True)
            check(code >= 400, f"[A/{mode}] 写锁占库时放行应失败，实为{code}")
        finally:
            holder.rollback()
            holder.close()
        assert_rolled_back(api, jid, baseline, f"A/{mode}")


def part_b(mode):
    """飞行中 SIGKILL：请求还在等写锁时杀进程，重启同库，未提交事务整体回滚。"""
    import threading
    import time

    db_dir = tempfile.mkdtemp(prefix="inkrun-die-")
    db_path = os.path.join(db_dir, "inkrun.db")
    with Server(db_path) as srv:
        api = srv.api
        set_clear_mode(api, mode)
        make_hung_job(api, head="head-a")
        jid, baseline = fresh_baseline(api)

        holder = sqlite3.connect(db_path, timeout=0.1)
        holder.execute("BEGIN IMMEDIATE")  # 占写闩，放行事务将阻塞在拿锁阶段
        outcome = {}

        def inflight():
            try:
                outcome["res"] = api.post(
                    f"/作业/{jid}/清障放行", expect_error=True
                )
            except Exception as e:  # 连接被 SIGKILL 掐断
                outcome["err"] = repr(e)

        t = threading.Thread(target=inflight)
        t.start()
        time.sleep(1.0)  # 请求已在服务端排队等锁，即“清障飞行中”
        check(t.is_alive(), "清障请求应仍在飞行（等写锁）")
        srv.proc.kill()  # 杀 API：确认未落
        srv.proc.wait(timeout=5)
        t.join(timeout=10)
        check(not t.is_alive(), "飞行请求应随进程被杀而结束")
        holder.rollback()
        holder.close()

    # 重启同库：挂起区须退回清障前
    with Server(db_path) as srv2:
        api2 = srv2.api
        assert_rolled_back(api2, jid, baseline, f"B/{mode} 重启后")
        code, job = api2.post(f"/作业/{jid}/清障放行")
        check(code == 200, f"[B/{mode}] 回滚后应能重新放行")
        if mode == "自动回开打":
            check(job["status"] == "开打中", "回滚后自动档放行应回开打中")
        else:
            check(job["hang_cleared"] == 1, "回滚后重排档放行应摘标记")


def part_c(mode):
    """进程内确定性崩溃：放行事务中注入异常，单事务回滚（独立崩溃服务+独立库）。"""
    db_dir = tempfile.mkdtemp(prefix="inkrun-crash-")
    db_path = os.path.join(db_dir, "inkrun.db")
    with Server(db_path) as setup:
        api = setup.api
        set_clear_mode(api, mode)
        make_hung_job(api, head="head-a")
        jid, baseline = fresh_baseline(api)
        crash_port = setup.port  # setup 服务退出后，崩溃服务用同一端口

    # 临时 launcher：-I 下 cwd 不入 sys.path，由脚本自行注入 backend 路径，
    # 再把事记写入打崩——崩点落在清障放行事务内部。
    launcher = os.path.join(db_dir, "crash_launcher.py")
    with open(launcher, "w", encoding="utf-8") as f:
        f.write(
            "import sys\n"
            f"sys.path.insert(0, {BACKEND!r})\n"
            "import app.services.spool as sp\n"
            "def boom(*a, **k):\n"
            "    raise RuntimeError('fixture 注入崩溃')\n"
            "sp.log = boom\n"
            "import uvicorn\n"
            f"uvicorn.run('app.main:app', host='127.0.0.1', port={crash_port}, log_level='warning')\n"
        )
    env = dict(os.environ, INKRUN_DB=db_path)
    proc = subprocess.Popen(
        [sys.executable, "-I", launcher],
        cwd=BACKEND, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    from _inkrun import Api
    crash_api = Api(f"http://127.0.0.1:{crash_port}/api")
    try:
        for _ in range(100):
            try:
                crash_api.get("/健康")
                break
            except Exception:
                if proc.poll() is not None:
                    raise RuntimeError("崩溃服务提前退出")
                time.sleep(0.15)
        code, _ = crash_api.post(f"/作业/{jid}/清障放行", expect_error=True)
        check(code >= 400, f"[C/{mode}] 崩溃放行应报错，实为{code}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    # 新进程读同库：崩溃事务已回滚
    with Server(db_path) as verify:
        assert_rolled_back(verify.api, jid, baseline, f"C/{mode}")


def main():
    for mode in ("自动回开打", "必须重排"):
        part_a(mode)
        part_b(mode)
        part_c(mode)


run(main)
