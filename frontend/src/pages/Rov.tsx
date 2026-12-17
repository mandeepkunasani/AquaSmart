import { useState } from "react";
import { Badge, Card, ErrorBox, Notice, PageHeader, Select, Spinner, Table } from "../components/ui";
import { del, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Farm, Tank } from "../lib/types";

interface Rov { id: string; farm_id: string; code: string; name: string; max_depth_m: number | null; tether_length_m: number | null; connection: string; design_notes: Record<string, string> }
interface Sess { id: string; rov_id: string; tank_id: string | null; started_at: string; ended_at: string | null; notes: string; video_id: string | null }
interface Caps { notes: string[]; planned_components: string[] }

export function RovManagement() {
  const { user } = useAuth();
  const caps = useApi<Caps>("/api/rov/capabilities");
  const devs = useApi<Rov[]>("/api/rov/devices");
  const sess = useApi<Sess[]>("/api/rov/sessions");
  const farms = useApi<Farm[]>("/api/farms");
  const tanks = useApi<Tank[]>("/api/tanks");
  const [f, setF] = useState({ farm_id: "", code: "", name: "", max_depth_m: "", tether_length_m: "", camera: "" });
  const [s, setS] = useState({ rov_id: "", tank_id: "", notes: "" });
  const [err, setErr] = useState<string | null>(null);
  const canWrite = user?.role !== "technician";
  const run = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); devs.reload(); sess.reload(); } catch (e) { setErr((e as Error).message); } };
  const farmId = f.farm_id || farms.data?.[0]?.id || "";
  const rovId = s.rov_id || devs.data?.[0]?.id || "";

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Underwater Intelligence" title="ROV Management" subtitle="Design registry and manual inspection log. No ROV hardware is integrated in this build." />
      <Notice tone="warn"><b>No ROV is connected.</b> Registering an ROV records an asset and design entry only. There is no live video, telemetry, motor control or emergency-stop link until real, tested hardware is integrated.
        {caps.data?.notes.map((n) => <span key={n}> {n}</span>)}</Notice>
      <ErrorBox error={err} />
      {canWrite && <Card title="Register an ROV (design entry)">
        <form className="grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          await post("/api/rov/devices", { farm_id: farmId, code: f.code, name: f.name, max_depth_m: f.max_depth_m ? Number(f.max_depth_m) : null,
            tether_length_m: f.tether_length_m ? Number(f.tether_length_m) : null, design_notes: f.camera ? { camera: f.camera } : {} });
          setF({ ...f, code: "", name: "", camera: "" }); }); }}>
          <Select value={farmId} onChange={(v) => setF({ ...f, farm_id: v })} options={(farms.data ?? []).map((x) => ({ value: x.id, label: x.name }))} />
          <input className="input" placeholder="ROV code (e.g. ROV-01)" required value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
          <input className="input" placeholder="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input className="input" type="number" step="any" placeholder="Design max depth (m)" value={f.max_depth_m} onChange={(e) => setF({ ...f, max_depth_m: e.target.value })} />
          <input className="input" type="number" step="any" placeholder="Tether length (m)" value={f.tether_length_m} onChange={(e) => setF({ ...f, tether_length_m: e.target.value })} />
          <input className="input" placeholder="Planned camera (e.g. action camera in housing)" value={f.camera} onChange={(e) => setF({ ...f, camera: e.target.value })} />
          <button className="btn-primary md:col-span-3">Register</button>
        </form>
        <p className="mt-2 text-xs text-slate-500">Planned components: {caps.data?.planned_components.join(", ")}.</p>
      </Card>}
      <Card title="Registered ROVs" pad={false}>
        {!devs.data ? <Spinner /> : <Table rows={devs.data} rowKey={(r) => r.id} empty="No ROVs registered" cols={[
          { h: "Code", c: (r) => <b>{r.code}</b> }, { h: "Name", c: (r) => r.name }, { h: "Max depth", c: (r) => (r.max_depth_m ? `${r.max_depth_m} m` : "—") },
          { h: "Tether", c: (r) => (r.tether_length_m ? `${r.tether_length_m} m` : "—") }, { h: "Connection", c: (r) => <Badge className="bg-slate-200">{r.connection}</Badge> },
          { h: "", c: (r) => canWrite && <button className="btn-ghost text-xs text-red-600" onClick={() => { if (confirm(`Remove ${r.code}?`)) void run(() => del(`/api/rov/devices/${r.id}`)); }}>Remove</button> }]} />}
      </Card>
      {canWrite && !!devs.data?.length && <Card title="Log a manual inspection session">
        <form className="grid gap-3 md:grid-cols-4" onSubmit={(e) => { e.preventDefault(); void run(async () => { await post("/api/rov/sessions", { rov_id: rovId, tank_id: s.tank_id || null, notes: s.notes }); setS({ ...s, notes: "" }); }); }}>
          <Select value={rovId} onChange={(v) => setS({ ...s, rov_id: v })} options={(devs.data ?? []).map((x) => ({ value: x.id, label: x.code }))} />
          <Select value={s.tank_id} onChange={(v) => setS({ ...s, tank_id: v })} placeholder="Tank (optional)" options={(tanks.data ?? []).map((x) => ({ value: x.id, label: x.code }))} />
          <input className="input" placeholder="Notes (operator, conditions)" value={s.notes} onChange={(e) => setS({ ...s, notes: e.target.value })} />
          <button className="btn-primary">Start session</button>
        </form>
        <p className="mt-2 text-xs text-slate-500">Import the recorded footage on the Video Inspections page; it is analysed like any other underwater video.</p>
      </Card>}
      <Card title="Session history" pad={false}>
        <Table rows={sess.data ?? []} rowKey={(r) => r.id} empty="No sessions logged" cols={[
          { h: "ROV", c: (r) => devs.data?.find((d) => d.id === r.rov_id)?.code ?? "—" }, { h: "Started", c: (r) => fmtDateTime(r.started_at) },
          { h: "Ended", c: (r) => (r.ended_at ? fmtDateTime(r.ended_at) : <Badge className="bg-sky-100 text-sky-800">open</Badge>) }, { h: "Notes", c: (r) => r.notes || "—" },
          { h: "", c: (r) => canWrite && !r.ended_at && <button className="btn-ghost text-xs" onClick={() => void run(() => post(`/api/rov/sessions/${r.id}/end`, {}))}>End session</button> }]} />
      </Card>
    </div>
  );
}
