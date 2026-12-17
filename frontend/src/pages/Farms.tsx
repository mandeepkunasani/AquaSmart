import { useState } from "react";
import { Link } from "react-router-dom";
import MapView from "../components/MapView";
import { AuthImage, Badge, Card, Empty, ErrorBox, FormModal, Modal, Notice, PageHeader, Spinner, type Field } from "../components/ui";
import { del, patch, post, put, upload } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Farm } from "../lib/types";

const FIELDS: Field[] = [
  { name: "name", label: "Farm name", required: true, full: true }, { name: "address", label: "Address", full: true },
  { name: "state", label: "State" }, { name: "district", label: "District" }, { name: "village", label: "Village" },
  { name: "acreage", label: "Acreage (acres)", type: "number", step: "0.01" }, { name: "num_ponds", label: "Number of ponds", type: "number" },
  { name: "species_cultivated", label: "Species cultivated", placeholder: "e.g. Rohu, L. vannamei" },
];

function LocationEditor({ farm, onDone }: { farm: Farm; onDone: () => void }) {
  const [pt, setPt] = useState<{ lat: number; lon: number; acc?: number; method: string } | null>(
    farm.latitude != null ? { lat: farm.latitude, lon: farm.longitude!, acc: farm.gps_accuracy_m ?? undefined, method: farm.location_method ?? "map" } : null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const detect = () => {
    setErr(null);
    if (!("geolocation" in navigator)) { setErr("This browser does not support location."); return; }
    setMsg("Requesting location permission…");
    navigator.geolocation.getCurrentPosition(
      (p) => { setPt({ lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy, method: "gps" }); setMsg(`Location detected (±${Math.round(p.coords.accuracy)} m). Drag the map / click to correct, then save.`); },
      (e) => { setMsg(null); setErr(e.code === 1 ? "Location permission was denied. You can click on the map to set the farm location instead." : `Could not get location: ${e.message}`); },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <button className="btn-teal" onClick={detect}>Use my current location (GPS)</button>
        {farm.latitude != null && <button className="btn-ghost" onClick={async () => { await del(`/api/farms/${farm.id}/location`); onDone(); }}>Remove saved location</button>}
      </div>
      {msg && <Notice>{msg}</Notice>}
      <ErrorBox error={err} />
      <p className="text-xs text-slate-500">Or click on the map to place / correct the farm location. Precise coordinates are private — visible only to you, administrators, and a technician only if you choose to share them on a service request.</p>
      <MapView height={340} points={pt ? [{ id: "f", lat: pt.lat, lon: pt.lon, label: farm.name, color: "#0b4f6c", radius: 10 }] : []}
        onClick={(lat, lon) => setPt({ lat, lon, method: pt?.method === "gps" ? "gps" : "map" })} />
      {pt && <div className="text-xs text-slate-600">Lat {pt.lat.toFixed(6)}, Lon {pt.lon.toFixed(6)} {pt.acc ? `· accuracy ±${Math.round(pt.acc)} m` : ""} · method: {pt.method}</div>}
      <div className="flex justify-end">
        <button className="btn-primary" disabled={!pt} onClick={async () => {
          await put(`/api/farms/${farm.id}/location`, { latitude: pt!.lat, longitude: pt!.lon, accuracy_m: pt!.acc ?? null, method: pt!.method, captured_at: new Date().toISOString() });
          onDone();
        }}>Save location</button>
      </div>
    </div>
  );
}

export default function Farms({ readOnly = false, admin = false }: { readOnly?: boolean; admin?: boolean }) {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Farm[]>("/api/farms");
  const farmers = useApi<{ id: string; full_name: string; email: string }[]>(admin ? "/api/admin/users?role=farmer" : null);
  const [edit, setEdit] = useState<Farm | null>(null);
  const [create, setCreate] = useState(false);
  const [loc, setLoc] = useState<Farm | null>(null);
  if (loading && !data) return <Spinner />;
  const canEdit = !readOnly && (user?.role === "farmer" || user?.role === "super_admin");
  const fields = admin ? [{ name: "owner_id", label: "Owner (farmer)", type: "select" as const, required: true, full: true,
    options: (farmers.data ?? []).map((f) => ({ value: f.id, label: `${f.full_name} (${f.email})` })) }, ...FIELDS] : FIELDS;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Farm"} title={admin ? "Farm Management" : readOnly ? "Assigned Farms" : "My Farms"}
        subtitle={readOnly ? "Farms with a service request assigned to you (read-only)." : "Register farms, capture their exact GPS location and track acreage."}
        actions={canEdit && <button className="btn-primary" onClick={() => setCreate(true)}>+ Add farm</button>} />
      <ErrorBox error={error} />
      {data && data.length === 0 && <Empty title="No farms">{canEdit ? "Add your first farm to get started." : "Nothing assigned yet."}</Empty>}
      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map((f) => (
          <Card key={f.id} title={<span>{f.name} <span className="ml-1 font-normal text-slate-400">{f.code}</span></span>}
            actions={<>{f.is_demo && <Badge className="bg-violet-100 text-violet-800">DEMO</Badge>}{canEdit && <button className="btn-ghost py-1 text-xs" onClick={() => setEdit(f)}>Edit</button>}</>}>
            <div className="grid gap-4 sm:grid-cols-[1fr_200px]">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                {[["Owner", f.owner_name], ["Acreage", `${f.acreage} acres`], ["Ponds", f.num_ponds], ["Tanks registered", f.tank_count],
                  ["Species", f.species_cultivated || "—"], ["Village", [f.village, f.district, f.state].filter(Boolean).join(", ") || "—"],
                  ["Registered", fmtDateTime(f.created_at)], ["GPS", f.latitude != null ? `${f.latitude.toFixed(5)}, ${f.longitude!.toFixed(5)}` : readOnly ? "Shared only via request" : "Not set"]]
                  .map(([k, v]) => <div key={String(k)}><dt className="text-[11px] text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>)}
              </dl>
              <div>
                {f.latitude != null ? <MapView height={150} points={[{ id: f.id, lat: f.latitude, lon: f.longitude!, label: f.name, color: "#0b4f6c" }]} /> :
                  <div className="flex h-[150px] items-center justify-center rounded-2xl border border-dashed border-slate-300 text-xs text-slate-400">No location saved</div>}
              </div>
            </div>
            {f.photos.length > 0 && <div className="mt-3 flex gap-2 overflow-x-auto">{f.photos.map((p) => <AuthImage key={p} path={p} alt="Farm" className="h-20 w-28 shrink-0 rounded-lg object-cover" />)}</div>}
            <div className="mt-4 flex flex-wrap gap-2">
              <Link to={`/tanks?farm=${f.id}`} className="btn-ghost text-xs">Tanks</Link>
              {canEdit && <button className="btn-ghost text-xs" onClick={() => setLoc(f)}>{f.latitude != null ? "Correct location" : "Set GPS location"}</button>}
              {canEdit && <label className="btn-ghost cursor-pointer text-xs">Add photo<input type="file" accept="image/*" className="hidden" onChange={async (e) => {
                const file = e.target.files?.[0]; if (!file) return; const fd = new FormData(); fd.append("file", file); await upload(`/api/farms/${f.id}/photos`, fd); void reload();
              }} /></label>}
              {f.latitude != null && !readOnly && <a className="btn-ghost text-xs" target="_blank" rel="noreferrer" href={`https://www.openstreetmap.org/directions?route=%3B${f.latitude}%2C${f.longitude}`}>Navigate</a>}
              {canEdit && <button className="btn-ghost text-xs text-red-600" onClick={async () => { if (confirm(`Delete ${f.name} and all its tanks and data?`)) { await del(`/api/farms/${f.id}`); void reload(); } }}>Delete</button>}
            </div>
          </Card>
        ))}
      </div>
      <FormModal open={create} onClose={() => setCreate(false)} title="Add farm" fields={fields} initial={{ acreage: 0, num_ponds: 0 }}
        onSubmit={async (v) => { await post("/api/farms", v); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title="Edit farm" fields={FIELDS} initial={edit ?? {}}
        onSubmit={async (v) => { await patch(`/api/farms/${edit!.id}`, v); void reload(); }} />
      <Modal open={!!loc} onClose={() => setLoc(null)} title={`Farm location — ${loc?.name}`} wide>
        {loc && <LocationEditor farm={loc} onDone={() => { setLoc(null); void reload(); }} />}
      </Modal>
    </div>
  );
}
