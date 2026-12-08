"""对拍：邻挂起安全。

甲乙两笔各占机头同时卡纸挂起；放行甲不得误放行乙；
乙的挂起标记、闩、机头态必须原样；两档各跑一遍。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _inkrun import Server, check, run, set_clear_mode, assert_seam_clean


def hang_both(api):
    out = {}
    for head, title in (("head-a", "甲挂起笔"), ("head-b", "乙挂起笔")):
        code, job = api.post("/作业", {"title": title, "head_id": head, "pages": 1})
        jid = job["id"]
        api.post(f"/作业/{jid}/开打")
        out[head] = jid
    # 一次卡纸灯：所有开打中作业按策略挂起
    api.post("/纸道/卡纸", {"jammed": True, "note": "双笔同卡"})
    jobs = {j["id"]: j for j in api.get("/作业")}
    for jid in out.values():
        check(jobs[jid]["status"] == "挂起", f"作业#{jid} 应挂起")
    return out


def case(mode):
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, mode)
        ids = hang_both(api)
        jia, yi = ids["head-a"], ids["head-b"]

        api.post(f"/作业/{jia}/清障放行")

        yi_job = next(j for j in api.get("/作业") if j["id"] == yi)
        check(yi_job["status"] == "挂起", f"[{mode}] 乙不应被甲带出挂起区")
        check(yi_job["hang_cleared"] == 0, f"[{mode}] 乙的挂起标记不应被摘掉")
        yi_lk = next(l for l in api.get("/独占") if l["head_id"] == "head-b")
        check(yi_lk["held"] == 1 and yi_lk["job_id"] == yi,
              f"[{mode}] 乙的独占闩应原样挂着")
        yi_head = next(h for h in api.get("/机头") if h["id"] == "head-b")
        check(yi_head["state"] == "卡纸",
              f"[{mode}] 乙机头态应仍为卡纸，实为{yi_head['state']}")

        # 甲按本档语义落地
        jia_job = next(j for j in api.get("/作业") if j["id"] == jia)
        if mode == "自动回开打":
            check(jia_job["status"] == "开打中", "[自动] 甲应回开打中")
        else:
            check(jia_job["status"] == "挂起" and jia_job["hang_cleared"] == 1,
                  "[重排] 甲应摘标记待回列")

        # 乙再独立放行，仍按同档走通
        code, _ = api.post(f"/作业/{yi}/清障放行")
        check(code == 200, f"[{mode}] 乙应能独立清障放行")
        assert_seam_clean(api, f"邻挂起安全/{mode}")


def case_switch_flips_yi():
    """口改后再对 clear-hang-yi 必须对调：同窗内切档，第二笔按新档走。"""
    with Server() as srv:
        api = srv.api
        set_clear_mode(api, "自动回开打")
        ids = hang_both(api)
        jia, yi = ids["head-a"], ids["head-b"]

        # 甲按自动档放行 → 回开打中
        code, jia_job = api.post(f"/作业/{jia}/清障放行")
        check(code == 200 and jia_job["status"] == "开打中", "切档前甲应按自动档回开打中")

        # 口改：切到必须重排，乙必须对调成重排语义
        set_clear_mode(api, "必须重排")
        code, yi_job = api.post(f"/作业/{yi}/清障放行")
        check(code == 200, "乙放行应成功")
        check(yi_job["status"] == "挂起" and yi_job["hang_cleared"] == 1,
              "切档后乙应按必须重排摘标记，而不是回开打中")
        yi_lk = next(l for l in api.get("/独占") if l["head_id"] == "head-b")
        check(yi_lk["held"] == 0, "切档后乙应释闩")
        yi_head = next(h for h in api.get("/机头") if h["id"] == "head-b")
        check(yi_head["state"] == "空闲", "切档后乙机头应空闲")
        # 甲不受切档影响，仍在开打中
        jia_now = next(j for j in api.get("/作业") if j["id"] == jia)
        check(jia_now["status"] == "开打中", "已放行的甲不应被后来切档改动")
        assert_seam_clean(api, "切档对调乙")

        # 再切回自动档：新挂起笔又按自动档走（双向对调）
        set_clear_mode(api, "自动回开打")
        code, job = api.post("/作业", {"title": "丙新挂笔", "head_id": "head-b", "pages": 1})
        bing = job["id"]
        # 乙机头已空闲且灯已灭，可直接开打丙再挂起
        api.post(f"/作业/{bing}/开打")
        api.post("/纸道/卡纸", {"jammed": True})
        bing_job = next(j for j in api.get("/作业") if j["id"] == bing)
        check(bing_job["status"] == "挂起", "丙应挂起")
        code, bing_after = api.post(f"/作业/{bing}/清障放行")
        check(code == 200 and bing_after["status"] == "开打中",
              "切回自动档后丙应回开打中")
        assert_seam_clean(api, "切回自动档丙")


def main():
    case("自动回开打")
    case("必须重排")
    case_switch_flips_yi()


run(main)
