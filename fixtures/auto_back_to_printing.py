"""对拍：自动回开打档清障放行。

挂起区 clear-hang-jia 清障放行后，作业自动回开打中并继续占机头；
不必点回列；占用可核；合缝一致。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _inkrun import Server, check, make_hung_job, run, set_clear_mode, assert_seam_clean


def main():
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, "自动回开打")
        jid = make_hung_job(api, title="自动回开打笔", head="head-a")

        before = api.get("/独占")
        lk_before = next(l for l in before if l["head_id"] == "head-a")
        check(lk_before["held"] == 1 and lk_before["job_id"] == jid,
              "卡纸挂起期间独占闩应仍挂本作业")

        code, job = api.post(f"/作业/{jid}/清障放行")
        check(code == 200, "清障放行应成功")
        check(job["status"] == "开打中", f"应回开打中，实为{job['status']}")
        check(job["queue_pos"] == 0, "回开打中后位次应归零")
        check(job["hang_cleared"] == 0, "自动档不应留摘标记")

        paper = api.get("/纸道")
        check(paper["jammed"] == 0, "清障后卡纸灯应灭")
        check(paper["sheet_in_path"] == 1, "自动回开打后纸道在途张应仍在")

        lk = next(l for l in api.get("/独占") if l["head_id"] == "head-a")
        check(lk["held"] == 1 and lk["job_id"] == jid,
              "独占闩应继续占机头且仍挂本作业")
        head = next(h for h in api.get("/机头") if h["id"] == "head-a")
        check(head["state"] == "开打中", f"机头态应开打中，实为{head['state']}")

        # 自动档：不回列也能直接收口（开打手可核的占用路径）
        code, fin = api.post(f"/作业/{jid}/收口")
        check(code == 200 and fin["status"] == "已完成", "自动档应能直接收口")
        lk2 = next(l for l in api.get("/独占") if l["head_id"] == "head-a")
        check(lk2["held"] == 0 and lk2["job_id"] is None, "收口后应释闩")

        # 重复放行应被拒
        code2, _ = api.post(f"/作业/{jid}/清障放行", expect_error=True)
        check(code2 == 400, "终态/非挂起作业不能再放行")
        assert_seam_clean(api, "自动回开打")


run(main)
