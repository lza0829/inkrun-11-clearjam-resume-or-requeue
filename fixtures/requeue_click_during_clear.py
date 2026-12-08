"""对拍：清障飞行中点回列，不得与口档对打。

写事务 BEGIN IMMEDIATE 串行化：清障放行与重排队必有先后，
无论谁先，最终状态都必须落在口档语义上且合缝干净；
回列决不能把自动档拖成重排、也不能把重排档偷偷送回开打中。
两档各跑多轮。
"""
import os
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
from _inkrun import (  # noqa: E402
    Server, check, make_hung_job, run, set_clear_mode,
)


def round_trip(mode: str, clear_first: bool):
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, mode)
        jid = make_hung_job(api, head="head-a")

        holder = sqlite3.connect(srv.db_path, timeout=0.1)
        results = {}

        def do_clear():
            try:
                results["clear"] = api.post(f"/作业/{jid}/清障放行", expect_error=True)
            except Exception as e:  # 串行化下等锁或 500，都算没对打成脏态
                results["clear"] = ("EXC", repr(e))

        def do_requeue():
            try:
                results["requeue"] = api.post(f"/作业/{jid}/重排队", expect_error=True)
            except Exception as e:
                results["requeue"] = ("EXC", repr(e))

        t_clear = threading.Thread(target=do_clear)
        t_requeue = threading.Thread(target=do_requeue)
        try:
            holder.execute("BEGIN IMMEDIATE")  # 占闩：两笔都堵在写锁前，形成飞行中并发
            if clear_first:
                t_clear.start()
                t_requeue.start()
            else:
                t_requeue.start()
                t_clear.start()
            import time
            time.sleep(0.4)  # 等两笔都挂在写锁上
        finally:
            holder.rollback()  # 放闩：SQLite 按等待顺序逐个串行放行
            holder.close()
        t_clear.join(timeout=15)
        t_requeue.join(timeout=15)
        check(not t_clear.is_alive() and not t_requeue.is_alive(), "并发两笔都应在超时前落定")

        jobs = {j["id"]: j for j in api.get("/作业")}
        locks = {l["head_id"]: l for l in api.get("/独占")}
        heads = {h["id"]: h for h in api.get("/机头")}
        seam = api.get("/合缝")
        check(seam["一致"], f"[{mode}] 并发后合缝撕裂: {seam['问题']}")

        job = jobs[jid]
        lk = locks["head-a"]
        head = heads["head-a"]

        if mode == "自动回开打":
            # 自动档不能被回列串味：最终要么开打中保闩，要么已在排队列（清障先成、回列被状态拒）
            if job["status"] == "开打中":
                check(lk["held"] == 1 and lk["job_id"] == jid, "[自动] 开打中应保闩")
                check(head["state"] == "开打中", "[自动] 机头应开打中")
                check(job["hang_cleared"] == 0, "[自动] 不应留摘标记")
            else:
                check(job["status"] == "排队", f"[自动] 非开打中则应在排队列，实为{job['status']}")
                check(lk["held"] == 0, "[自动] 回列成功后应释闩")
                check(head["state"] == "空闲", "[自动] 回列成功后机头应空闲")
        else:
            # 重排档：清障成功后作业是摘标记挂起，回列必随后成功；不允许自动回开打
            check(job["status"] == "排队",
                  f"[重排] 串行落定后应已回列排队，实为{job['status']}")
            check(job["hang_cleared"] == 0, "[重排] 回列后摘标记应复位")
            check(lk["held"] == 0 and lk["job_id"] is None, "[重排] 不应占闩")
            check(head["state"] == "空闲", "[重排] 机头应空闲")

        # 无论谁先谁后，回列成功后开打必须走正常路径（先熄灯）
        if job["status"] == "排队":
            api.post("/纸道/卡纸", {"jammed": False, "note": "并发收尾熄灯"})
            code, started = api.post(f"/作业/{jid}/开打")
            check(code == 200 and started["status"] == "开打中", "回列后应能正常开打")


def main():
    for mode in ("自动回开打", "必须重排"):
        for clear_first in (True, False):
            for _ in range(3):
                round_trip(mode, clear_first)


run(main)
