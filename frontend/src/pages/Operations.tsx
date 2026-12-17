import { useState } from "react";
import { Bars } from "../components/charts";
import { Badge, Card, ErrorBox, FormModal, PageHeader, Select, SevBadge, Stat, Table, Tabs, type Field } from "../components/ui";
import { del, download, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ago, fmtDateTime, pretty } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Alert, Tank } from "../lib/types";

/* ================================ ALERTS ================================ */
export function Alerts({ admin = false }: { admin?: boolean }) {
  const { user } = useAuth();
  const [status, setStatus] = useState("open");
  const [sev, setSev] = useState("");
  const { data, reload } = useApi<Alert[]>(`/api/alerts?limit=300${status !== "all" ? `&status=${status}` : ""}${sev ? `&severity=${sev}` : ""}`, 15000);
  const sum = useApi<Record<string, number>>("/api/alerts/summary", 15000);
  const techs = useApi<{ id: string; full_name: string }[]>(admin ? "/api/admin/users?role=technician" : null);
  const [esc, setEsc] = useState<Alert | null>(null);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Monitoring"} title={admin ? "Alert Management" : "Alerts and Notifications"}
        subtitle="Low/critical DO, water-quality excursions, predicted risk, sensor and device disconnections, aerator and camera faults. Critical alerts are also emailed when SMTP is configured." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {["critical", "high", "warning", "info"].map((s) => <Stat key={s} label={`Open ${s}`} value={sum.data?.[s] ?? 0} tone={s === "critical" ? "text-red-600" : s === "high" ? "text-orange-600" : s === "warning" ? "text-amber-600" : "text-sky-700"} />)}
      </div>
      <div className="flex flex-wrap gap-2">
        <Tabs value={status} onChange={setStatus} tabs={[{ id: "open", label: "Open" }, { id: "acknowledged", label: "Acknowledged" }, { id: "resolved", label: "Resolved" }, { id: "all", label: "All" }]} />
        <Select value={sev} onChange={setSev} placeholder="All severities" options={["critical", "high", "warning", "info"].map((s) => ({ value: s, label: pretty(s) }))} />
      </div>
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(a) => a.id} empty="No alerts"
          cols={[
            { h: "Severity", c: (a) => <SevBadge s={a.severity} /> },
            { h: "Alert", c: (a) => <div><div className="font-medium">{a.title}</div><div className="max-w-xl text-xs text-slate-500">{a.message}</div></div> },
            { h: "Where", c: (a) => <span className="text-xs">{a.farm_code}{a.tank_code ? ` · ${a.tank_code}` : ""}</span> },
            { h: "Category", c: (a) => <span className="text-xs">{pretty(a.category)}</span> },
            { h: "Seen", c: (a) => <span className="text-xs">{a.occurrences}× · {ago(a.updated_at)}</span> },
            { h: "Status", c: (a) => <Badge className={a.status === "open" ? "bg-red-50 text-red-700" : a.status === "acknowledged" ? "bg-amber-50 text-amber-800" : "bg-emerald-50 text-emerald-700"}>{a.status}</Badge> },
            { h: "", c: (a) => a.status !== "resolved" && <div className="flex gap-1">
              {a.status === "open" && <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { await post(`/api/alerts/${a.id}/acknowledge`); void reload(); }}>Acknowledge</button>}
              {user?.role !== "technician" && <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { await post(`/api/alerts/${a.id}/resolve`); void reload(); }}>Resolve</button>}
              {admin && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEsc(a)}>Escalate</button>}
            </div> },
          ]} />
      </Card>
      <FormModal open={!!esc} onClose={() => setEsc(null)} title="Escalate to technician" initial={{}}
        fields={[{ name: "technician_id", label: "Technician", type: "select", required: true, options: (techs.data ?? []).map((t) => ({ value: t.id, label: t.full_name })) }]}
        onSubmit={async (v) => { await post(`/api/alerts/${esc!.id}/escalate`, v); void reload(); }} />
    </div>
  );
}

/* ================================ FEEDING ================================ */
type FeedRow = { id: string; tank_id: string; tank_code: string; fed_at: string; feed_type: string; brand: string; quantity_g: number; response: string; wastage_g: number; notes: string };

export function Feeding() {
  const tanks = useApi<Tank[]>("/api/tanks");
  const [tank, setTank] = useState("");
  const tid = tank || tanks.data?.[0]?.id || "";
  const { data, reload } = useApi<FeedRow[]>(`/api/feeding?days=30${tank ? `&tank_id=${tank}` : ""}`);
  const sum = useApi<{ date: string; quantity_g: number; wastage_g: number; estimated_consumption_g: number; feedings: number }[]>(tid ? `/api/feeding/summary?tank_id=${tid}&days=14` : null);
  const [open, setOpen] = useState(false);
  const fields: Field[] = [
    { name: "tank_id", label: "Tank", type: "select", required: true, options: (tanks.data ?? []).map((t) => ({ value: t.id, label: t.code })) },
    { name: "fed_at", label: "Feeding time", type: "datetime-local", required: true }, { name: "feed_type", label: "Feed type", placeholder: "Floating pellet 2 mm" },
    { name: "brand", label: "Brand" }, { name: "quantity_g", label: "Quantity (g)", type: "number", required: true },
    { name: "response", label: "Feeding response", type: "select", options: ["good", "moderate", "poor"].map((x) => ({ value: x, label: pretty(x) })) },
    { name: "wastage_g", label: "Estimated wastage (g)", type: "number" }, { name: "notes", label: "Notes", type: "textarea" },
  ];
  const now = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="Feeding Management" subtitle="Record feed quantity, timing, response and wastage. Records feed future ML analysis of feeding vs pond health."
        actions={<><Select value={tank} onChange={setTank} placeholder="All tanks" options={(tanks.data ?? []).map((t) => ({ value: t.id, label: t.code }))} />
          <button className="btn-ghost" onClick={() => download(`/api/reports/feeding.csv?days=90`, "feeding.csv")}>CSV</button>
          <button className="btn-primary" onClick={() => setOpen(true)}>+ Record feeding</button></>} />
      <Card title={`Daily feed vs estimated consumption — ${tanks.data?.find((t) => t.id === tid)?.code ?? ""} (14 days)`}>
        <Bars data={(sum.data ?? []) as never} x="date" xFormat={(v) => v.slice(5)} bars={[{ key: "estimated_consumption_g", label: "Estimated consumption (g)", color: "#20a39e" }, { key: "wastage_g", label: "Wastage (g)", color: "#d97706" }]} />
      </Card>
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(r) => r.id} empty="No feeding records in the last 30 days"
          cols={[{ h: "Time", c: (r) => fmtDateTime(r.fed_at) }, { h: "Tank", c: (r) => r.tank_code }, { h: "Feed", c: (r) => `${r.feed_type || "—"} ${r.brand ? `(${r.brand})` : ""}` },
            { h: "Quantity", c: (r) => `${r.quantity_g.toLocaleString()} g` }, { h: "Response", c: (r) => <Badge className={r.response === "good" ? "bg-emerald-100 text-emerald-800" : r.response === "poor" ? "bg-red-100 text-red-700" : "bg-amber-100 text-amber-800"}>{r.response}</Badge> },
            { h: "Wastage", c: (r) => `${r.wastage_g} g` }, { h: "Notes", c: (r) => <span className="text-xs text-slate-500">{r.notes}</span> },
            { h: "", c: (r) => <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { if (confirm("Delete record?")) { await del(`/api/feeding/${r.id}`); void reload(); } }}>Delete</button> }]} />
      </Card>
      <FormModal open={open} onClose={() => setOpen(false)} title="Record feeding" fields={fields} initial={{ tank_id: tid, fed_at: now, response: "good", wastage_g: 0 }}
        onSubmit={async (v) => { await post("/api/feeding", { ...v, fed_at: new Date(String(v.fed_at)).toISOString() }); void reload(); void sum.reload(); }} />
    </div>
  );
}

/* ================================ MORTALITY ================================ */
type MortRow = { id: string; tank_id: string; tank_code: string; recorded_at: string; count: number; suspected_cause: string; notes: string };

export function Mortality() {
  const tanks = useApi<Tank[]>("/api/tanks");
  const [tank, setTank] = useState("");
  const { data, reload } = useApi<MortRow[]>(`/api/mortality?days=90${tank ? `&tank_id=${tank}` : ""}`);
  const [open, setOpen] = useState(false);
  const total = (data ?? []).reduce((s, r) => s + r.count, 0);
  const byDay = Object.values((data ?? []).reduce<Record<string, { date: string; count: number }>>((acc, r) => {
    const d = r.recorded_at.slice(0, 10); acc[d] = acc[d] ?? { date: d, count: 0 }; acc[d].count += r.count; return acc;
  }, {})).sort((a, b) => a.date.localeCompare(b.date));
  const now = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="Mortality Records" subtitle="Daily mortality counts update each tank's population estimate."
        actions={<><Select value={tank} onChange={setTank} placeholder="All tanks" options={(tanks.data ?? []).map((t) => ({ value: t.id, label: t.code }))} />
          <button className="btn-ghost" onClick={() => download(`/api/reports/mortality.csv?days=365`, "mortality.csv")}>CSV</button>
          <button className="btn-primary" onClick={() => setOpen(true)}>+ Record mortality</button></>} />
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Recorded (90 days)" value={total.toLocaleString()} />
        {(tanks.data ?? []).slice(0, 2).map((t) => <Stat key={t.id} label={`${t.code} survival`} value={`${t.stocking_quantity ? ((t.current_population / t.stocking_quantity) * 100).toFixed(1) : "—"}%`} hint={`${t.current_population.toLocaleString()} of ${t.stocking_quantity.toLocaleString()}`} />)}
      </div>
      <Card title="Mortality by day"><Bars data={byDay as never} x="date" xFormat={(v) => v.slice(5)} bars={[{ key: "count", label: "Mortality", color: "#dc2626" }]} /></Card>
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(r) => r.id} empty="No mortality records"
          cols={[{ h: "Recorded", c: (r) => fmtDateTime(r.recorded_at) }, { h: "Tank", c: (r) => r.tank_code }, { h: "Count", c: (r) => <b>{r.count}</b> },
            { h: "Suspected cause", c: (r) => r.suspected_cause || "—" }, { h: "Notes", c: (r) => <span className="text-xs text-slate-500">{r.notes}</span> },
            { h: "", c: (r) => <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { if (confirm("Delete record?")) { await del(`/api/mortality/${r.id}`); void reload(); } }}>Delete</button> }]} />
      </Card>
      <FormModal open={open} onClose={() => setOpen(false)} title="Record mortality" initial={{ tank_id: tank || tanks.data?.[0]?.id, recorded_at: now }}
        fields={[{ name: "tank_id", label: "Tank", type: "select", required: true, options: (tanks.data ?? []).map((t) => ({ value: t.id, label: t.code })) },
          { name: "recorded_at", label: "Date & time", type: "datetime-local", required: true }, { name: "count", label: "Number of dead animals", type: "number", required: true },
          { name: "suspected_cause", label: "Suspected cause (observation)", placeholder: "e.g. low DO overnight" }, { name: "notes", label: "Notes", type: "textarea" }]}
        onSubmit={async (v) => { await post("/api/mortality", { ...v, recorded_at: new Date(String(v.recorded_at)).toISOString() }); void reload(); void tanks.reload(); }} />
    </div>
  );
}

/* ================================ REPORTS ================================ */
const REPORTS = [
  ["water_quality", "Water-quality report", "All parameters with sensor status, risk level and data source"], ["do", "DO report", "Dissolved oxygen readings and statistics"],
  ["predictions", "AI prediction report", "15/30/60-minute DO forecasts and model risk estimates"], ["aerator_runtime", "Aerator runtime report", "ON/OFF events, reasons, runtime and energy"],
  ["devices", "Device report", "Device status, last communication, firmware, battery and signal"], ["feeding", "Feeding report", "Feed quantities, responses and wastage"],
  ["mortality", "Mortality report", "Mortality counts and suspected causes"], ["screening", "Disease-screening report", "Screening records with expert and lab status"],
  ["service_history", "Service history", "Technician service requests and outcomes"], ["alerts", "Alert history", "All alerts with severity and status"],
];

export function Reports() {
  const tanks = useApi<Tank[]>("/api/tanks");
  const [tank, setTank] = useState("");
  const [days, setDays] = useState("7");
  const [err, setErr] = useState<string | null>(null);
  const q = `?days=${days}${tank ? `&tank_id=${tank}` : ""}`;
  const dl = (k: string, ext: string) => download(`/api/reports/${k}.${ext}${q}`, `aquasmart_${k}_${days}d.${ext}`).catch((e) => setErr(e.message));
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="Reports and Analytics" subtitle="Download PDF or CSV reports built from your own records. Simulated data is labelled in every export."
        actions={<><Select value={tank} onChange={setTank} placeholder="All tanks" options={(tanks.data ?? []).map((t) => ({ value: t.id, label: t.code }))} />
          <Select value={days} onChange={setDays} options={[["1", "Last 24 h"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"]].map(([v, l]) => ({ value: v, label: l }))} /></>} />
      <ErrorBox error={err} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{REPORTS.map(([k, t, d]) => (
        <div key={k} className="card flex flex-col p-5">
          <div className="font-semibold text-ocean-900">{t}</div><div className="mt-1 flex-1 text-sm text-slate-500">{d}</div>
          <div className="mt-4 flex gap-2"><button className="btn-primary text-xs" onClick={() => dl(k, "pdf")}>PDF</button><button className="btn-ghost text-xs" onClick={() => dl(k, "csv")}>CSV</button></div>
        </div>
      ))}</div>
    </div>
  );
}
