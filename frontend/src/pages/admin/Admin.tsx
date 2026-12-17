import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Bars } from "../../components/charts";
import MapView from "../../components/MapView";
import { Badge, Card, ErrorBox, FormModal, Notice, PageHeader, Select, Spinner, Stat, Table, Tabs, type Field } from "../../components/ui";
import { del, patch, post, put } from "../../lib/api";
import { type User } from "../../lib/auth";
import { fmtDateTime, pretty } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { Profile, Provider, Tank } from "../../lib/types";

type Stats = Record<string, number | string | Record<string, number> | { date: string; count: number }[]>;
type MapFarm = { id: string; code: string; name: string; owner: string; lat: number; lon: number; acreage: number; tanks: number; district: string; state: string; accuracy_m: number | null; method: string | null };

function StatGrid({ s }: { s: Stats }) {
  const n = (k: string) => s[k] as number;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
      <Stat label="Users" value={n("total_users")} hint={`${n("farmers")} farmers · ${n("technicians")} technicians`} />
      <Stat label="Farms" value={n("total_farms")} hint={`${n("total_acreage")} acres`} />
      <Stat label="Tanks" value={n("total_tanks")} hint={`${n("fish_tanks")} fish · ${n("shrimp_tanks")} shrimp`} />
      <Stat label="Devices online" value={n("devices_online")} hint={`${n("devices_offline")} offline / never seen`} />
      <Stat label="Aerators active" value={`${n("aerators_active")}/${n("aerators_total")}`} hint={`Cameras active ${n("cameras_active")}/${n("cameras_total")}`} />
      <Stat label="Datasets" value={n("datasets")} hint={`${n("datasets_approved")} approved · ${n("active_models")} models deployed`} />
      <Stat label="Critical alerts" value={n("critical_alerts")} tone="text-red-600" hint={`${n("pending_service_requests")} pending service requests`} />
    </div>
  );
}

export function AdminDashboard() {
  const { data: s, error } = useApi<Stats>("/api/admin/stats", 20000);
  const map = useApi<MapFarm[]>("/api/admin/farms-map");
  if (!s) return error ? <ErrorBox error={error} /> : <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Super Control Centre" title="Admin Dashboard" subtitle={`Live database statistics · generated ${fmtDateTime(String(s.generated_at))}`}
        actions={<><Link to="/admin/settings" className="btn-ghost">Demo scenarios</Link><Link to="/admin/datasets" className="btn-primary">Datasets</Link></>} />
      <StatGrid s={s} />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Sensor readings per day (14 days)"><Bars data={(s.readings_per_day as never[]) ?? []} x="date" xFormat={(v) => String(v).slice(5)} bars={[{ key: "count", label: "Readings" }]} /></Card>
        <Card title="Geographical distribution of farms" actions={<Link to="/admin/map" className="text-xs text-teal-500 hover:underline">Full map</Link>}>
          <MapView height={260} points={(map.data ?? []).map((f) => ({ id: f.id, lat: f.lat, lon: f.lon, label: `${f.name} (${f.code})`, color: "#0b4f6c" }))} />
        </Card>
      </div>
      <div className="grid gap-6 md:grid-cols-3">
        <Card title="Species distribution"><Bars data={Object.entries(s.species_distribution as Record<string, number>).map(([k, v]) => ({ k, v }))} x="k" bars={[{ key: "v", label: "Tanks", color: "#20a39e" }]} height={200} /></Card>
        <Card title="Farms by state"><Bars data={Object.entries(s.farms_by_state as Record<string, number>).map(([k, v]) => ({ k: k || "—", v }))} x="k" bars={[{ key: "v", label: "Farms" }]} height={200} /></Card>
        <Card title="Alerts by category (14 days)"><Bars data={Object.entries(s.alerts_by_category as Record<string, number>).map(([k, v]) => ({ k: pretty(k), v }))} x="k" bars={[{ key: "v", label: "Alerts", color: "#d97706" }]} height={200} /></Card>
      </div>
    </div>
  );
}

export function Analytics() {
  const { data: s } = useApi<Stats>("/api/admin/stats", 30000);
  if (!s) return <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Super Control Centre" title="Platform Analytics" subtitle="All figures are computed from database records — nothing is hard-coded." />
      <StatGrid s={s} />
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="Readings (total)" value={(s.readings_total as number).toLocaleString()} /><Stat label="Readings (24 h)" value={(s.readings_24h as number).toLocaleString()} />
        <Stat label="Predictions (24 h)" value={s.predictions_24h as number} /><Stat label="Open alerts" value={s.open_alerts as number} />
      </div>
      <Card title="Ingestion volume"><Bars data={(s.readings_per_day as never[]) ?? []} x="date" xFormat={(v) => String(v).slice(5)} bars={[{ key: "count", label: "Readings" }]} height={280} /></Card>
    </div>
  );
}

export function FarmMap() {
  const { data } = useApi<MapFarm[]>("/api/admin/farms-map");
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Super Control Centre" title="GPS Farm Map" subtitle="Authorized view of all farms with a saved location. Coordinates are never exposed publicly." />
      <MapView height={560} points={(data ?? []).map((f) => ({ id: f.id, lat: f.lat, lon: f.lon, label: `${f.name} (${f.code})`, color: "#0b4f6c", radius: 6 + Math.min(10, f.tanks * 2),
        popup: <div className="text-xs"><b>{f.name}</b> {f.code}<br />Owner: {f.owner}<br />{f.acreage} acres · {f.tanks} tanks<br />{f.district}, {f.state}<br />GPS ±{f.accuracy_m ?? "?"} m ({f.method})</div> }))} />
      <Card pad={false}><Table rows={data ?? []} rowKey={(f) => f.id} cols={[{ h: "Farm", c: (f) => `${f.name} (${f.code})` }, { h: "Owner", c: (f) => f.owner }, { h: "District", c: (f) => `${f.district}, ${f.state}` },
        { h: "Coordinates", c: (f) => <span className="font-mono text-xs">{f.lat.toFixed(5)}, {f.lon.toFixed(5)}</span> }, { h: "Accuracy", c: (f) => (f.accuracy_m ? `±${f.accuracy_m} m` : "—") }, { h: "Tanks", c: (f) => f.tanks }]} /></Card>
    </div>
  );
}

export function Users() {
  const [role, setRole] = useState("");
  const [q, setQ] = useState("");
  const { data, reload } = useApi<(User & { farm_count: number; last_login_at: string | null })[]>(`/api/admin/users?${role ? `role=${role}&` : ""}${q ? `q=${encodeURIComponent(q)}` : ""}`);
  const [create, setCreate] = useState(false);
  const [edit, setEdit] = useState<User | null>(null);
  const [view, setView] = useState<string | null>(null);
  const detail = useApi<User & { farms: { id: string; code: string; name: string; acreage: number; tank_count: number }[] }>(view ? `/api/admin/users/${view}` : null);
  const base: Field[] = [{ name: "full_name", label: "Full name", required: true }, { name: "mobile", label: "Mobile" },
    { name: "role", label: "Role", type: "select", required: true, options: [["farmer", "Farmer"], ["technician", "Technician / Expert"], ["super_admin", "Super Administrator"]].map(([v, l]) => ({ value: v, label: l })) },
    { name: "state", label: "State" }, { name: "district", label: "District" }, { name: "village", label: "Village" }];
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Super Control Centre" title="User Management" subtitle="Add, edit, suspend and deactivate accounts. Changes take effect immediately (roles are re-checked on every request)."
        actions={<button className="btn-primary" onClick={() => setCreate(true)}>+ Add user</button>} />
      <div className="flex flex-wrap gap-2"><Tabs value={role || "all"} onChange={(v) => setRole(v === "all" ? "" : v)} tabs={[{ id: "all", label: "All" }, { id: "farmer", label: "Farmers" }, { id: "technician", label: "Technicians" }, { id: "super_admin", label: "Admins" }]} />
        <input className="input max-w-xs" placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(u) => u.id} onRow={(u) => setView(u.id)}
          cols={[{ h: "User", c: (u) => <div><div className="font-medium">{u.full_name}</div><div className="text-xs text-slate-500">{u.email}</div></div> },
            { h: "Role", c: (u) => <Badge className={u.role === "super_admin" ? "bg-ocean-800 text-white" : u.role === "technician" ? "bg-amber-100 text-amber-800" : "bg-teal-100 text-teal-800"}>{pretty(u.role)}</Badge> },
            { h: "Location", c: (u) => <span className="text-xs">{[u.village, u.district, u.state].filter(Boolean).join(", ") || "—"}</span> },
            { h: "Farms", c: (u) => u.farm_count }, { h: "Joined", c: (u) => <span className="text-xs">{fmtDateTime(u.created_at)}</span> },
            { h: "Last login", c: (u) => <span className="text-xs">{fmtDateTime(u.last_login_at)}</span> },
            { h: "Status", c: (u) => <Badge className={u.is_active ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"}>{u.is_active ? "Active" : "Suspended"}</Badge> },
            { h: "", c: (u) => <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
              <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEdit(u)}>Edit</button>
              <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { try { await patch(`/api/admin/users/${u.id}`, { is_active: !u.is_active }); void reload(); } catch (e) { alert((e as Error).message); } }}>{u.is_active ? "Suspend" : "Activate"}</button>
            </div> }]} />
      </Card>
      {detail.data && view && <Card title={`Profile — ${detail.data.full_name}`} actions={<button className="btn-ghost text-xs" onClick={() => setView(null)}>Close</button>}>
        <div className="grid gap-2 text-sm md:grid-cols-4"><div>Email: {detail.data.email}</div><div>Mobile: {detail.data.mobile || "—"}</div><div>Role: {pretty(detail.data.role)}</div><div>Farms: {detail.data.farms.length}</div></div>
        <div className="mt-3 flex flex-wrap gap-2">{detail.data.farms.map((f) => <Badge key={f.id}>{f.name} · {f.acreage} ac · {f.tank_count} tanks</Badge>)}</div>
      </Card>}
      <FormModal open={create} onClose={() => setCreate(false)} title="Add user" initial={{ role: "technician" }}
        fields={[...base.slice(0, 1), { name: "email", label: "Email", type: "email", required: true }, { name: "password", label: "Temporary password", type: "password", required: true }, ...base.slice(1)]}
        onSubmit={async (v) => { await post("/api/admin/users", v); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.full_name}`} initial={(edit ?? {}) as unknown as Record<string, unknown>} fields={base}
        onSubmit={async (v) => { await patch(`/api/admin/users/${edit!.id}`, { full_name: v.full_name, mobile: v.mobile, role: v.role, state: v.state, district: v.district, village: v.village }); void reload(); }} />
    </div>
  );
}

const PCAT: Record<string, string> = { feed_shop: "Feed Shop Management", technician: "Technician Management", laboratory: "Laboratory Management", input_shop: "Supplier Management", expert: "Expert Management" };
const DETAIL_HINT: Record<string, string> = {
  feed_shop: '{"feed_categories":["Fish","Shrimp"],"brands":["…"],"delivery":true}', technician: '{"services":["aerator_repair","iot_sensor_installation"],"experience_years":5,"availability":"Mon–Sat","coverage_km":40}',
  laboratory: '{"tests":["water_quality","ammonia","nitrite","pathogen","shrimp_disease_pcr"],"sample_collection":true}', input_shop: '{"products":["Probiotics","Lime"]}', expert: '{"specialties":["Shrimp health"]}',
};

export function Providers() {
  const { category = "feed_shop" } = useParams();
  const { data, reload } = useApi<Provider[]>(`/api/admin/providers?category=${category}`);
  const techUsers = useApi<User[]>(category === "technician" ? "/api/admin/users?role=technician" : null);
  const [edit, setEdit] = useState<(Provider & { details_json?: string }) | null>(null);
  const [create, setCreate] = useState(false);
  const fields: Field[] = [
    { name: "name", label: "Name", required: true, full: true }, { name: "contact_person", label: "Contact person" }, { name: "phone", label: "Phone" }, { name: "email", label: "Email" },
    { name: "address", label: "Address", full: true }, { name: "state", label: "State" }, { name: "district", label: "District" },
    { name: "latitude", label: "Latitude", type: "number", step: "0.000001", required: true }, { name: "longitude", label: "Longitude", type: "number", step: "0.000001", required: true },
    { name: "operating_hours", label: "Operating hours" },
    { name: "listing_source", label: "Listing source", type: "select", options: [["admin_entry", "Admin entry"], ["provider_submitted", "Provider submitted"], ["demo_sample", "Demo sample (not real)"]].map(([v, l]) => ({ value: v, label: l })) },
    ...(category === "technician" ? [{ name: "user_id", label: "Linked technician account", type: "select" as const, options: (techUsers.data ?? []).map((u) => ({ value: u.id, label: u.full_name })) }] : []),
    { name: "details_json", label: "Details (JSON)", type: "textarea", help: `Example: ${DETAIL_HINT[category]}` },
    { name: "verification_note", label: "Verification note", full: true, placeholder: "e.g. Licence checked on 12 Nov 2026 by admin" },
    { name: "verified", label: "Verified business (checked by an administrator)", type: "checkbox" }, { name: "is_active", label: "Active listing", type: "checkbox" },
  ];
  const toBody = (v: Record<string, unknown>) => {
    let details = {};
    try { details = v.details_json ? JSON.parse(String(v.details_json)) : {}; } catch { throw new Error("Details must be valid JSON"); }
    const { details_json: _d, ...rest } = v; void _d;
    return { ...rest, category, details, user_id: v.user_id || null };
  };
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Service management" title={PCAT[category] ?? "Providers"} subtitle="Only admin-verified records are shown as Verified to farmers. Never add invented businesses — use 'demo sample' only for clearly-labelled demonstrations."
        actions={<button className="btn-primary" onClick={() => setCreate(true)}>+ Add listing</button>} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(p) => p.id} empty="No listings"
          cols={[{ h: "Name", c: (p) => <div><div className="font-medium">{p.name}</div><div className="text-xs text-slate-500">{p.address}</div></div> },
            { h: "Contact", c: (p) => <span className="text-xs">{p.contact_person || "—"}<br />{p.phone || "—"}</span> }, { h: "District", c: (p) => p.district || "—" },
            { h: "Source", c: (p) => <Badge className={p.listing_source === "demo_sample" ? "bg-violet-100 text-violet-800" : ""}>{pretty(p.listing_source)}</Badge> },
            { h: "Verified", c: (p) => (p.verified ? <Badge className="bg-emerald-100 text-emerald-800">Verified</Badge> : <Badge className="bg-slate-200">Unverified</Badge>) },
            { h: "Active", c: (p) => (p.is_active ? "Yes" : "No") },
            { h: "", c: (p) => <div className="flex gap-1">
              <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEdit({ ...p, details_json: JSON.stringify(p.details) })}>Edit</button>
              <button className="btn-ghost px-2 py-1 text-xs text-red-600" onClick={async () => { if (confirm("Delete listing?")) { await del(`/api/admin/providers/${p.id}`); void reload(); } }}>Delete</button></div> }]} />
      </Card>
      <FormModal open={create} onClose={() => setCreate(false)} title="Add listing" fields={fields} initial={{ listing_source: "admin_entry", is_active: true, verified: false, details_json: DETAIL_HINT[category] }}
        onSubmit={async (v) => { await post("/api/admin/providers", toBody(v)); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.name}`} fields={fields} initial={(edit ?? {}) as unknown as Record<string, unknown>}
        onSubmit={async (v) => { await put(`/api/admin/providers/${edit!.id}`, toBody(v)); void reload(); }} />
    </div>
  );
}

export function AuditLogs() {
  const [action, setAction] = useState("");
  const { data } = useApi<{ id: number; created_at: string; actor_name: string; actor_role: string; action: string; entity_type: string; entity_id: string; detail: Record<string, unknown>; ip_address: string }[]>(`/api/admin/audit-logs?limit=500${action ? `&action=${action}` : ""}`, 30000);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="System" title="Audit Logs" subtitle="Security-relevant actions, including denied access attempts." actions={<input className="input w-64" placeholder="Filter action (e.g. DENIED, DATASET)" value={action} onChange={(e) => setAction(e.target.value)} />} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(a) => String(a.id)}
          cols={[{ h: "Time", c: (a) => <span className="text-xs">{fmtDateTime(a.created_at)}</span> }, { h: "Actor", c: (a) => <span className="text-xs">{a.actor_name}<br /><span className="text-slate-400">{a.actor_role}</span></span> },
            { h: "Action", c: (a) => <Badge className={a.action.includes("DENIED") || a.action.includes("FAILED") ? "bg-red-100 text-red-700" : ""}>{a.action}</Badge> },
            { h: "Entity", c: (a) => <span className="text-xs">{a.entity_type} {a.entity_id ? `· ${String(a.entity_id).slice(0, 8)}` : ""}</span> },
            { h: "Detail", c: (a) => <code className="text-[11px] text-slate-500">{JSON.stringify(a.detail).slice(0, 140)}</code> }, { h: "IP", c: (a) => <span className="text-xs">{a.ip_address}</span> }]} />
      </Card>
    </div>
  );
}

export function SystemSettings() {
  const profiles = useApi<Profile[]>("/api/species-profiles");
  const scen = useApi<{ available: Record<string, string>; demo_tanks: { id: string; code: string; active: { kind: string; until: string } | null }[] }>("/api/admin/demo/scenarios", 5000);
  const [edit, setEdit] = useState<Profile | null>(null);
  const [json, setJson] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [tank, setTank] = useState("");
  const [minutes, setMinutes] = useState("6");
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="System" title="System Settings" subtitle="Species operating profiles (thresholds + aerator control) and demo-mode scenario controls." />
      <Card title="Species-specific operating profiles">
        <div className="grid gap-4 lg:grid-cols-2">{profiles.data?.map((p) => (
          <div key={p.id} className="rounded-2xl border border-slate-200 p-4">
            <div className="flex items-center justify-between"><div><div className="font-semibold">{p.name}</div><div className="text-xs text-slate-500">{p.group} · {p.culture_type} · {p.key}</div></div>
              <button className="btn-ghost text-xs" onClick={() => { setEdit(p); setJson(JSON.stringify({ thresholds: p.thresholds, control: p.control }, null, 2)); setErr(null); }}>Edit</button></div>
            <div className="mt-3 grid grid-cols-2 gap-1 text-xs">
              {Object.entries(p.thresholds).map(([k, b]) => <div key={k}><b>{pretty(k)}</b>: {b.low ? `≥${b.low[0]}` : ""}{b.low && b.high ? " " : ""}{b.high ? `≤${b.high[0]}` : ""}</div>)}
            </div>
            <div className="mt-2 text-xs text-slate-600">Aerator ON &lt; {p.control.on} · predictive &lt; {p.control.predictive_on} · OFF ≥ {p.control.off} · emergency &lt; {p.control.critical} mg/L</div>
          </div>
        ))}</div>
        {edit && <div className="mt-4 space-y-2">
          <div className="text-sm font-semibold">Editing {edit.name}</div>
          <p className="text-xs text-slate-500">Bands are [normal, warning, high_risk]; beyond high_risk = critical. Require critical &lt; on ≤ predictive_on and on &lt; off.</p>
          <textarea className="input font-mono text-xs" rows={14} value={json} onChange={(e) => setJson(e.target.value)} />
          <ErrorBox error={err} />
          <div className="flex gap-2"><button className="btn-primary" onClick={async () => {
            try { const v = JSON.parse(json); await put(`/api/admin/species-profiles/${edit.id}`, { ...v, notes: edit.notes }); setEdit(null); void profiles.reload(); } catch (e) { setErr((e as Error).message); }
          }}>Save profile</button><button className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button></div>
        </div>}
      </Card>
      <Card title="Demo scenarios (simulated demo tanks only)">
        <Notice tone="sim">Use during a presentation to show the end-to-end loop: a DO crash → alert → automatic aerator activation → recovery. Scenarios only affect tanks flagged as DEMO; real tanks are never touched.</Notice>
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <Select value={tank} onChange={setTank} placeholder="Select demo tank" options={(scen.data?.demo_tanks ?? []).map((t) => ({ value: t.id, label: t.code }))} />
          <Select value={minutes} onChange={setMinutes} options={["2", "4", "6", "10"].map((m) => ({ value: m, label: `${m} minutes` }))} />
          {Object.entries(scen.data?.available ?? {}).map(([k, d]) => (
            <button key={k} title={d} disabled={!tank} className={k === "reset" ? "btn-ghost" : "btn-teal"} onClick={async () => { await post("/api/admin/demo/scenarios", { tank_id: tank, scenario: k, minutes: Number(minutes) }); void scen.reload(); }}>{pretty(k)}</button>
          ))}
        </div>
        <div className="mt-3 space-y-1 text-xs">{scen.data?.demo_tanks.map((t) => <div key={t.id}><b>{t.code}</b>: {t.active ? `${pretty(t.active.kind)} until ${fmtDateTime(t.active.until)}` : "normal operation"}</div>)}</div>
        <ul className="mt-3 list-disc pl-5 text-xs text-slate-500">{Object.entries(scen.data?.available ?? {}).map(([k, d]) => <li key={k}><b>{pretty(k)}</b> — {d}</li>)}</ul>
      </Card>
    </div>
  );
}

export function PredictionLogs() {
  const tanks = useApi<Tank[]>("/api/tanks");
  const [t, setT] = useState("");
  const { data } = useApi<{ id: number; created_at: string; tank_code: string; farm_code: string; do_15: number | null; do_30: number | null; do_60: number | null; risk_level: string | null; risk_confidence: number | null; model_version_id: string | null; data_source: string }[]>(`/api/admin/ml/prediction-logs?limit=500${t ? `&tank_id=${t}` : ""}`, 30000);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Data & AI" title="Prediction Logs" subtitle="Every stored model prediction with its model version and the data source it was based on."
        actions={<Select value={t} onChange={setT} placeholder="All tanks" options={(tanks.data ?? []).map((x) => ({ value: x.id, label: x.code }))} />} />
      <Card pad={false}><Table rows={data ?? []} rowKey={(p) => String(p.id)} empty="No predictions"
        cols={[{ h: "Time", c: (p) => fmtDateTime(p.created_at) }, { h: "Tank", c: (p) => `${p.tank_code} (${p.farm_code})` }, { h: "DO +15", c: (p) => p.do_15 ?? "—" }, { h: "DO +30", c: (p) => p.do_30 ?? "—" }, { h: "DO +60", c: (p) => p.do_60 ?? "—" },
          { h: "Risk", c: (p) => p.risk_level ?? "—" }, { h: "Confidence", c: (p) => (p.risk_confidence != null ? `${Math.round(p.risk_confidence * 100)}%` : "—") },
          { h: "Model version", c: (p) => <code className="text-[11px]">{p.model_version_id?.slice(0, 8) ?? "—"}</code> }, { h: "Data", c: (p) => <Badge className={p.data_source === "simulated" ? "bg-violet-100 text-violet-800" : ""}>{p.data_source}</Badge> }]} /></Card>
    </div>
  );
}
