import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Card, ErrorBox, FormModal, PageHeader, RiskBadge, Select, Spinner, Table, type Field } from "../components/ui";
import { del, patch, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ago, fmtDate } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Farm, Profile, Tank } from "../lib/types";

export default function Tanks({ admin = false }: { admin?: boolean }) {
  const { user } = useAuth();
  const [sp, setSp] = useSearchParams();
  const farmFilter = sp.get("farm") ?? "";
  const { data, error, loading, reload } = useApi<Tank[]>(`/api/tanks${farmFilter ? `?farm_id=${farmFilter}` : ""}`, 30000);
  const farms = useApi<Farm[]>("/api/farms");
  const profiles = useApi<Profile[]>("/api/species-profiles");
  const [edit, setEdit] = useState<Tank | null>(null);
  const [create, setCreate] = useState(false);
  const canEdit = user?.role !== "technician";
  const fields: Field[] = [
    { name: "farm_id", label: "Farm", type: "select", required: true, options: (farms.data ?? []).map((f) => ({ value: f.id, label: `${f.name} (${f.code})` })) },
    { name: "code", label: "Tank ID", required: true, placeholder: "FISH_TANK_02", help: "Letters, numbers, _ or -" },
    { name: "name", label: "Tank name", required: true },
    { name: "species_profile_id", label: "Species / operating profile", type: "select", required: true,
      options: (profiles.data ?? []).map((p) => ({ value: p.id, label: `${p.group}: ${p.name}` })) },
    { name: "length_m", label: "Length (m)", type: "number", step: "0.01", required: true }, { name: "width_m", label: "Width (m)", type: "number", step: "0.01", required: true },
    { name: "depth_m", label: "Water depth (m)", type: "number", step: "0.01", required: true },
    { name: "stocking_date", label: "Stocking date", type: "date" }, { name: "stocking_quantity", label: "Stocking quantity", type: "number" },
    { name: "current_population", label: "Current population estimate", type: "number" }, { name: "avg_weight_g", label: "Avg. weight (g)", type: "number", step: "0.1" },
    { name: "status", label: "Status", type: "select", options: ["active", "fallow", "harvested"].map((s) => ({ value: s, label: s })) },
  ];
  if (loading && !data) return <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={admin ? "Administration" : "Farm"} title={admin ? "Tank Management" : "Pond and Tank Management"}
        subtitle="Unlimited ponds and tanks per farm. Each tank uses its own species-specific operating profile."
        actions={<>
          <Select value={farmFilter} onChange={(v) => setSp(v ? { farm: v } : {})} placeholder="All farms" options={(farms.data ?? []).map((f) => ({ value: f.id, label: f.name }))} />
          {canEdit && <button className="btn-primary" onClick={() => setCreate(true)}>+ Add tank</button>}
        </>} />
      <ErrorBox error={error} />
      <Card pad={false}>
        <Table rows={data ?? []} rowKey={(t) => t.id} empty="No tanks yet"
          cols={[
            { h: "Tank", c: (t) => <Link to={`/tanks/${t.id}`} className="font-semibold text-ocean-800 hover:text-teal-500">{t.code}<div className="text-xs font-normal text-slate-500">{t.name}</div></Link> },
            { h: "Farm", c: (t) => <span className="text-xs">{t.farm_name}<div className="text-slate-400">{t.farm_code}</div></span> },
            { h: "Species", c: (t) => <span className="text-xs"><Badge className={t.species_group === "Fish" ? "bg-sky-100 text-sky-800" : "bg-rose-100 text-rose-800"}>{t.species_group}</Badge><div className="mt-0.5 text-slate-500">{t.species_name}</div></span> },
            { h: "Size", c: (t) => <span className="text-xs tabular-nums">{t.length_m}×{t.width_m}×{t.depth_m} m<div className="text-slate-400">{t.area_m2} m² · {t.volume_m3} m³</div></span> },
            { h: "Stock", c: (t) => <span className="text-xs tabular-nums">{t.current_population.toLocaleString()} / {t.stocking_quantity.toLocaleString()}<div className="text-slate-400">stocked {fmtDate(t.stocking_date)}</div></span> },
            { h: "Age", c: (t) => (t.culture_age_days != null ? `${t.culture_age_days} d` : "—") },
            { h: "Equipment", c: (t) => <span className="text-xs text-slate-600">{t.sensor_count} devices · {t.aerator_count} aerators · {t.camera_count} cams</span> },
            { h: "Risk", c: (t) => <div><RiskBadge level={t.risk_level} /><div className="mt-0.5 text-[10px] text-slate-400">{ago(t.last_reading_at)}</div></div> },
            { h: "", c: (t) => canEdit && <div className="flex gap-1">
              <button className="btn-ghost px-2 py-1 text-xs" onClick={() => setEdit(t)}>Edit</button>
              <button className="btn-ghost px-2 py-1 text-xs text-red-600" onClick={async () => { if (confirm(`Delete ${t.code} and all its readings?`)) { await del(`/api/tanks/${t.id}`); void reload(); } }}>Delete</button>
            </div> },
          ]} />
      </Card>
      <FormModal open={create} onClose={() => setCreate(false)} title="Add pond / tank" fields={fields}
        initial={{ farm_id: farmFilter || farms.data?.[0]?.id, status: "active", stocking_quantity: 0 }}
        onSubmit={async (v) => { await post("/api/tanks", v); void reload(); }} />
      <FormModal open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.code}`} fields={fields} initial={edit ?? {}}
        onSubmit={async (v) => { await patch(`/api/tanks/${edit!.id}`, v); void reload(); }} />
    </div>
  );
}
