"""对拍：必须重排档清障放行。

清障后不在开打中：只摘挂起标记、释独占、机头空闲；
须走回列重排后，开打手才取得到；回列前直接开打必须被拒。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _inkrun import Server, check, make_hung_job, run, set_clear_mode, assert_seam_clean


def main():
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, "必须重排")
        jid = make_hung_job(api, title="必须重排笔", head="head-a")

        code, job = api.post(f"/作业/{jid}/清障放行")
        check(code == 200, "清障放行应成功")
        check(job["status"] == "挂起", f"档位下作业仍在挂起区，实为{job['status']}")
        check(job["hang_cleared"] == 1, "挂起标记应被摘掉（hang_cleared=1）")

        lk = next(l for l in api.get("/独占") if l["head_id"] == "head-a")
        check(lk["held"] == 0 and lk["job_id"] is None, "必须重排档应释独占闩")
        head = next(h for h in api.get("/机头") if h["id"] == "head-a")
        check(head["state"] == "空闲", f"机头应空闲，实为{head['state']}")
        paper = api.get("/纸道")
        check(paper["jammed"] == 0, "清障后卡纸灯应灭")

        # 开打手取不到：直接开打必须 400
        code, _ = api.post(f"/作业/{jid}/开打", expect_error=True)
        check(code == 400, "摘标记但未回列，开打必须被拒")

        # 重复放行应被拒
        code, _ = api.post(f"/作业/{jid}/清障放行", expect_error=True)
        check(code == 400, "已摘标记的作业不能重复放行")

        # 回列
        code, requeued = api.post(f"/作业/{jid}/重排队")
        check(code == 200 and requeued["status"] == "排队", "应能重回假脱机")
        check(requeued["hang_cleared"] == 0, "回列后摘标记应复位")
        check(requeued["queue_pos"] >= 1, "回列后应有队列位次")

        # 回列后开打手才取得到
        code, started = api.post(f"/作业/{jid}/开打")
        check(code == 200 and started["status"] == "开打中", "回列后应能开打")
        lk2 = next(l for l in api.get("/独占") if l["head_id"] == "head-a")
        check(lk2["held"] == 1 and lk2["job_id"] == jid, "开打后应重新落闩")
        assert_seam_clean(api, "必须重排")


run(main)
