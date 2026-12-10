import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

// 右侧索引：避开纹深左栏 / 热格顶栏步骤条句式
const NAV = [
  ["/", "时序总册"],
  ["/hline", "行距刻度"],
  ["/vline", "场距刻度"],
  ["/sync", "同步脉宽"],
  ["/porch", "消隐肩宽"],
  ["/window", "有效窗格"],
  ["/coords", "坐标校尺"],
  ["/synth", "综合净室"],
  ["/dual", "双册对读"],
  ["/neighbor", "邻签禁串"],
  ["/suite", "通关总页"],
  ["/guide", "使用须知"],
];

function Panel({ title, data, err, busy, onRefresh, extra }) {
  return (
    <section className="panel">
      <div className="panel-tools">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">本项过关</span>}
      {data?.ok === false && <span className="chip bad">本项未过</span>}
      {data?.adopt_side_label && (
        <span className="chip side" title="双肩采纳侧（听边）：肩宽页/窗格/校尺/总页同认">
          采纳侧 {data.adopt_side} · {data.adopt_side_label}
        </span>
      )}
      <h2>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}
      {data?.report && <pre className="memo">{data.report}</pre>}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function useUi(path, method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method]);
  return { data, err, busy, load };
}

function Page({ title, path, method = "GET", runLabel }) {
  const { data, err, busy, load } = useUi(path, method);
  return (
    <Panel
      title={title}
      data={data}
      err={err}
      busy={busy}
      onRefresh={method === "GET" ? load : undefined}
      extra={
        method === "POST" ? (
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "执行中…" : runLabel || "执行"}
          </button>
        ) : null
      }
    />
  );
}

// 双肩采纳侧控制台：在「消隐肩宽」页切换 line（听行肩）/ frame（听场肩），
// 选择持久化到 data/runs/porch_side.state，冷启后各页仍认同一边。
function SideConsole({ onChanged }) {
  const [view, setView] = useState(null);
  const [err, setErr] = useState("");
  const [pending, setPending] = useState("");

  const load = useCallback(async () => {
    try {
      setErr("");
      setView(await api("/api/porch-side"));
    } catch (e) {
      setErr(String(e.message || e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function choose(side) {
    setPending(side);
    setErr("");
    try {
      const next = await api("/api/porch-side", {
        method: "POST",
        body: JSON.stringify({ side }),
      });
      setView(next);
      await onChanged?.();
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setPending("");
    }
  }

  const current = view?.adopt_side;
  return (
    <section className="panel side-console">
      <div className="panel-tools">
        <span className="side-title">双肩听边采纳（写盘持久化 · 冷启不变）</span>
        <div className="side-switch" role="group" aria-label="双肩采纳侧">
          <button
            type="button"
            className={current === "line" ? "on" : ""}
            aria-pressed={current === "line"}
            disabled={pending !== ""}
            onClick={() => choose("line")}
          >
            跟行向肩 · 听行册
          </button>
          <button
            type="button"
            className={current === "frame" ? "on" : ""}
            aria-pressed={current === "frame"}
            disabled={pending !== ""}
            onClick={() => choose("frame")}
          >
            跟场向肩 · 听场覆盖
          </button>
        </div>
        {view?.ok === true && <span className="chip ok">对调闸过</span>}
        {view?.ok === false && <span className="chip bad">听边账未过</span>}
      </div>
      <h2>采纳侧窗内拍账</h2>
      <p className="summary">
        {view?.summary || (pending ? "切换中…" : "读取采纳侧…")}
      </p>
      {err && <p className="err">{err}</p>}
      {!!view?.lines?.length && (
        <ol className="facts">
          {view.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}
      {view?.table?.headers && (
        <table>
          <thead>
            <tr>
              {view.table.headers.map((h, i) => (
                <th key={i}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(view.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="side-hint">
        同一边同时约束：消隐肩宽页写明的采纳侧、有效窗格横窗拍数、坐标校尺窗内集合，
        以及通关总页过灭灯；两笔对不齐样本在听边对调后整表对调。
      </p>
    </section>
  );
}

// 消隐肩宽页：进入即跑肩宽装载，并在下方挂双肩采纳侧控制台。
function PorchPage() {
  const porch = useUi("/api/porch", "POST");
  useEffect(() => {
    porch.load();
    // 仅首次挂载自动执行；切换采纳侧后由 SideConsole 回调刷新本页。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <>
      <Panel
        title="消隐肩宽"
        data={porch.data}
        err={porch.err}
        busy={porch.busy}
        extra={
          <button type="button" disabled={porch.busy} onClick={porch.load}>
            {porch.busy ? "处理中…" : "重跑肩宽装载"}
          </button>
        }
      />
      <SideConsole onChanged={porch.load} />
    </>
  );
}

function Shell({ children }) {
  return (
    <div className="frame">
      <header className="mast">
        <div>
          <p className="eyebrow">扫描线时序工作台</p>
          <h1>场序</h1>
        </div>
        <p className="blurb">
          把行场同步、消隐肩、有效窗和综合净室摊在可核对的杂志栏里。不是队列水位台，也不是温度格网台。
        </p>
      </header>
      <div className="body">
        <main className="stage">{children}</main>
        <aside className="index">
          <p className="index-label">索引</p>
          <nav>
            {NAV.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "on" : "")}>
                {label}
              </NavLink>
            ))}
          </nav>
        </aside>
      </div>
      <footer className="chrono">
        <span>行拍</span>
        <i />
        <span>场拍</span>
        <i />
        <span>有效窗</span>
        <i />
        <span>综合</span>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Page title="时序总册" path="/api/catalog" />} />
        <Route path="/hline" element={<Page title="行距刻度" path="/api/hline" method="POST" runLabel="跑行距" />} />
        <Route path="/vline" element={<Page title="场距刻度" path="/api/vline" />} />
        <Route path="/sync" element={<Page title="同步脉宽" path="/api/sync" />} />
        <Route path="/porch" element={<PorchPage />} />
        <Route path="/window" element={<Page title="有效窗格" path="/api/window" />} />
        <Route path="/coords" element={<Page title="坐标校尺" path="/api/coords" />} />
        <Route path="/synth" element={<Page title="综合净室" path="/api/synth" method="POST" runLabel="跑综合" />} />
        <Route path="/dual" element={<Page title="双册对读" path="/api/dual" />} />
        <Route path="/neighbor" element={<Page title="邻签禁串" path="/api/neighbor" method="POST" runLabel="跑邻签" />} />
        <Route path="/suite" element={<Page title="通关总页" path="/api/suite" method="POST" runLabel="跑通关" />} />
        <Route path="/guide" element={<Page title="使用须知" path="/api/guide" />} />
      </Routes>
    </Shell>
  );
}
