# 清障放行对拍 fixtures

每个脚本自带独立 uvicorn（独立端口、临时 sqlite 库），跑完即停，不依赖外部服务。
只用标准库发 HTTP，被测后端代码与本目录隔离。

## 运行

```bash
# 依赖：/workspace/.venv 内已装 fastapi/uvicorn
/workspace/.venv/bin/python -I fixtures/auto_back_to_printing.py
# 或一次全跑
for f in fixtures/*.py; do case "$f" in *_inkrun*|*README*) ;; *) /workspace/.venv/bin/python -I "$f";; esac; done
```

退出码 0 且打印 `PASS` 即通过；断言失败打印 `FAIL` 并非零退出。

## 各脚本验什么

| 脚本 | 对拍点 |
| --- | --- |
| `auto_back_to_printing.py` | 自动回开打档：放行后回开打中、继续占闩、不必回列，可直接收口 |
| `must_requeue_first.py` | 必须重排档：只摘挂起标记、释闩、机头空闲；回列前开打被拒，回列后才取得到 |
| `start_after_requeue.py` | 重排档完整命运线：清障→回列（位次不插队）→开打→收口，旁观笔不受损 |
| `peer_hang_safe.py` | 邻挂起安全（两档）；含同窗内切档对调 clear-hang-yi，已放行笔不被切档改动 |
| `api_die_mid_clearjam.py` | 清障确认未落：写锁占库失败、飞行中 SIGKILL、事务内注入崩溃，均整体回滚到清障前 |
| `requeue_click_during_clear.py` | 清障飞行中点回列：写事务串行化，两档都不串味，终态合缝干净 |

## 约定与坑

- 全部以 `python -I` 运行；该构建的隔离模式不把 cwd/脚本目录自动入 `sys.path`，
  故脚本自行 `sys.path.insert` 本目录，子服务用 `cwd=backend` + `-m uvicorn` 解析 `app` 包。
- API 是中文路由，urllib 请求行只收 ASCII，`_inkrun.enc` 对路径做百分号编码。
- `_inkrun.py` 是公共辅助（起服、造挂起笔、快照、合缝断言），不是对拍用例。
