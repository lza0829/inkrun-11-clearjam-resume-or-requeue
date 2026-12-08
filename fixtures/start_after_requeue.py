"""对拍：必须重排档走完回列后再开打、收口的完整命运线。

清障→回列→开打→收口，逐段核队列位次、独占闩、机头态、纸道与合缝。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _inkrun import Server, check, make_hung_job, run, set_clear_mode, assert_seam_clean


def main():
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, "必须重排")
        jid = make_hung_job(api, title="回列再开笔", head="head-b")

        # 再入一笔队尾作业，验证回列位次而不是直接抢机头
        code, other = api.post("/作业", {"title": "队尾旁观笔", "head_id": "head-b", "pages": 1})
        other_id = other["id"]

        api.post(f"/作业/{jid}/清障放行")
        mid = next(j for j in api.get("/作业") if j["id"] == jid)
        check(mid["status"] == "挂起" and mid["hang_cleared"] == 1, "放行后应摘标记待回列")

        # 回列：旁观笔先在列，本笔排其后
        code, requeued = api.post(f"/作业/{jid}/重排队")
        check(code == 200 and requeued["status"] == "排队", "回列应成功")
        rows = sorted((j for j in api.get("/作业") if j["status"] == "排队"),
                      key=lambda j: j["queue_pos"])
        ids_in_order = [j["id"] for j in rows]
        check(other_id in ids_in_order and jid in ids_in_order, "两笔都应在排队列")
        check(ids_in_order.index(other_id) < ids_in_order.index(jid),
              "默认排到队尾，回列笔不应插队到旁观笔前")

        # 开打（机头空闲、卡纸灯灭才允许）
        code, started = api.post(f"/作业/{jid}/开打")
        check(code == 200 and started["status"] == "开打中", "回列后开打应成功")
        lk = next(l for l in api.get("/独占") if l["head_id"] == "head-b")
        check(lk["held"] == 1 and lk["job_id"] == jid, "开打应落本作业独占闩")
        head = next(h for h in api.get("/机头") if h["id"] == "head-b")
        check(head["state"] == "开打中", "机头应开打中")
        assert_seam_clean(api, "回列后开打")

        # 收口
        code, fin = api.post(f"/作业/{jid}/收口")
        check(code == 200 and fin["status"] == "已完成", "收口应成功")
        lk2 = next(l for l in api.get("/独占") if l["head_id"] == "head-b")
        check(lk2["held"] == 0, "收口应释闩")
        head2 = next(h for h in api.get("/机头") if h["id"] == "head-b")
        check(head2["state"] == "空闲", "收口后机头应空闲")

        # 旁观笔仍完好在列，未被清障/回列误伤
        watcher = next(j for j in api.get("/作业") if j["id"] == other_id)
        check(watcher["status"] == "排队", "旁观笔应仍在排队列")
        assert_seam_clean(api, "收口后")


run(main)
