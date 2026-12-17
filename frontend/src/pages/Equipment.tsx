import { useState } from "react";
import { Bars } from "../components/charts";
import { AuthImage, Badge, Card, Empty, ErrorBox, FormModal, Modal, Notice, PageHeader, Select, SourceBadge, Spinner, StatusDot, Table, Tabs, type Field } from "../components/ui";
import { del, patch, post, upload } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ago, fmtDate, fmtDateTime, num, pretty } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Aerator, Camera, Device, Farm, Tank } from "../lib/types";

const TRIGGER: Record<string, string> = {
  auto_do: "DO below ON threshold", emergency: "Critical DO — emergency", predictive_trend: "Predictive (DO falling)", predictive_ml: "Predictive (ML forecast)",
  sensor_fallback: "Sensor fail-safe", scheduled: "Schedule", manual: "Manual", manual_emergency: "Manual emergency", local_controller: "Local controller",
  do_recovered: "DO recovered", max_runtime_protection: "Max-runtime protection",
};

function useFarmTank() {
  const farms = useApi<Farm[]>("/api/farms");
  const tanks = useApi<Tank[]>("/api/tanks");
  return {
    farms: (farms.data ?? []).map((f) => ({ value: f.id, label: `${f.name} (${f.code})` })),
    tanks: (tanks.data ?? []).map((t) => ({ value: t.id, label: `${t.code} — ${t.farm_code}` })),
    tankList: tanks.data ?? [], firstFarm: farms.data?.[0]?.id,
  };
}

/* ================================ AERATORS ================================ */
function AeratorLogs({ a }: { a: Aerator }) {
  const logs = useApi<{ id: number; ts: string; event: string; trigger: string | null; do_value: number | null; runtime_min: number | null; energy_wh: number | null; detail: string }[]>(`/api/aerators/${a.id}/logs?days=7`, 20000);
  const energy = useApi<{ date: string; runtime_min: number; energy_wh: number; sessions: number }[]>(`/api/aerators/${a.id}/energy?days=7`);
  return (
    <div className="space-y-4">
      <Bars data={(energy.data ?? []).map((e) => ({ ...e, energy_kwh: +(e.energy_wh / 1000).toFixed(2), runtime_h: +(e.runtime_min / 60).toFixed(1) }))} x="date"
        bars={[{ key: "runtime_h", label: "Runtime (h)" }, { key: "energy_kwh", label: "Energy (kWh)", color: "#20a39e" }]} height={200} xFormat={(v) => v.slice(5)} />
      <div className="max-h-80 overflow-y-auto rounded-xl border border-slate-100">
        <Table rows={logs.data ?? []} rowKey={(l) => String(l.id)} empty="No events in the last 7 days"
          cols={[{ h: "Time", c: (l) => fmtDateTime(l.ts) }, { h: "Event", c: (l) => <Badge className={l.event === "ON" ? "bg-teal-100 text-teal-800" : l.event === "FAULT" ? "bg-red-100 text-red-700" : ""}>{l.event}</Badge> },
            { h: "Reason", c: (l) => <span className="text-xs">{TRIGGER[l.trigger ?? ""] ?? pretty(l.trigger)}</span> }, { h: "DO", c: (l) => num(l.do_value) },
            { h: "Runtime", c: (l) => (l.runtime_min ? `${l.runtime_min} min` : "") }, { h: "Detail", c: (l) => <span className="text-xs text-slate-500">{l.detail}</span> }]} />
      </div>
    </div>
  );
}

function AeratorCard({ a, onChange, canControl, onEdit, onLogs }: { a: Aerator; onChange: () => void; canControl: boolean; onEdit: () => void; onLogs: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(null); try { await fn(); onChange(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const on = a.state === "on";
  return (
    <div className="card overflow-hidden">
      <div className={`flex items-center justify-between px-5 py-4 ${a.fault ? "bg-red-50" : on ? "bg-gradient-to-r from-teal-50 to-white" : "bg-slate-50"}`}>
        <div className="flex items-center gap-3">
          <div className={`flex h-12 w-12 items-center justify-center rounded-2xl ${on && !a.fault ? "bg-teal-500 text-white" : "bg-white text-slate-400 ring-1 ring-slate-200"}`}>
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" className={on && !a.fault ? "animate-spin [animation-duration:2.5s]" : ""}><path d="M12 12m-2 0a2 2 0 104 0 2 2 0 10-4 0M12 10c0-5 6-6 6-2s-4 4-6 4M14 12c5 0 6 6 2 6s-4-4-4-6M10 12c-5 0-6-6-2-6s4 4 4 6" /></svg>
          </div>
          <div><div className="font-semibold text-ocean-900">{a.name}</div><div className="text-xs text-slate-500">{a.code} · {a.tank_code} · {a.aerator_type}</div></div>
        </div>
        <div className="text-right">
          <div className={`text-lg font-bold ${a.fault ? "text-red-600" : on ? "text-teal-500" : "text-slate-400"}`}>{a.fault ? "FAULT" : on ? "ON" : "OFF"}</div>
          <Badge className={a.mode === "auto" ? "bg-sky-100 text-sky-800" : a.mode === "manual" ? "bg-amber-100 text-amber-800" : "bg-violet-100 text-violet-800"}>{a.mode.toUpperCase()}</Badge>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-2 px-5 py-4 text-sm sm:grid-cols-3">
        {[["Tank DO", <span key="d">{num(a.tank_do)} mg/L <SourceBadge source={a.tank_do_source} /></span>], ["Reason", on ? (TRIGGER[a.trigger ?? ""] ?? pretty(a.trigger)) : "—"],
          ["Current run", on ? `${a.current_session_min} min` : "—"], ["Total runtime", `${(a.total_runtime_min_live / 60).toFixed(1)} h`],
          ["Energy", `${(a.energy_wh_live / 1000).toFixed(2)} kWh`], ["Power", `${a.power_w} W · ${a.voltage} V`],
          ["Last command", a.last_command ? `${a.last_command.toUpperCase()} · ${ago(a.last_command_at)}` : "—"], ["Acknowledged", ago(a.last_ack_at)],
          ["Connection", <span key="c" className="flex items-center gap-1.5"><StatusDot status={a.connection_status} />{a.connection_status}</span>]]
          .map(([k, v]) => <div key={String(k)}><div className="text-[11px] text-slate-500">{k}</div><div className="font-medium">{v}</div></div>)}
      </div>
      {a.fault && <div className="mx-5 mb-3"><Notice tone="error">Fault: {a.fault}</Notice></div>}
      {a.is_simulated && <div className="mx-5 mb-3 text-[11px] text-violet-700">Simulated aerator (demo) — commands are acknowledged by the simulator.</div>}
      <div className="px-5"><ErrorBox error={err} /></div>
      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-5 py-3">
        {canControl && <>
          <Tabs value={a.mode as "auto" | "manual" | "scheduled"} onChange={(m) => act(() => post(`/api/aerators/${a.id}/mode`, { mode: m }))}
            tabs={[{ id: "auto", label: "Auto" }, { id: "manual", label: "Manual" }, { id: "scheduled", label: "Scheduled" }]} />
          <button className="btn-teal py-1.5 text-xs" disabled={busy} onClick={() => act(() => post(`/api/aerators/${a.id}/command`, { action: "on" }))}>Turn ON</button>
          <button className="btn-ghost py-1.5 text-xs" disabled={busy} onClick={() => act(() => post(`/api/aerators/${a.id}/command`, { action: "off" }))}>Turn OFF</button>
          <button className="btn-danger py-1.5 text-xs" disabled={busy} onClick={() => { if (confirm("Emergency activation: switch ON now and hold until you set the mode back to Auto?")) void act(() => post(`/api/aerators/${a.id}/emergency`)); }}>Emergency ON</button>
        </>}
        <div className="ml-auto flex gap-2">
          <button className="btn-ghost py-1.5 text-xs" onClick={onLogs}>History & energy</button>
          {canControl && <button className="btn-ghost py-1.5 text-xs" onClick={onEdit}>Settings</button>}
        </div>
      </div>
    </div>
  );
}

export function Aerators({ admin = false }: { admin?: boolean }) {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Aerator[]>("/api/aerators", 8000);
  const ft = useFarmTank();
  const devices = useApi<Device[]>("/api/devices");
  const [edit, setEdit] = useState<Aerator | null>(null);
  const [create, setCreate] = useState(false);
  const [logs, setLogs] = useState<Aerator | null>(null);
  const canControl = user?.role !== "technician";
  const fields: Field[] = [
    { name: "code", label: "Aerator ID", required: true }, { name: "name", label: "Aerator name", required: true },
    { name: "farm_id", label: "Farm", type: "select", required: true, options: ft.farms }, { name: "tank_id", label: "Tank", type: "select", required: true, options: ft.tanks },
    { name: "aerator_type", label: "Aerator type", placeholder: "Paddlewheel / Aspirator / Diffuser" }, { name: "manufacturer", label: "Manufacturer" },
    { name: "power_w", label: "Power rating (W)", type: "number" }, { name: "voltage", label: "Voltage (V)", type: "number" },
    { name: "installed_on", label: "Installation date", type: "date" },
    { name: "mounting_depth_m", label: "Mounting depth (m)", type: "number" }, { name: "resolution", label: "Resolution", placeholder: "1920x1080" },
    { name: "frame_rate", label: "Frame rate (fps)", type: "number" }, { name: "storage_info", label: "Storage", placeholder: "128 GB microSD" },
    { name: "controller_device_id", label: "Controller device", type: "select", options: (devices.data ?? []).filter((d) => ["esp32_controller", "aerator_controller"].includes(d.device_type)).map((d) => ({ value: d.id, label: d.device_uid })) },
    { name: "min_runtime_min", label: "Minimum runtime (min)", type: "number" }, { name: "max_runtime_min", label: "Maximum runtime (min)", type: "number" },
    { name: "min_off_min", label: "Minimum off-time (min)", type: "number" }, { name: "schedule_text", label: "Schedule windows", placeholder: "01:00-05:00, 21:00-22:30", help: "Used in Scheduled mode and as extra windows in Auto" },
    { name: "predictive_enabled", label: "Allow predictive aeration (trend + ML forecast)", type: "checkbox", full: true },
  ];
  const toBody = (v: Record<string, unknown>) => {
    const sched = String(v.schedule_text ?? "").split(",").map((s) => s.trim()).filter(Boolean).map((w) => { const [start, end] = w.split("-").map((x) => x.trim()); return { start, end }; });
    const { schedule_text: _s, ...rest } = v; void _s;
    return { ...rest, schedule: sched, controller_device_id: v.controller_device_id || null };
  };
  if (loading && !data) return <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Equipment"} title="Aerator Management"
        subtitle="Independent automatic, manual, scheduled, predictive and emergency control for every aerator."
        actions={canControl && <button className="btn-primary" onClick={() => setCreate(true)}>+ Register aerator</button>} />
      <Notice tone="info"><b>Safety design:</b> the ESP32 controller enforces DO thresholds, minimum/maximum runtime and a sensor-failure fail-safe <i>locally</i>, so aeration continues if the internet or AI server is unavailable. The ML forecast can only add an earlier start — it never switches an aerator off.</Notice>
      <ErrorBox error={error} />
      {data?.length === 0 && <Empty title="No aerators registered" />}
      <div className="grid gap-4 xl:grid-cols-2">{data?.map((a) => (
        <AeratorCard key={a.id} a={a} canControl={canControl} onChange={reload} onLogs={() => setLogs(a)}
          onEdit={() => setEdit({ ...a, schedule_text: a.schedule.map((s) => `${s.start}-${s.end}`).join(", ") } as Aerator)} />
      ))}</div>
      <FormModal open={create} onClose={() => setCreate(false)} title="Register aerator" fields={fields}
        initial={{ farm_id: ft.firstFarm, power_w: 746, voltage: 230, min_runtime_min: 60, max_runtime_min: 480, min_off_min: 30, predictive_enabled: true, aerator_type: "Paddlewheel" }}
        onSubmit={async (v) => { await post("/api/aerators", toBody(v)); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Settings — ${edit?.code}`} fields={fields} initial={(edit ?? {}) as unknown as Record<string, unknown>}
        onSubmit={async (v) => { await patch(`/api/aerators/${edit!.id}`, toBody(v)); void reload(); }} />
      <Modal open={!!logs} onClose={() => setLogs(null)} title={`Operating history — ${logs?.code}`} wide>{logs && <AeratorLogs a={logs} />}</Modal>
    </div>
  );
}

/* ================================ DEVICES ================================ */
const DEVICE_TYPES = ["esp32_controller", "esp32_cam", "water_quality_sensor", "do_sensor", "ph_sensor", "temperature_sensor", "turbidity_sensor", "salinity_sensor", "aerator_controller", "other"];
const SENSOR_TYPES = DEVICE_TYPES.filter((t) => t.endsWith("_sensor"));

export function Devices({ sensorsOnly = false, admin = false }: { sensorsOnly?: boolean; admin?: boolean }) {
  const { user } = useAuth();
  const { data, error, reload } = useApi<Device[]>("/api/devices", 15000);
  const ft = useFarmTank();
  const [create, setCreate] = useState(false);
  const [edit, setEdit] = useState<Device | null>(null);
  const [key, setKey] = useState<{ uid: string; key: string } | null>(null);
  const [logs, setLogs] = useState<Device | null>(null);
  const [filter, setFilter] = useState("");
  const devLogs = useApi<{ id: number; ts: string; level: string; message: string }[]>(logs ? `/api/devices/${logs.id}/logs` : null);
  const canEdit = user?.role !== "technician";
  const rows = (data ?? []).filter((d) => (!sensorsOnly || SENSOR_TYPES.includes(d.device_type)) && (!filter || d.status === filter));
  const types = sensorsOnly ? SENSOR_TYPES : DEVICE_TYPES;
  const fields: Field[] = [
    { name: "device_uid", label: "Device ID", required: true, placeholder: "ESP32-FISH-02" }, { name: "name", label: "Device name", required: true },
    { name: "device_type", label: "Device type", type: "select", required: true, options: types.map((t) => ({ value: t, label: pretty(t) })) },
    { name: "manufacturer", label: "Manufacturer" }, { name: "farm_id", label: "Farm", type: "select", required: true, options: ft.farms },
    { name: "tank_id", label: "Tank", type: "select", options: ft.tanks }, { name: "installed_on", label: "Installation date", type: "date" },
    { name: "firmware_version", label: "Firmware version" },
    { name: "comm_method", label: "Communication method", type: "select", options: [{ value: "mqtt", label: "MQTT" }, { value: "rest", label: "REST (HTTPS)" }] },
  ];
  const count = (s: string) => rows.filter((d) => d.status === s).length;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Equipment"} title={sensorsOnly ? "Sensor Management" : "IoT Device Management"}
        subtitle="ESP32 controllers, ESP32-CAM boards, water-quality probes and aerator controllers. Devices authenticate with their own API key over MQTT or REST."
        actions={canEdit && <button className="btn-primary" onClick={() => setCreate(true)}>+ Register device</button>} />
      <div className="flex flex-wrap items-center gap-2">
        <Tabs value={filter || "all"} onChange={(v) => setFilter(v === "all" ? "" : v)} tabs={[{ id: "all", label: `All (${rows.length})` }, { id: "online", label: `Online (${count("online")})` },
          { id: "offline", label: `Offline (${count("offline")})` }, { id: "never_seen", label: `Never seen (${count("never_seen")})` }, { id: "deactivated", label: "Deactivated" }]} />
      </div>
      <ErrorBox error={error} />
      <Card pad={false}>
        <Table rows={rows} rowKey={(d) => d.id} empty="No devices"
          cols={[
            { h: "Device", c: (d) => <div><div className="font-semibold">{d.device_uid}</div><div className="text-xs text-slate-500">{d.name}</div></div> },
            { h: "Type", c: (d) => <span className="text-xs">{pretty(d.device_type)}</span> },
            { h: "Tank", c: (d) => <span className="text-xs">{ft.tankList.find((t) => t.id === d.tank_id)?.code ?? "—"}</span> },
            { h: "Status", c: (d) => <span className="flex items-center gap-1.5 text-xs"><StatusDot status={d.status} />{pretty(d.status)}{d.is_simulated && <Badge className="bg-violet-100 text-violet-800">SIM</Badge>}</span> },
            { h: "Last communication", c: (d) => <span className="text-xs">{ago(d.last_seen_at)}</span> },
            { h: "Power / signal", c: (d) => <span className="text-xs">{d.battery_pct != null ? `${d.battery_pct}%` : "mains/—"} · {d.rssi_dbm != null ? `${d.rssi_dbm} dBm` : "—"}</span> },
            { h: "Firmware", c: (d) => <span className="text-xs">{d.firmware_version || "—"} · {d.comm_method.toUpperCase()}</span> },
            { h: "Fault", c: (d) => (d.fault ? <span className="text-xs text-red-600">{d.fault}</span> : <span className="text-xs text-slate-400">—</span>) },
            { h: "", c: (d) => <div className="flex flex-wrap gap-1">
              <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setLogs(d)}>Logs</button>
              {canEdit && <>
                <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEdit(d)}>Edit</button>
                <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { if (confirm("Rotate API key? The old key stops working immediately.")) { const r = await post<{ api_key: string }>(`/api/devices/${d.id}/rotate-key`); setKey({ uid: d.device_uid, key: r.api_key }); } }}>New key</button>
                <button className="btn-ghost px-2 py-1 text-xs" onClick={async () => { await post(`/api/devices/${d.id}/${d.is_active ? "deactivate" : "activate"}`); void reload(); }}>{d.is_active ? "Deactivate" : "Activate"}</button>
              </>}
            </div> },
          ]} />
      </Card>
      <FormModal open={create} onClose={() => setCreate(false)} title="Register device" fields={fields} initial={{ farm_id: ft.firstFarm, comm_method: "mqtt", device_type: sensorsOnly ? "do_sensor" : "esp32_controller" }}
        onSubmit={async (v) => { const r = await post<{ device_uid: string; api_key: string }>("/api/devices", { ...v, tank_id: v.tank_id || null }); setKey({ uid: r.device_uid, key: r.api_key }); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.device_uid}`} fields={fields} initial={(edit ?? {}) as unknown as Record<string, unknown>}
        onSubmit={async (v) => { await patch(`/api/devices/${edit!.id}`, { ...v, tank_id: v.tank_id || null }); void reload(); }} />
      <Modal open={!!key} onClose={() => setKey(null)} title={`API key for ${key?.uid}`}>
        <Notice tone="warn">Copy this key into the device firmware now. It is shown <b>only once</b> and stored only as a hash.</Notice>
        <pre className="mt-3 overflow-x-auto rounded-xl bg-ocean-950 p-3 text-xs text-teal-100">{key?.key}</pre>
        <div className="mt-3 text-xs text-slate-500">MQTT topics: <code>aquasmart/{key?.uid}/telemetry</code>, <code>/heartbeat</code>, <code>/ack</code>, commands on <code>/cmd</code>. REST: <code>POST /api/device/{key?.uid}/telemetry</code> with header <code>X-Device-Key</code>.</div>
        <div className="mt-4 flex justify-end"><button className="btn-primary" onClick={() => navigator.clipboard?.writeText(key?.key ?? "")}>Copy</button></div>
      </Modal>
      <Modal open={!!logs} onClose={() => setLogs(null)} title={`Device log — ${logs?.device_uid}`} wide>
        <Table rows={devLogs.data ?? []} rowKey={(l) => String(l.id)} empty="No log entries"
          cols={[{ h: "Time", c: (l) => fmtDateTime(l.ts) }, { h: "Level", c: (l) => <Badge>{l.level}</Badge> }, { h: "Message", c: (l) => l.message }]} />
      </Modal>
    </div>
  );
}

/* ================================ CAMERAS ================================ */
const CAM_TYPES = [{ value: "esp32_cam", label: "ESP32-CAM" }, { value: "ip_camera", label: "IP camera" }, { value: "network_camera", label: "Network camera" }, { value: "usb_camera", label: "USB camera" },
  { value: "action_camera", label: "Underwater action camera (microSD import)" }, { value: "underwater_camera", label: "Underwater camera" }, { value: "rtsp_camera", label: "RTSP camera" }];

export function CameraManagement({ admin = false }: { admin?: boolean }) {
  const { user } = useAuth();
  const { data, reload } = useApi<Camera[]>("/api/cameras", 20000);
  const ft = useFarmTank();
  const devices = useApi<Device[]>("/api/devices?device_type=esp32_cam");
  const [create, setCreate] = useState(false);
  const [edit, setEdit] = useState<Camera | null>(null);
  const canEdit = user?.role !== "technician";
  const fields: Field[] = [
    { name: "code", label: "Camera ID", required: true }, { name: "name", label: "Camera name", required: true },
    { name: "camera_type", label: "Camera type", type: "select", required: true, options: CAM_TYPES },
    { name: "farm_id", label: "Farm", type: "select", required: true, options: ft.farms }, { name: "tank_id", label: "Tank", type: "select", options: ft.tanks },
    { name: "location_desc", label: "Camera location" }, { name: "address", label: "IP address / device identifier" },
    { name: "stream_url", label: "Live stream URL (optional)", placeholder: "http://192.168.1.50:81/stream", help: "MJPEG over HTTP(S) shows inline when your browser can reach it" },
    { name: "connection_method", label: "Connection method", type: "select", options: ["wifi", "ethernet", "4g", "usb"].map((x) => ({ value: x, label: x })) },
    { name: "installed_on", label: "Installation date", type: "date" },
    { name: "device_id", label: "Linked ESP32-CAM device (for snapshot upload)", type: "select", options: (devices.data ?? []).map((d) => ({ value: d.id, label: d.device_uid })) },
  ];
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Equipment"} title={admin ? "CCTV and Camera Management" : "Camera Management"}
        subtitle="Register ESP32-CAM, IP and network cameras and associate them with farms and tanks."
        actions={canEdit && <button className="btn-primary" onClick={() => setCreate(true)}>+ Add camera</button>} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(c) => c.id} empty="No cameras"
          cols={[{ h: "Camera", c: (c) => <div><div className="font-semibold">{c.code}</div><div className="text-xs text-slate-500">{c.name}</div></div> },
            { h: "Type", c: (c) => CAM_TYPES.find((t) => t.value === c.camera_type)?.label }, { h: "Tank", c: (c) => ft.tankList.find((t) => t.id === c.tank_id)?.code ?? "—" },
            { h: "Location", c: (c) => <span className="text-xs">{c.location_desc || "—"}</span> },
            { h: "Address", c: (c) => <span className="font-mono text-xs">{c.address || "—"}</span> },
            { h: "Status", c: (c) => <span className="flex items-center gap-1.5 text-xs"><StatusDot status={c.status} />{pretty(c.status)}{c.is_simulated && <Badge className="bg-violet-100 text-violet-800">SIM</Badge>}</span> },
            { h: "Installed", c: (c) => fmtDate(c.installed_on) },
            { h: "", c: (c) => canEdit && <div className="flex gap-1"><button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEdit(c)}>Edit</button>
              <button className="btn-ghost px-2 py-1 text-xs text-red-600" onClick={async () => { if (confirm("Delete camera?")) { await del(`/api/cameras/${c.id}`); void reload(); } }}>Delete</button></div> }]} />
      </Card>
      <FormModal open={create} onClose={() => setCreate(false)} title="Add camera" fields={fields} initial={{ farm_id: ft.firstFarm, camera_type: "esp32_cam", connection_method: "wifi" }}
        onSubmit={async (v) => { await post("/api/cameras", { ...v, tank_id: v.tank_id || null, device_id: v.device_id || null }); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.code}`} fields={fields} initial={(edit ?? {}) as unknown as Record<string, unknown>}
        onSubmit={async (v) => { await patch(`/api/cameras/${edit!.id}`, { ...v, tank_id: v.tank_id || null, device_id: v.device_id || null }); void reload(); }} />
    </div>
  );
}

function SnapshotHistory({ cam }: { cam: Camera }) {
  const snaps = useApi<{ id: string; path: string; captured_at: string; source: string }[]>(`/api/cameras/${cam.id}/snapshots`);
  if (!snaps.data) return <Spinner />;
  if (!snaps.data.length) return <Empty title="No snapshots yet">Upload or capture an image, or let the ESP32-CAM post snapshots.</Empty>;
  return <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{snaps.data.map((s) => (
    <figure key={s.id}><AuthImage path={s.path} alt="snapshot" className="aspect-video w-full rounded-xl object-cover" /><figcaption className="mt-1 text-[11px] text-slate-500">{fmtDateTime(s.captured_at)} · {s.source}</figcaption></figure>
  ))}</div>;
}

export function CCTV() {
  const { user } = useAuth();
  const { data, reload } = useApi<Camera[]>("/api/cameras", 20000);
  const ft = useFarmTank();
  const [tank, setTank] = useState("");
  const [hist, setHist] = useState<Camera | null>(null);
  const [focus, setFocus] = useState<Camera | null>(null);
  const rows = (data ?? []).filter((c) => !tank || c.tank_id === tank);
  const uploadSnap = async (c: Camera, f?: File) => { if (!f) return; const fd = new FormData(); fd.append("file", f); await upload(`/api/cameras/${c.id}/snapshots`, fd); void reload(); };
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Equipment" title="CCTV Monitoring" subtitle="Live feeds where the camera stream is reachable, latest snapshots otherwise. All media requires an authenticated session."
        actions={<Select value={tank} onChange={setTank} placeholder="All tanks" options={ft.tanks} />} />
      <Notice tone="info">AI camera analysis (activity, feeding behaviour, surface anomalies) is <b>integration-pending</b>: no validated vision model is deployed, so no automatic observations are shown.</Notice>
      {rows.length === 0 && <Empty title="No cameras" />}
      <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">{rows.map((c) => (
        <div key={c.id} className="card overflow-hidden">
          <div className="relative aspect-video bg-ocean-950">
            {c.stream_url && c.stream_url.startsWith("http") ? <img src={c.stream_url} alt={c.name} className="h-full w-full object-cover" onError={(e) => ((e.target as HTMLImageElement).style.display = "none")} />
              : c.last_snapshot ? <AuthImage path={c.last_snapshot} alt={c.name} className="h-full w-full object-cover" />
              : <div className="flex h-full flex-col items-center justify-center gap-1 text-center text-xs text-slate-400"><span className="text-sm text-slate-300">No feed available</span>{c.is_simulated ? "Demo camera — no real images are generated." : "No stream URL and no snapshot received yet."}</div>}
            <div className="absolute left-2 top-2 flex gap-1">
              <Badge className={c.status === "online" ? "bg-emerald-500 text-white" : "bg-slate-700 text-slate-200"}>{c.status === "online" ? "● ONLINE" : pretty(c.status).toUpperCase()}</Badge>
              {c.stream_url ? <Badge className="bg-red-600 text-white">LIVE</Badge> : c.last_snapshot && <Badge className="bg-slate-800 text-white">SNAPSHOT · {ago(c.last_snapshot_at)}</Badge>}
            </div>
          </div>
          <div className="flex items-center justify-between px-4 py-3">
            <div><div className="font-semibold">{c.name}</div><div className="text-xs text-slate-500">{c.code} · {ft.tankList.find((t) => t.id === c.tank_id)?.code ?? "no tank"} · {c.location_desc}</div></div>
          </div>
          <div className="flex flex-wrap gap-2 border-t border-slate-100 px-4 py-3">
            <button className="btn-ghost py-1 text-xs" onClick={() => setFocus(c)}>Open view</button>
            <button className="btn-ghost py-1 text-xs" onClick={() => setHist(c)}>Snapshot history</button>
            {user?.role !== "technician" && <>
              <label className="btn-ghost cursor-pointer py-1 text-xs">Capture (camera)<input type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => uploadSnap(c, e.target.files?.[0])} /></label>
              <label className="btn-ghost cursor-pointer py-1 text-xs">Upload image<input type="file" accept="image/*" className="hidden" onChange={(e) => uploadSnap(c, e.target.files?.[0])} /></label>
            </>}
          </div>
        </div>
      ))}</div>
      <Modal open={!!hist} onClose={() => setHist(null)} title={`Snapshots — ${hist?.code}`} wide>{hist && <SnapshotHistory cam={hist} />}</Modal>
      <Modal open={!!focus} onClose={() => setFocus(null)} title={focus?.name ?? ""} wide>
        {focus && (focus.stream_url ? <img src={focus.stream_url} alt="" className="w-full rounded-xl" /> : focus.last_snapshot ? <AuthImage path={focus.last_snapshot} alt="" className="w-full rounded-xl" /> : <Empty title="No feed available" />)}
      </Modal>
    </div>
  );
}

/* ================================ SCREENING ================================ */
type Screen = { id: string; group: string; tank_id: string; species: string; image_path: string; created_at: string; model_status: string; predicted_class: string | null; confidence: number | null; farmer_notes: string; expert_status: string; expert_notes: string; lab_status: string };

export function Screening({ group }: { group: "fish" | "shrimp" }) {
  const { user } = useAuth();
  const { data, reload } = useApi<Screen[]>(`/api/screening/${group}`);
  const ft = useFarmTank();
  const tanks = ft.tankList.filter((t) => t.species_group.toLowerCase() === group);
  const [tank, setTank] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [review, setReview] = useState<Screen | null>(null);
  const [cmp, setCmp] = useState<string[]>([]);
  const title = group === "fish" ? "Fish Health Screening" : "Shrimp Health Screening";
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Health" title={title} subtitle="Upload or capture images for screening and expert review. A visual result is never a confirmed diagnosis — confirmation needs an expert and, where relevant, a laboratory test." />
      <Notice tone="warn"><b>AI image classification: not available.</b> No validated {group} image model is deployed. Images are stored for expert verification; once a validated model is deployed, results will appear as <i>possible conditions with confidence</i>.</Notice>
      {user?.role !== "technician" && (
        <Card title="New screening">
          <form className="grid gap-3 md:grid-cols-[1fr_1fr_2fr_auto]" onSubmit={async (e) => {
            e.preventDefault(); setErr(null); setMsg(null);
            if (!file) { setErr("Choose an image"); return; }
            const fd = new FormData(); fd.append("tank_id", tank || tanks[0]?.id || ""); fd.append("notes", notes); fd.append("file", file);
            try { const r = await upload<{ message: string }>(`/api/screening/${group}`, fd); setMsg(r.message); setFile(null); setNotes(""); void reload(); } catch (x) { setErr((x as Error).message); }
          }}>
            <Select value={tank || tanks[0]?.id || ""} onChange={setTank} options={tanks.map((t) => ({ value: t.id, label: t.code }))} />
            <label className="btn-ghost cursor-pointer">{file ? file.name.slice(0, 22) : "Image / camera"}<input type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
            <input className="input" placeholder="Observations (e.g. white spots on carapace, lethargic)" value={notes} onChange={(e) => setNotes(e.target.value)} />
            <button className="btn-primary">Submit</button>
          </form>
          <div className="mt-3 space-y-2">{msg && <Notice tone="ok">{msg}</Notice>}<ErrorBox error={err} /></div>
          {!tanks.length && <p className="mt-2 text-xs text-slate-500">No {group} tanks registered.</p>}
        </Card>
      )}
      {cmp.length === 2 && <Card title="Image comparison" actions={<button className="btn-ghost text-xs" onClick={() => setCmp([])}>Clear</button>}>
        <div className="grid gap-3 md:grid-cols-2">{cmp.map((id) => { const s = data?.find((x) => x.id === id)!; return <figure key={id}><AuthImage path={s.image_path} alt="" className="aspect-video w-full rounded-xl object-cover" /><figcaption className="mt-1 text-xs">{fmtDateTime(s.created_at)}</figcaption></figure>; })}</div>
      </Card>}
      <Card title="Screening history" pad={false}>
        {!data?.length ? <div className="p-8 text-center text-sm text-slate-400">No screenings yet</div> : (
          <div className="grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-4">{data.map((s) => (
            <div key={s.id} className="overflow-hidden rounded-2xl border border-slate-200">
              <AuthImage path={s.image_path} alt="screening" className="aspect-video w-full object-cover" />
              <div className="space-y-1.5 p-3 text-xs">
                <div className="flex justify-between"><span className="font-semibold">{ft.tankList.find((t) => t.id === s.tank_id)?.code}</span><span className="text-slate-400">{fmtDateTime(s.created_at)}</span></div>
                <div>AI: {s.model_status === "screened" ? <b>{s.predicted_class} ({Math.round((s.confidence ?? 0) * 100)}%) — possible condition</b> : <span className="text-slate-500">no model deployed</span>}</div>
                <div className="flex flex-wrap gap-1"><Badge className={s.expert_status === "confirmed" ? "bg-emerald-100 text-emerald-800" : s.expert_status === "rejected" ? "bg-slate-200" : "bg-amber-100 text-amber-800"}>Expert: {s.expert_status}</Badge><Badge>Lab: {pretty(s.lab_status)}</Badge></div>
                {s.expert_status !== "pending" && s.predicted_class && <div>Expert assessment: <b>{s.predicted_class}</b> <span className="text-slate-400">(suspected unless lab-confirmed)</span></div>}
                {s.farmer_notes && <div className="text-slate-500">“{s.farmer_notes}”</div>}
                <div className="flex gap-1 pt-1">
                  <button className="btn-ghost px-2 py-1 text-[11px]" onClick={() => setCmp((p) => (p.includes(s.id) ? p.filter((x) => x !== s.id) : [...p, s.id].slice(-2)))}>{cmp.includes(s.id) ? "Selected" : "Compare"}</button>
                  {user?.role !== "farmer" && <button className="btn-ghost px-2 py-1 text-[11px]" onClick={() => setReview(s)}>Expert review</button>}
                </div>
              </div>
            </div>
          ))}</div>
        )}
      </Card>
      <FormModal open={!!review} onClose={() => setReview(null)} title="Expert review" initial={review ? { expert_status: review.expert_status, expert_notes: review.expert_notes, predicted_class: review.predicted_class ?? "", lab_status: review.lab_status } : {}}
        fields={[{ name: "expert_status", label: "Assessment", type: "select", options: ["pending", "confirmed", "rejected"].map((x) => ({ value: x, label: x })) },
          { name: "predicted_class", label: "Suspected condition (visual)" }, { name: "lab_status", label: "Laboratory status", type: "select", options: ["not_tested", "requested", "positive", "negative"].map((x) => ({ value: x, label: pretty(x) })) },
          { name: "expert_notes", label: "Notes", type: "textarea" }]}
        onSubmit={async (v) => { await post(`/api/screening/record/${review!.id}/review`, v); void reload(); }} />
    </div>
  );
}
