import { useEffect, useState } from "react";
import { api } from "../api";

const CLEAR_MODES = ["自动回开打", "必须重排"];

export default function Jam() {
  const [paper, setPaper] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [jamFate, setJamFate] = useState("卡纸挂起");
  const [clearMode, setClearMode] = useState("自动回开打");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  async function refresh() {
    const [p, pol, j] = await Promise.all([api.paper(), api.policy(), api.jobs()]);
    setPaper(p);
    setPolicy(pol);
    setJobs(j);
    setJamFate(pol.jam_fate);
    setClearMode(pol.clear_mode || "自动回开打");
  }

  useEffect(() => {
    refresh().catch((e) => setErr(e.message));
  }, []);

  async function saveFate() {
    setErr("");
    try {
      const next = await api.savePolicy({
        exclusive_mode: policy.exclusive_mode,
        jam_fate: jamFate,
        cancel_releases: !!policy.cancel_releases,
        requeue_front: !!policy.requeue_front,
        clear_mode: clearMode,
      });
      setPolicy(next);
      setClearMode(next.clear_mode);
      setMsg("卡纸命运与清障放行档位已保存");
    } catch (ex) {
      setErr(ex.message);
    }
  }

  async function toggle(jammed) {
    setErr("");
    setMsg("");
    setBusy(jammed ? "jam" : "clear");
    try {
      const p = await api.jam({ jammed, note: jammed ? "操作员报卡纸" : "操作员清卡" });
      setPaper(p);
      setMsg(jammed ? "已报卡纸" : "卡纸灯已灭，挂起作业请在下方清障放行");
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy("");
    }
  }

  async function release(id) {
    setErr("");
    setMsg("");
    setBusy(`release-${id}`);
    try {
      await api.clearRelease(id);
      setMsg(`作业#${id} 已按「${clearMode}」放行`);
      await refresh();
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy("");
    }
  }

  const hung = jobs.filter((j) => j.status === "挂起");

  return (
    <>
      <h2>卡纸灯 · 挂起区</h2>
      <p className="lead">
        卡纸时开打中作业按策略挂起或作废。清障放行有两档，不可串：自动回开打（继续占机头）或必须重排（摘标记后须回列）。
      </p>
      <div className="panel">
        <p>
          纸道：{paper ? (paper.jammed ? "卡纸" : "畅通") : "…"} · {paper?.note}
        </p>
        <div className="row">
          <label>
            卡纸命运
            <select value={jamFate} onChange={(e) => setJamFate(e.target.value)}>
              <option value="卡纸挂起">卡纸挂起</option>
              <option value="卡纸作废">卡纸作废</option>
            </select>
          </label>
          <button type="button" className="ghost" onClick={saveFate} disabled={!!busy}>
            保存命运
          </button>
          <button type="button" onClick={() => toggle(true)} disabled={!!busy}>
            报卡纸
          </button>
          <button type="button" className="ghost" onClick={() => toggle(false)} disabled={!!busy}>
            清卡
          </button>
        </div>
      </div>

      <div className="panel">
        <h3 style={{ marginTop: 0, fontFamily: "var(--display)" }}>清障放行选择</h3>
        <div className="row">
          <label>
            清障放行档位
            <select value={clearMode} onChange={(e) => setClearMode(e.target.value)}>
              {CLEAR_MODES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="ghost" onClick={saveFate} disabled={!!busy}>
            保存档位
          </button>
        </div>
        <p className="lead" style={{ marginBottom: 8 }}>
          {clearMode === "自动回开打"
            ? "放行后作业直接回开打中并继续占机头，不必点回列。"
            : "放行只摘挂起标记、释独占；须到重排队回列后，开打手才取得到。"}
        </p>
        <table>
          <thead>
            <tr>
              <th>编号</th>
              <th>标题</th>
              <th>机头</th>
              <th>挂起标记</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {hung.map((j) => (
              <tr key={j.id}>
                <td>{j.id}</td>
                <td>{j.title}</td>
                <td>{j.head_id}</td>
                <td>{j.hang_cleared ? "已摘标记·待回列" : "挂起待清"}</td>
                <td>
                  <button
                    type="button"
                    onClick={() => release(j.id)}
                    disabled={!!busy || !!j.hang_cleared}
                  >
                    清障放行
                  </button>
                </td>
              </tr>
            ))}
            {!hung.length && (
              <tr>
                <td colSpan={5}>挂起区没有作业</td>
              </tr>
            )}
          </tbody>
        </table>
        {msg && <p className="okmsg">{msg}</p>}
        {err && <p className="msg">{err}</p>}
      </div>
    </>
  );
}
