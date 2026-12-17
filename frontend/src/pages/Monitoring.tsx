import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { TimeChart } from "../components/charts";
import TankCard from "../components/TankCard";
import { Badge, Card, Empty, ErrorBox, FormModal, Freshness, Notice, PageHeader, RiskBadge, Select, SourceBadge, Spinner, Stat, Table, Tabs } from "../components/ui";
import { download, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { PARAMS, PARAM_LABEL, PARAM_UNIT, RISK_STYLE, fmtDateTime, num, pretty } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Live, ModelStatus, Prediction, Reading, Tank } from "../lib/types";

const RANGES = [{ value: "1h", label: "Last hour" }, { value: "6h", label: "6 hours" }, { value: "24h", label: "24 hours" }, { value: "7d", label: "7 days" }, { value: "30d", label: "30 days" }];
const bandLines = (b?: { low?: number[]; high?: number[] }) => [
  ...(b?.low ? [{ y: b.low[0], label: "normal min", color: "#d97706" }, { y: b.low[2], label: "critical", color: "#dc2626" }] : []),
  ...(b?.high ? [{ y: b.high[0], label: "normal max", color: "#d97706" }] : []),
];

function ParamGrid({ live }: { live: Live }) {
  const stale = live.freshness.state !== "live";
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {live.parameters.filter((p) => p.value !== null || p.thresholds).map((p) => (
        <div key={p.parameter} className={`rounded-2xl border p-3 ${stale ? "border-slate-200 bg-slate-50 opacity-60" : "border-slate-200 bg-white"}`}>
          <div className="flex items-center justify-between"><span className="text-[11px] font-medium text-slate-500">{p.label}</span>
            {p.status && <span className={`rounded-full px-1.5 text-[10px] font-semibold ring-1 ${RISK_STYLE[p.status]}`}>{pretty(p.status)}</span>}</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-ocean-900">{num(p.value, p.parameter === "ammonia" || p.parameter === "nitrite" ? 3 : 2)}<span className="ml-1 text-xs font-normal text-slate-400">{p.unit}</span></div>
          {p.thresholds && <div className="text-[10px] text-slate-400">normal {p.thresholds.low ? `≥ ${p.thresholds.low[0]}` : ""}{p.thresholds.low && p.thresholds.high ? " · " : ""}{p.thresholds.high ? `≤ ${p.thresholds.high[0]}` : ""}</div>}
        </div>
      ))}
    </div>
  );
}

export function TankDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const { data: live, error, reload } = useApi<Live>(`/api/tanks/${id}/live`, 10000);
  const tank = useApi<Tank>(`/api/tanks/${id}`);
  const [range, setRange] = useState("24h");
  const [param, setParam] = useState("dissolved_oxygen");
  const rd = useApi<{ points: Reading[] }>(`/api/tanks/${id}/readings?range=${range}`, 30000);
  const preds = useApi<Prediction[]>(`/api/tanks/${id}/predictions?limit=20`, 30000);
  const [manual, setManual] = useState(false);
  if (!live) return error ? <ErrorBox error={error} /> : <Spinner />;
  const th = live.parameters.find((p) => p.parameter === param)?.thresholds;
  const t = tank.data;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={`${live.tank.farm_code} · ${live.tank.group} tank dashboard`} title={`${live.tank.code} — ${live.tank.name}`}
        subtitle={<span className="flex flex-wrap items-center gap-2">{live.tank.species}<RiskBadge level={live.risk_level} /><Freshness f={live.freshness} /><SourceBadge source={live.data_source} /></span>}
        actions={<>{user?.role !== "technician" && <button className="btn-ghost" onClick={() => setManual(true)}>+ Manual reading</button>}<Link to={`/do?tank=${id}`} className="btn-primary">DO & forecast</Link></>} />
      {live.freshness.state !== "live" && <Notice tone="error">{live.freshness.message}</Notice>}
      {live.data_source === "simulated" && <Notice tone="sim">This is a DEMO tank. Values are SIMULATED, not hardware measurements.</Notice>}
      <ParamGrid live={live} />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="History" actions={<>
          <Select value={param} onChange={setParam} options={PARAMS.map((p) => ({ value: p, label: PARAM_LABEL[p] }))} />
          <Select value={range} onChange={setRange} options={RANGES} />
        </>}>
          <TimeChart data={(rd.data?.points ?? []) as never} lines={[{ key: param, label: PARAM_LABEL[param] }]} unit={PARAM_UNIT[param]}
            longRange={range.endsWith("d")} thresholds={bandLines(th)} height={300} />
        </Card>
        <div className="space-y-6">
          <Card title="Risk & recommended inspection">
            {live.contributing.length > 0 ? (
              <ul className="mb-3 space-y-1.5">{live.contributing.map((c) => (
                <li key={c.parameter} className="flex items-center justify-between text-sm"><span>{c.label}: <b>{c.value} {c.unit}</b></span><RiskBadge level={c.severity} /></li>
              ))}</ul>
            ) : <p className="mb-3 text-sm text-emerald-700">All monitored parameters are within their normal range.</p>}
            <ul className="list-disc space-y-1 pl-4 text-xs text-slate-600">{live.recommendations.map((r) => <li key={r}>{r}</li>)}</ul>
          </Card>
          <Card title="Equipment">
            <div className="space-y-2 text-sm">
              {live.aerators.map((a) => <div key={a.id} className="flex justify-between"><span>{a.name}</span><Badge className={a.state === "on" ? "bg-teal-100 text-teal-800" : ""}>{a.state.toUpperCase()} · {a.mode}</Badge></div>)}
              {live.devices.map((d) => <div key={d.id} className="flex justify-between text-xs"><span>{d.device_uid} <span className="text-slate-400">({pretty(d.type)})</span></span><span className={d.status === "online" ? "text-emerald-600" : "text-slate-400"}>{d.status}</span></div>)}
              {!live.aerators.length && !live.devices.length && <p className="text-slate-400">No equipment registered.</p>}
            </div>
            <div className="mt-3 flex gap-2"><Link to="/aerators" className="btn-ghost text-xs">Aerators</Link><Link to="/devices" className="btn-ghost text-xs">Devices</Link><Link to="/cctv" className="btn-ghost text-xs">Cameras</Link></div>
          </Card>
          {t && <Card title="Tank profile">
            <dl className="grid grid-cols-2 gap-2 text-xs">
              {[["Area", `${t.area_m2} m²`], ["Volume", `${t.volume_m3} m³`], ["Culture age", t.culture_age_days != null ? `${t.culture_age_days} days` : "—"],
                ["Population", t.current_population.toLocaleString()], ["Aerator ON below", `${live.control.on} mg/L`], ["Critical DO", `${live.control.critical} mg/L`]]
                .map(([k, v]) => <div key={k}><dt className="text-slate-500">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
            </dl>
          </Card>}
        </div>
      </div>
      <Card title="Recent AI predictions for this tank" pad={false}>
        <Table rows={preds.data ?? []} rowKey={(p) => String(p.id)} empty="No predictions (model unavailable or not enough recent data)"
          cols={[{ h: "Time", c: (p) => fmtDateTime(p.created_at) }, { h: "DO +15", c: (p) => num(p.do_15) }, { h: "DO +30", c: (p) => num(p.do_30) },
            { h: "DO +60", c: (p) => num(p.do_60) }, { h: "Risk (model)", c: (p) => <RiskBadge level={p.risk_level} /> },
            { h: "Confidence", c: (p) => (p.risk_confidence != null ? `${Math.round(p.risk_confidence * 100)}%` : "—") }, { h: "Data", c: (p) => <SourceBadge source={p.data_source} /> }]} />
      </Card>
      <FormModal open={manual} onClose={() => setManual(false)} title="Manual reading (handheld meter / test kit)"
        fields={PARAMS.filter((p) => p !== "orp").map((p) => ({ name: p, label: `${PARAM_LABEL[p]} (${PARAM_UNIT[p] || "units"})`, type: "number" as const, step: "0.001" }))}
        initial={{}} onSubmit={async (v) => { await post(`/api/tanks/${id}/readings/manual`, { values: v }); void reload(); void rd.reload(); }} />
    </div>
  );
}

export function WaterQuality({ title = "Water Quality Monitoring", eyebrow = "Monitoring" }: { title?: string; eyebrow?: string }) {
  const { data, error } = useApi<Live[]>("/api/water-quality/overview", 15000);
  const tanks = useApi<Tank[]>("/api/tanks");
  const [tab, setTab] = useState<"live" | "trends" | "compare" | "anomalies">("live");
  const [tankId, setTankId] = useState("");
  const [param, setParam] = useState("dissolved_oxygen");
  const [range, setRange] = useState("24h");
  const [sel, setSel] = useState<string[]>([]);
  const tid = tankId || tanks.data?.[0]?.id || "";
  const rd = useApi<{ points: Reading[] }>(tab === "trends" && tid ? `/api/tanks/${tid}/readings?range=${range}` : null);
  const cmpIds = (sel.length ? sel : (tanks.data ?? []).map((t) => t.id)).join(",");
  const cmp = useApi<{ unit: string; tanks: { code: string; points: { ts: string; value: number | null }[]; stats: Record<string, number | null> }[] }>(
    tab === "compare" && cmpIds ? `/api/water-quality/compare?tank_ids=${cmpIds}&parameter=${param}&range=${range}` : null);
  const anom = useApi<(Reading & { tank_code: string })[]>(tab === "anomalies" ? `/api/water-quality/anomalies?range=${range === "1h" || range === "6h" ? "24h" : range}` : null);
  const merged = useMemo(() => {
    if (!cmp.data) return [];
    const m = new Map<string, Record<string, number | string | null>>();
    cmp.data.tanks.forEach((t) => t.points.forEach((p) => { const r = m.get(p.ts) ?? { ts: p.ts }; r[t.code] = p.value; m.set(p.ts, r); }));
    return [...m.values()].sort((a, b) => String(a.ts).localeCompare(String(b.ts)));
  }, [cmp.data]);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={eyebrow} title={title} subtitle="Every tank is monitored independently. Stale or disconnected sensors are flagged explicitly — old values are never shown as live."
        actions={<>
          <button className="btn-ghost" onClick={() => download(`/api/reports/water_quality.csv?days=7${tankId ? `&tank_id=${tankId}` : ""}`, "water_quality.csv")}>CSV (7 days)</button>
          <button className="btn-ghost" onClick={() => download(`/api/reports/water_quality.pdf?days=7${tankId ? `&tank_id=${tankId}` : ""}`, "water_quality.pdf")}>PDF report</button>
        </>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "live", label: "Live" }, { id: "trends", label: "Trends" }, { id: "compare", label: "Tank comparison" }, { id: "anomalies", label: "Abnormal readings" }]} />
      <ErrorBox error={error} />
      {tab === "live" && (data?.length ? <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">{data.map((l) => <TankCard key={l.tank.id} live={l} />)}</div> : <Empty title="No active tanks" />)}
      {tab !== "live" && (
        <div className="flex flex-wrap gap-2">
          {tab === "trends" && <Select value={tid} onChange={setTankId} options={(tanks.data ?? []).map((t) => ({ value: t.id, label: `${t.code} (${t.farm_code})` }))} />}
          {tab !== "anomalies" && <Select value={param} onChange={setParam} options={PARAMS.map((p) => ({ value: p, label: PARAM_LABEL[p] }))} />}
          <Select value={range} onChange={setRange} options={RANGES} />
        </div>
      )}
      {tab === "trends" && <Card title={`${PARAM_LABEL[param]} — ${range}`}>
        <TimeChart data={(rd.data?.points ?? []) as never} lines={[{ key: param, label: PARAM_LABEL[param] }]} unit={PARAM_UNIT[param]} longRange={range.endsWith("d")} height={340} />
        <p className="mt-2 text-xs text-slate-400">Hourly / daily / weekly / monthly views use bucket averages (raw readings for 1 h).</p>
      </Card>}
      {tab === "compare" && <>
        <div className="flex flex-wrap gap-2">{(tanks.data ?? []).map((t) => (
          <label key={t.id} className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs">
            <input type="checkbox" className="accent-teal-500" checked={sel.length === 0 || sel.includes(t.id)}
              onChange={(e) => { const all = (tanks.data ?? []).map((x) => x.id); const base = sel.length ? sel : all; setSel(e.target.checked ? [...base, t.id] : base.filter((x) => x !== t.id)); }} />
            {t.code} <span className="text-slate-400">{t.farm_code}</span></label>))}
        </div>
        <Card title={`${PARAM_LABEL[param]} comparison`}>
          <TimeChart data={merged as never} lines={(cmp.data?.tanks ?? []).map((t) => ({ key: t.code, label: t.code }))} unit={cmp.data?.unit} longRange={range.endsWith("d")} height={340} />
          <div className="mt-4 grid gap-3 sm:grid-cols-3">{cmp.data?.tanks.map((t) => (
            <div key={t.code} className="rounded-xl bg-slate-50 p-3 text-xs"><div className="font-semibold">{t.code}</div>min {num(t.stats.min)} · mean {num(t.stats.mean)} · max {num(t.stats.max)} {cmp.data?.unit}</div>
          ))}</div>
        </Card>
      </>}
      {tab === "anomalies" && <Card pad={false} title="High-risk, critical or faulty readings">
        <Table rows={anom.data ?? []} rowKey={(r) => r.tank_code + r.ts} empty="No abnormal readings in this period"
          cols={[{ h: "Time", c: (r) => fmtDateTime(r.ts) }, { h: "Tank", c: (r) => r.tank_code }, { h: "Risk", c: (r) => <RiskBadge level={r.risk_level} /> },
            { h: "Sensor", c: (r) => (r.sensor_status === "Normal" ? "OK" : <Badge className="bg-red-100 text-red-700">{pretty(r.sensor_status)}</Badge>) },
            { h: "DO", c: (r) => num(r.dissolved_oxygen) }, { h: "Temp", c: (r) => num(r.temperature, 1) }, { h: "pH", c: (r) => num(r.ph) },
            { h: "NH₃", c: (r) => num(r.ammonia, 3) }, { h: "Source", c: (r) => <SourceBadge source={r.source} /> }]} />
      </Card>}
    </div>
  );
}

type DoDash = {
  freshness: Live["freshness"]; current: number | null; sensor_status: string | null; data_source: string | null; last_updated: string | null;
  min: number | null; max: number | null; change_rate_mg_l_per_h: number | null; thresholds: { low: number[] }; control: Record<string, number>;
  profile: { name: string; group: string }; series: { ts: string; do: number | null; source: string }[];
  predictions: { ts: string; do_15: number | null; do_30: number | null; do_60: number | null; risk_level: string | null; risk_confidence: number | null }[];
  model_status: ModelStatus;
};

export function DOMonitoring() {
  const tanks = useApi<Tank[]>("/api/tanks");
  const qs = new URLSearchParams(location.search).get("tank") ?? "";
  const [tankId, setTankId] = useState(qs);
  const [range, setRange] = useState("24h");
  const tid = tankId || tanks.data?.[0]?.id || "";
  const { data: d, error } = useApi<DoDash>(tid ? `/api/tanks/${tid}/do?range=${range}` : null, 10000);
  const live = useApi<Live>(tid ? `/api/tanks/${tid}/live` : null, 10000);
  const chart = useMemo(() => {
    if (!d) return [];
    const pts: Record<string, number | string | null>[] = d.series.map((s) => ({ ts: s.ts, do: s.do }));
    const lp = d.predictions[d.predictions.length - 1];
    if (lp && d.series.length) {
      const base = new Date(lp.ts).getTime();
      pts.push({ ts: new Date(base).toISOString(), forecast: d.current });
      ([[15, lp.do_15], [30, lp.do_30], [60, lp.do_60]] as const).forEach(([m, v]) => pts.push({ ts: new Date(base + m * 60000).toISOString(), forecast: v }));
    }
    return pts;
  }, [d]);
  const status = live.data?.parameters.find((p) => p.parameter === "dissolved_oxygen")?.status;
  const lp = d?.predictions[d.predictions.length - 1];
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Monitoring" title="DO Monitoring and Prediction"
        subtitle="Dissolved oxygen with species-specific thresholds and 15/30/60-minute forecasts from the deployed model."
        actions={<><Select value={tid} onChange={setTankId} options={(tanks.data ?? []).map((t) => ({ value: t.id, label: `${t.code} (${t.species_group})` }))} /><Select value={range} onChange={setRange} options={RANGES} /></>} />
      <ErrorBox error={error} />
      {!d ? <Spinner /> : <>
        {d.freshness.state !== "live" && <Notice tone="error">{d.freshness.message}</Notice>}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <div className="card col-span-2 p-4 md:col-span-1">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Current DO</div>
            <div className={`mt-1 text-4xl font-semibold tabular-nums ${d.freshness.state !== "live" ? "text-slate-400 line-through" : "text-ocean-900"}`}>{num(d.current)}</div>
            <div className="mt-1 flex flex-wrap gap-1"><span className="text-xs text-slate-500">mg/L</span>{status && <RiskBadge level={d.freshness.state === "live" ? status : "Warning"} />}<SourceBadge source={d.data_source} /></div>
          </div>
          <Stat label="Change rate" value={d.change_rate_mg_l_per_h != null ? `${d.change_rate_mg_l_per_h > 0 ? "+" : ""}${num(d.change_rate_mg_l_per_h)}` : "—"} hint="mg/L per hour"
            tone={(d.change_rate_mg_l_per_h ?? 0) < -0.3 ? "text-red-600" : "text-ocean-900"} />
          <Stat label={`Min (${range})`} value={num(d.min)} hint="mg/L" /><Stat label={`Max (${range})`} value={num(d.max)} hint="mg/L" />
          <Stat label="Predicted (60 min)" value={lp ? num(lp.do_60) : "—"} hint={d.model_status.do_forecast.available ? "mg/L · model forecast" : "model not available"} />
          <Stat label="Sensor" value={<span className="text-base">{d.sensor_status ?? "—"}</span>} hint={`updated ${fmtDateTime(d.last_updated)}`} />
        </div>
        <Card title={`DO trend & forecast — ${d.profile.name}`}>
          <TimeChart data={chart as never} height={340} unit="mg/L" longRange={range.endsWith("d")}
            lines={[{ key: "do", label: "Measured DO" }, { key: "forecast", label: "Forecast", color: "#7c3aed", dashed: true }]}
            thresholds={[{ y: d.thresholds.low[0], label: `Normal ≥ ${d.thresholds.low[0]}`, color: "#059669" }, { y: d.thresholds.low[1], label: `Warning < ${d.thresholds.low[0]}`, color: "#d97706" },
              { y: d.thresholds.low[2], label: `Critical < ${d.thresholds.low[2]}`, color: "#dc2626" }]}
            area={[{ y1: 0, y2: d.thresholds.low[2], color: "#dc2626" }]} />
          <div className="mt-3 grid gap-2 text-xs text-slate-600 sm:grid-cols-4">
            <div className="rounded-lg bg-emerald-50 p-2"><b>Normal</b> ≥ {d.thresholds.low[0]} mg/L</div>
            <div className="rounded-lg bg-amber-50 p-2"><b>Warning</b> {d.thresholds.low[1]}–{d.thresholds.low[0]}</div>
            <div className="rounded-lg bg-orange-50 p-2"><b>High risk</b> {d.thresholds.low[2]}–{d.thresholds.low[1]}</div>
            <div className="rounded-lg bg-red-50 p-2"><b>Critical</b> &lt; {d.thresholds.low[2]} mg/L</div>
          </div>
        </Card>
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Operating profile (aerator control)">
            <dl className="grid grid-cols-2 gap-3 text-sm">
              {[["Aerator ON below", d.control.on], ["Predictive ON below (if falling)", d.control.predictive_on], ["Aerator OFF at/above", d.control.off], ["Emergency below", d.control.critical]]
                .map(([k, v]) => <div key={String(k)} className="rounded-xl bg-slate-50 p-3"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-lg font-semibold">{v} <span className="text-xs font-normal">mg/L</span></dd></div>)}
            </dl>
            <p className="mt-3 text-xs text-slate-500">The ESP32 controller runs these same rules locally, so aeration continues even without internet or the AI server.</p>
          </Card>
          <Card title="Forecast model">
            <ModelBlurb s={d.model_status.do_forecast} />
          </Card>
        </div>
      </>}
    </div>
  );
}

function ModelBlurb({ s }: { s: ModelStatus[string] }) {
  return s.available ? (
    <div className="space-y-2 text-sm">
      <div className="flex items-center gap-2"><Badge className="bg-emerald-100 text-emerald-800">Deployed</Badge><span className="font-medium">{s.model_name} v{s.version}</span></div>
      <div className="text-xs text-slate-600">Algorithm: {pretty(s.algorithm)} · trained on: {s.trained_on}</div>
      {s.metrics_summary && <div className="flex flex-wrap gap-2">{Object.entries(s.metrics_summary).map(([k, v]) => <Badge key={k}>{k}: {v ?? "—"}</Badge>)}</div>}
      <Notice tone="warn">{s.caveat}</Notice>
    </div>
  ) : <Notice tone="warn"><b>{s.label}: not available.</b> {s.caveat}</Notice>;
}

export function AIIntelligence() {
  const ms = useApi<ModelStatus>("/api/ml/status");
  const ov = useApi<Live[]>("/api/water-quality/overview", 20000);
  const tanks = useApi<Tank[]>("/api/tanks");
  const [tid, setTid] = useState("");
  const t = tid || tanks.data?.[0]?.id || "";
  const hist = useApi<Prediction[]>(t ? `/api/tanks/${t}/predictions?limit=200` : null, 30000);
  const rd = useApi<{ points: Reading[] }>(t ? `/api/tanks/${t}/readings?range=24h` : null, 60000);
  const chart = useMemo(() => {
    const pts: Record<string, number | string | null>[] = (rd.data?.points ?? []).map((p) => ({ ts: p.ts, actual: p.dissolved_oxygen }));
    (hist.data ?? []).forEach((p) => pts.push({ ts: new Date(new Date(p.created_at).getTime() + 60 * 60000).toISOString(), predicted60: p.do_60 }));
    return pts.sort((a, b) => String(a.ts).localeCompare(String(b.ts)));
  }, [rd.data, hist.data]);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="AI / ML" title="AI Intelligence" subtitle="Pond-health risk, DO forecasts and the parameters driving them. Only deployed, evaluated models produce results; unavailable models are labelled." />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        {ms.data && Object.entries(ms.data).map(([k, s]) => (
          <div key={k} className="card p-4">
            <div className="text-xs font-semibold text-ocean-900">{s.label}</div>
            <div className="mt-2">{s.available ? <Badge className="bg-emerald-100 text-emerald-800">Operational</Badge> : <Badge className="bg-slate-200 text-slate-600">Not available</Badge>}</div>
            <div className="mt-2 text-[11px] text-slate-500">{s.available ? `${s.model_name} v${s.version}` : "No validated model deployed"}</div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {ov.data?.map((l) => (
          <Card key={l.tank.id} title={<span>{l.tank.code} <span className="font-normal text-slate-400">{l.tank.group}</span></span>} actions={<><Freshness f={l.freshness} /><SourceBadge source={l.data_source} /></>}>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <div className="text-xs text-slate-500">Rule-based risk (current readings)</div>
                <div className="mt-1"><RiskBadge level={l.risk_level} /></div>
                <div className="mt-3 text-xs text-slate-500">Model risk estimate</div>
                <div className="mt-1">{l.prediction?.risk_level ? <span className="flex items-center gap-2"><RiskBadge level={l.prediction.risk_level} /><span className="text-xs">{Math.round((l.prediction.risk_confidence ?? 0) * 100)}% confidence</span></span> : <span className="text-xs text-slate-400">Not available</span>}</div>
                <div className="mt-3 text-xs text-slate-500">Forecast DO (15 / 30 / 60 min)</div>
                <div className="font-semibold tabular-nums">{l.prediction ? `${num(l.prediction.do_15)} / ${num(l.prediction.do_30)} / ${num(l.prediction.do_60)} mg/L` : "—"}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Contributing parameters</div>
                {l.contributing.length ? l.contributing.map((c) => <div key={c.parameter} className="mt-1 text-sm">{c.label}: {c.value} {c.unit} <span className="text-xs text-slate-400">(normal {c.normal_range})</span></div>) : <div className="mt-1 text-sm text-emerald-700">None outside normal range</div>}
                <div className="mt-3 text-xs text-slate-500">Recommended inspection actions</div>
                <ul className="mt-1 list-disc pl-4 text-xs text-slate-600">{l.recommendations.slice(0, 3).map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            </div>
          </Card>
        ))}
      </div>
      <Card title="Prediction history: forecast (60 min ahead) vs measured DO" actions={<Select value={t} onChange={setTid} options={(tanks.data ?? []).map((x) => ({ value: x.id, label: x.code }))} />}>
        <TimeChart data={chart as never} unit="mg/L" lines={[{ key: "actual", label: "Measured DO" }, { key: "predicted60", label: "Forecast made 60 min earlier", color: "#7c3aed", dashed: true }]} height={300} />
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="DO forecast model">{ms.data && <ModelBlurb s={ms.data.do_forecast} />}</Card>
        <Card title="Pond risk model">{ms.data && <ModelBlurb s={ms.data.risk_classification} />}</Card>
      </div>
    </div>
  );
}
