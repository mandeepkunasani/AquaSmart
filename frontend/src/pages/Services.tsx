import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import MapView from "../components/MapView";
import { AuthImage, Badge, Card, Empty, ErrorBox, FormModal, Modal, Notice, PageHeader, Select, Spinner, Table, type Field } from "../components/ui";
import { download, patch, post, upload } from "../lib/api";
import { useAuth, type User } from "../lib/auth";
import { fmtDate, fmtDateTime, pretty } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Farm, Provider, ServiceReq, Tank } from "../lib/types";

const CAT: Record<string, { title: string; color: string; blurb: string }> = {
  feed_shop: { title: "Nearby Feed Shops", color: "#0b4f6c", blurb: "Fish and shrimp feed suppliers, brands and delivery." },
  technician: { title: "Nearby Technicians", color: "#d97706", blurb: "Aerator repair, IoT/CCTV installation, electrical and pond equipment servicing." },
  laboratory: { title: "Nearby Laboratories", color: "#7c3aed", blurb: "Water-quality, ammonia/nitrite, pathogen and disease testing." },
  input_shop: { title: "Medicine and Input Centres", color: "#db2777", blurb: "Authorized aquaculture input suppliers. AquaSmart never prescribes medicines or treatments." },
  expert: { title: "Aquaculture Experts", color: "#0891b2", blurb: "Consultants, fish health experts, shrimp specialists and aquaculture veterinarians." },
};

function Details({ p }: { p: Provider }) {
  const d = p.details as Record<string, unknown>;
  return (
    <div className="flex flex-wrap gap-1">
      {Object.entries(d).map(([k, v]) => Array.isArray(v) ? (v as string[]).map((x) => <Badge key={k + x} className="bg-slate-100 text-slate-700">{pretty(String(x))}</Badge>)
        : typeof v === "boolean" ? <Badge key={k} className={v ? "bg-emerald-50 text-emerald-700" : "bg-slate-100"}>{pretty(k)}: {v ? "yes" : "no"}</Badge>
        : <Badge key={k} className="bg-slate-100 text-slate-700">{pretty(k)}: {String(v)}</Badge>)}
    </div>
  );
}

export function Nearby() {
  const { category = "feed_shop" } = useParams();
  const cfg = CAT[category] ?? CAT.feed_shop;
  const farms = useApi<Farm[]>("/api/farms");
  const [origin, setOrigin] = useState<{ mode: "farm" | "gps"; farmId?: string; lat?: number; lon?: number }>({ mode: "farm" });
  const [radius, setRadius] = useState("50");
  const [q, setQ] = useState("");
  const [verified, setVerified] = useState(false);
  const [gpsErr, setGpsErr] = useState<string | null>(null);
  const [enq, setEnq] = useState<{ p: Provider; kind: string } | null>(null);
  const farmWithLoc = farms.data?.find((f) => f.latitude != null);
  const farmId = origin.farmId ?? farmWithLoc?.id;
  const qs = origin.mode === "gps" && origin.lat != null ? `lat=${origin.lat}&lon=${origin.lon}` : farmId ? `farm_id=${farmId}` : null;
  const res = useApi<{ origin: { lat: number; lon: number }; results: Provider[]; notice: string; count: number }>(
    qs ? `/api/services/nearby?category=${category}&${qs}&radius_km=${radius}${q ? `&q=${encodeURIComponent(q)}` : ""}${verified ? "&verified_only=true" : ""}` : null);
  const useGps = () => {
    setGpsErr(null);
    navigator.geolocation?.getCurrentPosition((p) => setOrigin({ mode: "gps", lat: p.coords.latitude, lon: p.coords.longitude }),
      (e) => setGpsErr(e.code === 1 ? "Location permission denied — using your farm location instead." : e.message), { enableHighAccuracy: true, timeout: 15000 });
  };
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="AquaSmart Nearby Services" title={cfg.title} subtitle={cfg.blurb}
        actions={<>
          <Select value={origin.mode === "gps" ? "__gps" : farmId ?? ""} onChange={(v) => (v === "__gps" ? useGps() : setOrigin({ mode: "farm", farmId: v }))}
            options={[...(farms.data ?? []).filter((f) => f.latitude != null).map((f) => ({ value: f.id, label: `From farm: ${f.name}` })), { value: "__gps", label: "From my current location (GPS)" }]} />
          <Select value={radius} onChange={setRadius} options={["10", "25", "50", "100", "200"].map((r) => ({ value: r, label: `${r} km` }))} />
        </>} />
      <div className="flex flex-wrap items-center gap-3">
        <input className="input max-w-xs" placeholder="Search name or district…" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-teal-500" checked={verified} onChange={(e) => setVerified(e.target.checked)} />Verified listings only</label>
      </div>
      <ErrorBox error={gpsErr} />
      {!qs && farms.data && <Notice tone="warn">Save your farm's GPS location (My Farms) or allow location access to search nearby services.</Notice>}
      {res.error && <ErrorBox error={res.error} />}
      {res.data && <>
        <Notice>{res.data.notice} Listings marked <b>Unverified</b> or <b>[SAMPLE]</b> are not confirmed businesses.</Notice>
        <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
          <MapView height={520} origin={{ lat: res.data.origin.lat, lon: res.data.origin.lon, label: origin.mode === "gps" ? "You" : "Farm" }}
            points={res.data.results.map((p) => ({ id: p.id, lat: p.latitude, lon: p.longitude, label: `${p.name} · ${p.distance_km} km`, color: p.verified ? cfg.color : "#94a3b8",
              popup: <div className="text-xs"><b>{p.name}</b><br />{p.address}<br />{p.phone}</div> }))} />
          <div className="space-y-3">
            {res.data.count === 0 && <Empty title="No listings found">No admin-approved directory records within {radius} km. AquaSmart does not invent businesses.</Empty>}
            {res.data.results.map((p) => (
              <div key={p.id} className="card p-4">
                <div className="flex items-start justify-between gap-2">
                  <div><div className="font-semibold text-ocean-900">{p.name}</div><div className="text-xs text-slate-500">{p.address}{p.district ? ` · ${p.district}` : ""}</div></div>
                  <div className="text-right"><div className="text-lg font-semibold tabular-nums text-ocean-800">{p.distance_km} km</div>
                    {p.verified ? <Badge className="bg-emerald-100 text-emerald-800">✓ Verified</Badge> : <Badge className="bg-slate-200 text-slate-700">Unverified</Badge>}</div>
                </div>
                <div className="mt-2 text-xs text-slate-600">{p.operating_hours && <>Hours: {p.operating_hours} · </>}{p.contact_person && <>Contact: {p.contact_person} · </>}{p.phone || "No phone listed"}</div>
                <div className="mt-2"><Details p={p} /></div>
                {p.verification_note && <div className="mt-2 text-[11px] text-slate-400">{p.verification_note}</div>}
                <div className="mt-3 flex flex-wrap gap-2">
                  {p.phone && <a className="btn-teal py-1 text-xs" href={`tel:${p.phone}`}>Call</a>}
                  {p.directions_url && <a className="btn-ghost py-1 text-xs" href={p.directions_url} target="_blank" rel="noreferrer">Directions</a>}
                  <button className="btn-ghost py-1 text-xs" onClick={() => setEnq({ p, kind: "enquiry" })}>Enquiry</button>
                  {category === "feed_shop" && <button className="btn-ghost py-1 text-xs" onClick={() => setEnq({ p, kind: "quotation" })}>Request quotation</button>}
                  {category === "laboratory" && <a className="btn-ghost py-1 text-xs" href="/lab-reports">Request sample testing</a>}
                  {category === "technician" && <a className="btn-ghost py-1 text-xs" href="/technician-support">Raise service request</a>}
                </div>
              </div>
            ))}
          </div>
        </div>
      </>}
      <FormModal open={!!enq} onClose={() => setEnq(null)} title={`${pretty(enq?.kind)} — ${enq?.p.name}`} initial={{ farm_id: farmId, message: "" }}
        fields={[{ name: "farm_id", label: "Farm", type: "select", options: (farms.data ?? []).map((f) => ({ value: f.id, label: f.name })) },
          { name: "message", label: "Message", type: "textarea", required: true, placeholder: enq?.kind === "quotation" ? "e.g. 500 kg shrimp feed 1.8 mm, delivery to farm" : "Your question" }]}
        onSubmit={async (v) => { await post("/api/services/enquiries", { ...v, provider_id: enq!.p.id, kind: enq!.kind }); alert("Enquiry recorded. Please also call the provider to confirm."); }} />
    </div>
  );
}

/* ================================ SERVICE REQUESTS ================================ */
const REQ_CATS = ["aerator_repair", "iot_sensor_installation", "cctv_installation", "electrical_maintenance", "water_quality_equipment", "pond_equipment_servicing", "other"];
export const STATUS_STYLE: Record<string, string> = { open: "bg-sky-100 text-sky-800", assigned: "bg-violet-100 text-violet-800", accepted: "bg-indigo-100 text-indigo-800",
  in_progress: "bg-amber-100 text-amber-800", completed: "bg-emerald-100 text-emerald-800", closed: "bg-slate-200 text-slate-700", cancelled: "bg-slate-200 text-slate-500" };

export function RequestDetail({ r, onChange }: { r: ServiceReq; onChange: () => void }) {
  const { user } = useAuth();
  const [note, setNote] = useState("");
  const [extra, setExtra] = useState({ inspection_notes: r.inspection_notes, repair_notes: r.repair_notes, outcome: r.outcome });
  const [err, setErr] = useState<string | null>(null);
  const techs = useApi<User[]>(user?.role === "super_admin" ? "/api/admin/users?role=technician" : null);
  const [tech, setTech] = useState("");
  const setStatus = async (status: string) => {
    setErr(null);
    try { await post(`/api/service-requests/${r.id}/status`, { status, note, ...(user?.role === "technician" ? extra : {}) }); setNote(""); onChange(); } catch (e) { setErr((e as Error).message); }
  };
  const next = user?.role === "technician" ? ["accepted", "in_progress", "completed"] : user?.role === "farmer" ? ["closed", "cancelled"] : ["in_progress", "completed", "closed", "cancelled"];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2"><Badge className={STATUS_STYLE[r.status]}>{pretty(r.status)}</Badge><Badge>{pretty(r.category)}</Badge><Badge>Priority: {r.priority}</Badge></div>
      <p className="text-sm">{r.description}</p>
      <dl className="grid grid-cols-2 gap-2 text-sm">
        {[["Farm", `${r.farm_name} (${r.farm_code})`], ["Tank", r.tank_code ?? "—"], ["Farmer", r.farmer_name], ["Farmer mobile", r.farmer_mobile ?? "hidden"],
          ["Technician", r.technician_name ?? "Not assigned"], ["Created", fmtDateTime(r.created_at)]].map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>)}
      </dl>
      {r.location ? <div className="space-y-2"><MapView height={200} points={[{ id: "f", lat: r.location.lat, lon: r.location.lon, label: r.farm_name, color: "#0b4f6c" }]} />
        <a href={r.location.directions_url} target="_blank" rel="noreferrer" className="btn-ghost text-xs">Open in map / navigate</a></div>
        : <p className="text-xs text-slate-500">Farm location {r.share_location ? "not saved" : "not shared for this request"}.</p>}
      {(r.photos.length > 0 || r.service_photos.length > 0) && <div className="grid grid-cols-3 gap-2">
        {r.photos.map((p) => <AuthImage key={p} path={p} alt="farmer photo" className="aspect-square w-full rounded-lg object-cover" />)}
        {r.service_photos.map((p) => <div key={p} className="relative"><AuthImage path={p} alt="service photo" className="aspect-square w-full rounded-lg object-cover" /><span className="absolute left-1 top-1"><Badge className="bg-teal-500 text-white">Service</Badge></span></div>)}
      </div>}
      {(r.inspection_notes || r.repair_notes || r.outcome) && user?.role !== "technician" && <div className="rounded-xl bg-slate-50 p-3 text-sm">
        {r.inspection_notes && <p><b>Inspection:</b> {r.inspection_notes}</p>}{r.repair_notes && <p><b>Repairs:</b> {r.repair_notes}</p>}{r.outcome && <p><b>Outcome:</b> {r.outcome}</p>}</div>}
      <div><div className="mb-1 text-xs font-semibold text-slate-500">Timeline</div>
        <ol className="space-y-1 border-l-2 border-slate-200 pl-3 text-xs">{r.updates.map((u) => <li key={u.id}><b>{pretty(u.status)}</b> by {pretty(u.actor_role)} · {fmtDateTime(u.ts)}{u.note && <> — {u.note}</>}</li>)}</ol></div>
      {user?.role === "super_admin" && <div className="flex gap-2"><Select value={tech} onChange={setTech} placeholder="Assign technician…" options={(techs.data ?? []).map((t) => ({ value: t.id, label: t.full_name }))} />
        <button className="btn-primary" disabled={!tech} onClick={async () => { await post(`/api/service-requests/${r.id}/assign`, { technician_id: tech }); onChange(); }}>Assign</button></div>}
      {user?.role === "technician" && !["completed", "closed", "cancelled"].includes(r.status) && <div className="grid gap-2">
        {(["inspection_notes", "repair_notes", "outcome"] as const).map((k) => <label key={k}><span className="label">{pretty(k)}</span><textarea className="input" rows={2} value={extra[k]} onChange={(e) => setExtra({ ...extra, [k]: e.target.value })} /></label>)}
        <label className="btn-ghost cursor-pointer text-xs">Upload service photo<input type="file" accept="image/*" capture="environment" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append("file", f); await upload(`/api/service-requests/${r.id}/photos`, fd); onChange(); }} /></label>
      </div>}
      {user?.role === "farmer" && !["closed", "cancelled"].includes(r.status) && <label className="btn-ghost cursor-pointer text-xs">Add photo<input type="file" accept="image/*" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append("file", f); await upload(`/api/service-requests/${r.id}/photos`, fd); onChange(); }} /></label>}
      {!["closed", "cancelled"].includes(r.status) && <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
        <input className="input flex-1" placeholder="Note for this update" value={note} onChange={(e) => setNote(e.target.value)} />
        {next.map((s) => <button key={s} className="btn-ghost text-xs" onClick={() => setStatus(s)}>{pretty(s)}</button>)}
      </div>}
      <ErrorBox error={err} />
    </div>
  );
}

export function RequestList({ title, eyebrow, canCreate }: { title: string; eyebrow: string; canCreate: boolean }) {
  const { data, reload } = useApi<ServiceReq[]>("/api/service-requests", 20000);
  const farms = useApi<Farm[]>(canCreate ? "/api/farms" : null);
  const tanks = useApi<Tank[]>(canCreate ? "/api/tanks" : null);
  const aer = useApi<{ id: string; code: string }[]>(canCreate ? "/api/aerators" : null);
  const devs = useApi<{ id: string; device_uid: string }[]>(canCreate ? "/api/devices" : null);
  const [sel, setSel] = useState<string | null>(null);
  const [create, setCreate] = useState(false);
  const current = data?.find((r) => r.id === sel);
  const fields: Field[] = [
    { name: "farm_id", label: "Farm", type: "select", required: true, options: (farms.data ?? []).map((f) => ({ value: f.id, label: f.name })) },
    { name: "category", label: "Problem type", type: "select", required: true, options: REQ_CATS.map((c) => ({ value: c, label: pretty(c) })) },
    { name: "tank_id", label: "Affected tank", type: "select", options: (tanks.data ?? []).map((t) => ({ value: t.id, label: t.code })) },
    { name: "aerator_id", label: "Aerator", type: "select", options: (aer.data ?? []).map((a) => ({ value: a.id, label: a.code })) },
    { name: "device_id", label: "Device", type: "select", options: (devs.data ?? []).map((d) => ({ value: d.id, label: d.device_uid })) },
    { name: "priority", label: "Priority", type: "select", options: ["low", "normal", "high", "urgent"].map((p) => ({ value: p, label: pretty(p) })) },
    { name: "description", label: "Describe the problem", type: "textarea", required: true },
    { name: "share_location", label: "Share my farm's GPS location with the assigned technician", type: "checkbox", full: true },
  ];
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={eyebrow} title={title} subtitle="Request technician visits, track status and review service reports."
        actions={canCreate && <button className="btn-primary" onClick={() => setCreate(true)}>+ Request technician visit</button>} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(r) => r.id} onRow={(r) => setSel(r.id)} empty="No service requests"
          cols={[{ h: "Request", c: (r) => <div><div className="font-semibold">{r.code}</div><div className="text-xs text-slate-500">{pretty(r.category)}</div></div> },
            { h: "Farm", c: (r) => <span className="text-xs">{r.farm_name}{r.tank_code ? ` · ${r.tank_code}` : ""}</span> },
            { h: "Description", c: (r) => <span className="line-clamp-2 max-w-md text-xs">{r.description}</span> },
            { h: "Priority", c: (r) => <Badge className={r.priority === "urgent" ? "bg-red-100 text-red-700" : ""}>{r.priority}</Badge> },
            { h: "Technician", c: (r) => r.technician_name ?? "—" }, { h: "Status", c: (r) => <Badge className={STATUS_STYLE[r.status]}>{pretty(r.status)}</Badge> },
            { h: "Updated", c: (r) => <span className="text-xs">{fmtDateTime(r.updated_at)}</span> }]} />
      </Card>
      <Modal open={!!current} onClose={() => setSel(null)} title={`${current?.code} — ${pretty(current?.category)}`} wide>{current && <RequestDetail r={current} onChange={reload} />}</Modal>
      <FormModal open={create} onClose={() => setCreate(false)} title="Request a technician visit" fields={fields} initial={{ farm_id: farms.data?.[0]?.id, priority: "normal", share_location: false }}
        onSubmit={async (v) => { await post("/api/service-requests", { ...v, tank_id: v.tank_id || null, aerator_id: v.aerator_id || null, device_id: v.device_id || null }); void reload(); }} />
    </div>
  );
}

/* ================================ LAB ================================ */
type Sample = { id: string; code: string; farm_id: string; farm_code: string; tank_code: string | null; laboratory_name: string | null; collection_date: string | null; test_parameters: string[]; status: string; results: Record<string, string>; report_file: string | null; verification_status: string; notes: string; created_at: string };
const TESTS = ["water_quality", "ammonia", "nitrite", "pathogen", "shrimp_disease_pcr", "fish_health"];

export function LabReports({ admin = false }: { admin?: boolean }) {
  const { data, reload } = useApi<Sample[]>("/api/lab-samples");
  const farms = useApi<Farm[]>("/api/farms");
  const tanks = useApi<Tank[]>("/api/tanks");
  const locFarm = farms.data?.find((f) => f.latitude != null);
  const labs = useApi<{ results: Provider[] }>(locFarm ? `/api/services/nearby?category=laboratory&farm_id=${locFarm.id}&radius_km=200` : null);
  const labList = labs.data?.results ?? [];
  const [create, setCreate] = useState(false);
  const [res, setRes] = useState<Sample | null>(null);
  const [tests, setTests] = useState<string[]>(["water_quality"]);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Services" title="Laboratory Reports" subtitle="Request sample testing, upload laboratory reports and track verification. Only verified results are linked into the approved AI dataset pipeline."
        actions={!admin && <button className="btn-primary" onClick={() => setCreate(true)}>+ Request sample testing</button>} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(s) => s.id} empty="No laboratory samples"
          cols={[{ h: "Sample", c: (s) => <div><div className="font-semibold">{s.code}</div><div className="text-xs text-slate-500">{fmtDate(s.created_at)}</div></div> },
            { h: "Farm / tank", c: (s) => <span className="text-xs">{s.farm_code}{s.tank_code ? ` · ${s.tank_code}` : ""}</span> },
            { h: "Laboratory", c: (s) => <span className="text-xs">{s.laboratory_name ?? "—"}</span> }, { h: "Collected", c: (s) => fmtDate(s.collection_date) },
            { h: "Tests", c: (s) => <div className="flex flex-wrap gap-1">{s.test_parameters.map((t) => <Badge key={t}>{pretty(t)}</Badge>)}</div> },
            { h: "Status", c: (s) => <Badge>{pretty(s.status)}</Badge> },
            { h: "Results", c: (s) => Object.keys(s.results).length ? <span className="text-xs">{Object.entries(s.results).map(([k, v]) => `${k}: ${v}`).join("; ")}</span> : "—" },
            { h: "Verification", c: (s) => <Badge className={s.verification_status === "verified" ? "bg-emerald-100 text-emerald-800" : s.verification_status === "rejected" ? "bg-red-100 text-red-700" : "bg-amber-100 text-amber-800"}>{s.verification_status}</Badge> },
            { h: "", c: (s) => <div className="flex flex-wrap gap-1">
              {s.report_file && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => download(`/api/media/${s.report_file}`, `${s.code}_report${s.report_file!.slice(s.report_file!.lastIndexOf("."))}`)}>Report</button>}
              {!admin && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setRes(s)}>Enter results</button>}
              {!admin && <label className="btn-ghost cursor-pointer px-2 py-1 text-xs">Upload report<input type="file" accept="application/pdf,image/*" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append("file", f); await upload(`/api/lab-samples/${s.id}/report`, fd); void reload(); }} /></label>}
              {admin && s.verification_status === "unverified" && <>
                <button className="btn-teal px-2 py-1 text-xs" onClick={async () => { await post(`/api/lab-samples/${s.id}/verify`, { verification_status: "verified" }); void reload(); }}>Verify</button>
                <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { await post(`/api/lab-samples/${s.id}/verify`, { verification_status: "rejected" }); void reload(); }}>Reject</button></>}
            </div> }]} />
      </Card>
      <FormModal open={create} onClose={() => setCreate(false)} title="Request sample testing" initial={{ farm_id: farms.data?.[0]?.id }}
        fields={[{ name: "farm_id", label: "Farm", type: "select", required: true, options: (farms.data ?? []).map((f) => ({ value: f.id, label: f.name })) },
          { name: "tank_id", label: "Tank", type: "select", options: (tanks.data ?? []).map((t) => ({ value: t.id, label: t.code })) },
          { name: "laboratory_id", label: "Laboratory", type: "select", options: labList.map((l) => ({ value: l.id, label: `${l.name} (${l.distance_km} km)` })) },
          { name: "collection_date", label: "Sample collection date", type: "date" }, { name: "notes", label: "Notes", type: "textarea" }]}
        extra={<div><span className="label">Tests</span><div className="flex flex-wrap gap-2">{TESTS.map((t) => (
          <label key={t} className="flex items-center gap-1.5 rounded-lg border border-slate-200 px-2 py-1 text-xs"><input type="checkbox" className="accent-teal-500" checked={tests.includes(t)} onChange={(e) => setTests(e.target.checked ? [...tests, t] : tests.filter((x) => x !== t))} />{pretty(t)}</label>))}</div></div>}
        onSubmit={async (v) => { await post("/api/lab-samples", { ...v, tank_id: v.tank_id || null, laboratory_id: v.laboratory_id || null, collection_date: v.collection_date || null, test_parameters: tests }); void reload(); }} />
      <FormModal open={!!res} onClose={() => setRes(null)} title={`Results — ${res?.code}`} initial={res?.results ?? {}}
        fields={(res?.test_parameters ?? []).map((t) => ({ name: t, label: `${pretty(t)} result (as written on the lab report)` }))}
        onSubmit={async (v) => { await post(`/api/lab-samples/${res!.id}/results`, { results: v, status: "reported" }); void reload(); }} />
    </div>
  );
}

/* ================================ ASSISTANT ================================ */
type Msg = { role: "user" | "bot"; text: string; table?: Record<string, unknown>[] | null; used?: string[]; examples?: string[] | null };

export function Assistant() {
  const ex = useApi<string[]>("/api/assistant/examples");
  const [msgs, setMsgs] = useState<Msg[]>([{ role: "bot", text: "Hello! I answer questions using only your own farm records — live readings, alerts, aerator logs and the AquaSmart service directory. I never make up readings, diagnoses or businesses." }]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  const ask = async (q: string) => {
    if (!q.trim()) return;
    setMsgs((m) => [...m, { role: "user", text: q }]); setInput(""); setBusy(true);
    try { const r = await post<{ answer: string; table: Record<string, unknown>[] | null; data_used: string[]; examples: string[] | null }>("/api/assistant", { message: q });
      setMsgs((m) => [...m, { role: "bot", text: r.answer, table: r.table, used: r.data_used, examples: r.examples }]);
    } catch (e) { setMsgs((m) => [...m, { role: "bot", text: `Sorry — ${(e as Error).message}` }]); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Overview" title="AquaSmart AI Assistant" subtitle="Ask about your ponds in plain language. Answers are grounded in your authorised records." />
      <div className="grid gap-6 xl:grid-cols-[1fr_300px]">
        <div className="card flex h-[calc(100vh-240px)] min-h-[480px] flex-col">
          <div className="flex-1 space-y-4 overflow-y-auto p-5">
            {msgs.map((m, i) => (
              <div key={i} className={`flex ${m.role === "user" ? "justify-end" : ""}`}>
                <div className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${m.role === "user" ? "bg-ocean-800 text-white" : "bg-slate-100 text-slate-800"}`}>
                  <div className="whitespace-pre-line">{m.text}</div>
                  {m.table && m.table.length > 0 && <div className="mt-3 overflow-x-auto rounded-xl bg-white">
                    <table className="min-w-full text-xs"><thead><tr>{Object.keys(m.table[0]).map((k) => <th key={k} className="th">{k}</th>)}</tr></thead>
                      <tbody>{m.table.map((r, j) => <tr key={j} className="border-t border-slate-100">{Object.values(r).map((v, k) => <td key={k} className="px-3 py-1.5">{String(v ?? "—")}</td>)}</tr>)}</tbody></table></div>}
                  {m.examples && <div className="mt-2 flex flex-wrap gap-1">{m.examples.map((e) => <button key={e} className="rounded-full bg-white px-2.5 py-1 text-xs ring-1 ring-slate-200 hover:bg-teal-50" onClick={() => ask(e)}>{e}</button>)}</div>}
                  {m.used && m.used.length > 0 && <div className="mt-2 text-[10px] text-slate-500">Data used: {[...new Set(m.used)].join(", ")}</div>}
                </div>
              </div>
            ))}
            {busy && <div className="text-xs text-slate-400">Looking at your records…</div>}
            <div ref={end} />
          </div>
          <form className="flex gap-2 border-t border-slate-100 p-3" onSubmit={(e) => { e.preventDefault(); void ask(input); }}>
            <input className="input" placeholder="e.g. Is my dissolved oxygen decreasing?" value={input} onChange={(e) => setInput(e.target.value)} maxLength={500} />
            <button className="btn-primary" disabled={busy}>Ask</button>
          </form>
        </div>
        <Card title="Try asking">
          <div className="flex flex-col gap-1.5">{(ex.data ?? []).map((e) => <button key={e} onClick={() => ask(e)} className="rounded-xl px-3 py-2 text-left text-sm text-slate-700 hover:bg-teal-50">{e}</button>)}</div>
        </Card>
      </div>
    </div>
  );
}

/* ================================ PROFILE & SETTINGS ================================ */
export function Profile() {
  const { user, setUser } = useAuth();
  const stats = useApi<Record<string, number | string>>("/api/profile/stats");
  const [edit, setEdit] = useState(false);
  const [pw, setPw] = useState(false);
  if (!user) return <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Account" title="My Profile" actions={<><button className="btn-ghost" onClick={() => setPw(true)}>Change password</button><button className="btn-primary" onClick={() => setEdit(true)}>Edit profile</button></>} />
      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <Card>
          <div className="flex flex-col items-center text-center">
            {user.avatar_path ? <AuthImage path={user.avatar_path} alt="avatar" className="h-24 w-24 rounded-full object-cover" />
              : <div className="flex h-24 w-24 items-center justify-center rounded-full bg-teal-100 text-3xl font-semibold text-ocean-800">{user.full_name[0]}</div>}
            <div className="mt-3 text-lg font-semibold">{user.full_name}</div><div className="text-sm text-slate-500">{user.email}</div>
            <Badge className="mt-2 bg-ocean-800 text-white">{pretty(user.role)}</Badge>
            <label className="btn-ghost mt-4 cursor-pointer text-xs">Upload picture<input type="file" accept="image/*" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append("file", f); setUser(await upload<User>("/api/profile/avatar", fd)); }} /></label>
          </div>
        </Card>
        <div className="space-y-6">
          <Card title="Details"><dl className="grid grid-cols-2 gap-3 text-sm md:grid-cols-3">
            {[["Mobile", user.mobile], ["State", user.state], ["District", user.district], ["Village", user.village], ["Member since", fmtDate(user.created_at)]].map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium">{v || "—"}</dd></div>)}
          </dl></Card>
          {user.role === "farmer" && stats.data && <Card title="My farm statistics"><div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[["Farms", stats.data.farms], ["Acreage", stats.data.acreage], ["Tanks", stats.data.tanks], ["Fish tanks", stats.data.fish_tanks], ["Shrimp tanks", stats.data.shrimp_tanks]].map(([k, v]) => <div key={String(k)} className="rounded-xl bg-slate-50 p-3"><div className="text-xs text-slate-500">{k}</div><div className="text-xl font-semibold">{v}</div></div>)}
          </div></Card>}
        </div>
      </div>
      <FormModal open={edit} onClose={() => setEdit(false)} title="Edit profile" initial={user as unknown as Record<string, unknown>}
        fields={[{ name: "full_name", label: "Full name", required: true }, { name: "mobile", label: "Mobile" }, { name: "state", label: "State" }, { name: "district", label: "District" }, { name: "village", label: "Village" }]}
        onSubmit={async (v) => { setUser(await patch<User>("/api/profile", { full_name: v.full_name, mobile: v.mobile, state: v.state, district: v.district, village: v.village })); }} />
      <FormModal open={pw} onClose={() => setPw(false)} title="Change password" initial={{}}
        fields={[{ name: "current_password", label: "Current password", type: "password", required: true }, { name: "new_password", label: "New password", type: "password", required: true, help: "Min 8 characters, letters and numbers" }]}
        onSubmit={async (v) => { await post("/api/profile/password", v); alert("Password changed"); }} />
    </div>
  );
}

export function Settings() {
  const { user, setUser } = useAuth();
  const [msg, setMsg] = useState<string | null>(null);
  if (!user) return null;
  const toggle = async (k: "share_location_with_services" | "notify_email" | "notify_sms", v: boolean) => { setUser(await patch<User>("/api/profile", { [k]: v })); setMsg("Saved"); };
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Account" title="Settings" subtitle="Privacy, location and notification preferences." />
      {msg && <Notice tone="ok">{msg}</Notice>}
      <Card title="Privacy & location">
        <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 accent-teal-500" checked={user.share_location_with_services} onChange={(e) => toggle("share_location_with_services", e.target.checked)} />
          <span><b>Allow nearby-service search to use my farm location by default.</b><br /><span className="text-slate-500">Your precise coordinates are never shown publicly. Technicians only see your location when you tick "share location" on a specific service request. Browser GPS is only read after you allow it, each time.</span></span></label>
      </Card>
      <Card title="Notifications">
        <div className="space-y-3 text-sm">
          <label className="flex items-center gap-3"><input type="checkbox" className="accent-teal-500" checked={user.notify_email} onChange={(e) => toggle("notify_email", e.target.checked)} />Email me high and critical alerts</label>
          <label className="flex items-center gap-3"><input type="checkbox" className="accent-teal-500" checked={user.notify_sms} onChange={(e) => toggle("notify_sms", e.target.checked)} />SMS alerts <Badge>Integration pending — needs an SMS gateway</Badge></label>
          <p className="text-xs text-slate-500">In-app notifications are always on.</p>
        </div>
      </Card>
    </div>
  );
}
