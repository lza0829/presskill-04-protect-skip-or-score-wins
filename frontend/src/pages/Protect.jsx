import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Protect() {
  const [data, setData] = useState(null);
  const [cands, setCands] = useState([]);
  const [procId, setProcId] = useState("");
  const [reason, setReason] = useState("临时护名");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const load = async () => {
    try {
      const [p, c] = await Promise.all([api("/护名"), api("/候选")]);
      setData(p); setCands(c.候选 || []);
      if (!procId && c.候选?.length) setProcId(String(c.候选[0].id));
    } catch (e) { setErr(String(e.message || e)); }
  };
  useEffect(() => { load(); }, []);
  const add = async () => {
    try {
      await api("/护名", { method: "POST", body: JSON.stringify({ proc_id: Number(procId), reason }) });
      load();
    } catch (e) { setErr(String(e.message || e)); }
  };
  const toggle = async (id, active) => {
    try {
      await api("/护名/切换", { method: "POST", body: JSON.stringify({ id, active }) });
      load();
    } catch (e) { setErr(String(e.message || e)); }
  };
  const setMode = async (mode) => {
    try {
      setErr("");
      const r = await api("/护名/裁决", { method: "POST", body: JSON.stringify({ mode }) });
      setMsg(`裁决 ${r.裁决}`);
      load();
    } catch (e) { setErr(String(e.message || e)); }
  };
  const mode = data?.裁决 || "护名赢";
  const procName = cands.find((c) => String(c.id) === String(procId))?.name;
  return (
    <div>
      <h1>护名</h1>
      <p className="lead">不可杀名单与临时护名。护名裁决一次只听一种：护名赢则有效护名必挡处决、候选沉底；分赢则护名只作旁注。</p>
      {err && <div className="err">{err}</div>}
      {msg && <div className="muted">{msg}</div>}
      <div className="card" style={{ marginBottom: 12 }}>
        <h2>裁决</h2>
        <div className="row" style={{ alignItems: "center" }}>
          <span className={mode === "护名赢" ? "ok" : "muted"}>护名赢</span>
          <button className="ghost" onClick={() => setMode("护名赢")} disabled={mode === "护名赢"}>听护名</button>
          <span className={mode === "分赢" ? "ok" : "muted"}>分赢</span>
          <button className="ghost" onClick={() => setMode("分赢")} disabled={mode === "分赢"}>听分</button>
          <span className="muted">当前 {mode}</span>
        </div>
      </div>
      <div className="row">
        <select value={procId} onChange={(e) => setProcId(e.target.value)}>
          {cands.map((c) => <option key={c.id} value={c.id}>{c.id} {c.name}</option>)}
        </select>
        <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="护名原因原文" />
        <button className="primary" onClick={add}>加入护名</button>
        <button onClick={load}>刷新</button>
      </div>
      <div className="card">
        <table>
          <thead><tr><th>ID</th><th>进程</th><th>原因</th><th>有效</th><th>到期</th><th></th></tr></thead>
          <tbody>
            {(data?.护名 || []).map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>{r.proc_name}</td><td>{r.reason}</td><td>{r.active}</td><td>{r.expires_at || "-"}</td>
                <td><button onClick={() => toggle(r.id, r.active === "是" ? "否" : "是")}>{r.active === "是" ? "停用" : "启用"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {procName && <div className="muted" style={{ marginTop: 8 }}>护名原因原文与进程名并排：{procName} · {reason}</div>}
    </div>
  );
}
