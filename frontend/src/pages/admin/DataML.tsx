import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Badge, Card, ErrorBox, FormModal, Modal, Notice, PageHeader, Select, Stat, Table, Tabs } from "../../components/ui";
import { download, get, post, upload } from "../../lib/api";
import { fmtDateTime, pretty } from "../../lib/format";
import { useApi } from "../../lib/hooks";

type DV = { id: string; version_number: number; original_filename: string; file_format: string; size_bytes: number; sha256: string; row_count: number | null; column_count: number | null;
  validation_status: string; quality_summary: { duplicate_rows?: number; missing_pct_overall?: number; missing_values?: Record<string, number>; warnings?: string[]; error?: string; out_of_range?: Record<string, number>; image_count?: number; time_range?: string[] };
  labels: Record<string, Record<string, number>>; notes: string; uploaded_at: string };
type DS = { id: string; name: string; description: string; category: string; source_type: string; source: string; license: string; species: string; status: string; created_at: string; updated_at: string; latest_version: DV | null; version_count: number };

const CATEGORIES = ["water_quality", "dissolved_oxygen", "fish_images", "shrimp_images", "feeding", "mortality", "aerator_performance", "weather", "sensor_faults", "laboratory", "other"];
const SOURCES = ["synthetic", "public_dataset", "aquasmart_hardware", "expert_verified", "unverified"];
const ST: Record<string, string> = { uploaded: "bg-slate-100 text-slate-700", validated: "bg-sky-100 text-sky-800", validation_failed: "bg-red-100 text-red-700", approved: "bg-emerald-100 text-emerald-800", rejected: "bg-amber-100 text-amber-800", archived: "bg-slate-200 text-slate-500" };
const SRC: Record<string, string> = { synthetic: "bg-violet-100 text-violet-800", public_dataset: "bg-sky-100 text-sky-800", aquasmart_hardware: "bg-teal-100 text-teal-800", expert_verified: "bg-emerald-100 text-emerald-800", unverified: "bg-amber-100 text-amber-800" };
const size = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${(b / 1e3).toFixed(0)} KB`);

export function Datasets() {
  const [f, setF] = useState({ category: "", status: "", source_type: "", q: "" });
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const { data, reload } = useApi<DS[]>(`/api/admin/datasets?${qs}`);
  const stats = useApi<{ total_datasets: number; total_versions: number; total_rows: number; by_status: Record<string, number> }>("/api/admin/datasets/stats");
  const [sel, setSel] = useState<DS | null>(null);
  const [preview, setPreview] = useState<{ columns: string[]; rows: unknown[][] } | null>(null);
  const [up, setUp] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const refresh = async (d?: DS) => { await reload(); void stats.reload(); if (d) setSel(d); };
  useEffect(() => { setPreview(null); if (sel?.latest_version && ["csv", "xlsx"].includes(sel.latest_version.file_format)) get<{ columns: string[]; rows: unknown[][] }>(`/api/admin/datasets/${sel.id}/versions/${sel.latest_version.version_number}/preview?rows=20`).then(setPreview).catch(() => {}); }, [sel?.id, sel?.latest_version?.id]);
  const act = async (fn: () => Promise<DS>) => { setBusy(true); setErr(null); try { await refresh(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const status = (s: string) => { const reason = prompt(`Reason for '${s}' (saved in the audit log):`); if (reason && reason.length >= 3 && sel) void act(() => post<DS>(`/api/admin/datasets/${sel.id}/status`, { status: s, reason })); };
  const v = sel?.latest_version;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Data & AI · Super administrator only" title="Dataset Management"
        subtitle="Upload CSV, XLSX, JSON, ZIP and image datasets. Files are validated on upload, versioned, hashed and never executed. Farmers and technicians cannot access this area."
        actions={<button className="btn-primary" onClick={() => setUp(true)}>+ Upload dataset</button>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Datasets" value={stats.data?.total_datasets ?? "—"} /><Stat label="Versions" value={stats.data?.total_versions ?? "—"} />
        <Stat label="Total rows" value={stats.data?.total_rows.toLocaleString() ?? "—"} /><Stat label="Approved" value={stats.data?.by_status.approved ?? 0} tone="text-emerald-700" />
        <Stat label="Awaiting decision" value={(stats.data?.by_status.validated ?? 0) + (stats.data?.by_status.uploaded ?? 0)} tone="text-amber-600" />
      </div>
      <div className="flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Search name…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <Select value={f.category} onChange={(x) => setF({ ...f, category: x })} placeholder="All categories" options={CATEGORIES.map((c) => ({ value: c, label: pretty(c) }))} />
        <Select value={f.status} onChange={(x) => setF({ ...f, status: x })} placeholder="All statuses" options={Object.keys(ST).map((c) => ({ value: c, label: pretty(c) }))} />
        <Select value={f.source_type} onChange={(x) => setF({ ...f, source_type: x })} placeholder="All sources" options={SOURCES.map((c) => ({ value: c, label: pretty(c) }))} />
      </div>
      <div className="grid gap-6 2xl:grid-cols-[1fr_480px]">
        <Card pad={false}>
          <Table rows={data ?? []} rowKey={(d) => d.id} onRow={setSel} empty="No datasets match"
            cols={[{ h: "Dataset", c: (d) => <div><div className="font-medium">{d.name}</div><div className="text-xs text-slate-500">{pretty(d.category)} · {d.species} · {d.license}</div></div> },
              { h: "Source", c: (d) => <Badge className={SRC[d.source_type]}>{pretty(d.source_type)}</Badge> },
              { h: "Rows", c: (d) => d.latest_version?.row_count?.toLocaleString() ?? (d.latest_version?.quality_summary.image_count ? `${d.latest_version.quality_summary.image_count} img` : "—") },
              { h: "Ver.", c: (d) => `v${d.latest_version?.version_number ?? 0}` }, { h: "Quality", c: (d) => <span className="text-xs">{pretty(d.latest_version?.validation_status)}</span> },
              { h: "Status", c: (d) => <Badge className={ST[d.status]}>{pretty(d.status)}</Badge> }]} />
        </Card>
        {sel && v && <Card title={sel.name} actions={<button className="btn-ghost px-2 py-1 text-xs" onClick={() => setSel(null)}>✕</button>}>
          <div className="space-y-4 text-sm">
            {sel.source_type === "synthetic" && <Notice tone="sim">SYNTHETIC data — not real pond measurements. Suitable for pipeline development and prototype testing only.</Notice>}
            <div className="text-xs text-slate-500">{sel.source}</div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              {[["File", v.original_filename], ["Size", size(v.size_bytes)], ["Rows × cols", `${v.row_count ?? "—"} × ${v.column_count ?? "—"}`], ["Duplicates", v.quality_summary.duplicate_rows ?? "—"],
                ["Missing (overall)", `${v.quality_summary.missing_pct_overall ?? 0}%`], ["SHA-256", `${v.sha256.slice(0, 14)}…`], ["Uploaded", fmtDateTime(v.uploaded_at)], ["Versions", sel.version_count]]
                .map(([k, val]) => <div key={String(k)}><div className="text-slate-500">{k}</div><div className="truncate font-medium">{val}</div></div>)}
            </div>
            {v.quality_summary.error && <Notice tone="error">{v.quality_summary.error}</Notice>}
            {!!v.quality_summary.warnings?.length && <Notice tone="warn">{v.quality_summary.warnings.join(" · ")}</Notice>}
            {v.quality_summary.out_of_range && Object.keys(v.quality_summary.out_of_range).length > 0 && <p className="text-xs text-amber-700">Out-of-range readings: {Object.entries(v.quality_summary.out_of_range).map(([k, n]) => `${k} (${n})`).join(", ")} — for synthetic data these are intentionally injected sensor faults.</p>}
            {Object.entries(v.labels).slice(0, 3).map(([col, dist]) => { const tot = Object.values(dist).reduce((a, b) => a + b, 0); return (
              <div key={col}><div className="mb-1 text-xs font-semibold text-slate-500">{col}</div>{Object.entries(dist).slice(0, 8).map(([k, n]) => (
                <div key={k} className="mb-0.5 flex items-center gap-2 text-xs"><span className="w-28 truncate">{k}</span><div className="h-2 flex-1 rounded bg-slate-100"><div className="h-2 rounded bg-teal-500" style={{ width: `${(n / tot) * 100}%` }} /></div><span className="w-12 text-right tabular-nums">{n}</span></div>))}</div>); })}
            {preview && preview.columns.length > 0 && <div className="max-h-52 overflow-auto rounded-xl border border-slate-200"><table className="text-[11px]"><thead className="sticky top-0 bg-slate-50"><tr>{preview.columns.map((c) => <th key={c} className="whitespace-nowrap px-2 py-1 text-left">{c}</th>)}</tr></thead>
              <tbody>{preview.rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((c, j) => <td key={j} className="whitespace-nowrap px-2 py-1">{c === null ? "∅" : String(c)}</td>)}</tr>)}</tbody></table></div>}
            <ErrorBox error={err} />
            <div className="flex flex-wrap gap-2">
              <button className="btn-teal py-1.5 text-xs" disabled={busy || sel.status !== "validated"} onClick={() => status("approved")}>Approve</button>
              <button className="btn-ghost py-1.5 text-xs" disabled={busy || !["uploaded", "validated", "validation_failed"].includes(sel.status)} onClick={() => status("rejected")}>Reject</button>
              <button className="btn-ghost py-1.5 text-xs" disabled={busy || sel.status === "archived"} onClick={() => status("archived")}>Archive</button>
              <button className="btn-ghost py-1.5 text-xs" disabled={busy || ["approved", "archived"].includes(sel.status)} onClick={() => act(() => post<DS>(`/api/admin/datasets/${sel.id}/validate`))}>Re-validate</button>
              <button className="btn-ghost py-1.5 text-xs" onClick={() => download(`/api/admin/datasets/${sel.id}/versions/${v.version_number}/download`, v.original_filename)}>Download</button>
              <label className={`btn-ghost cursor-pointer py-1.5 text-xs ${sel.status === "archived" ? "pointer-events-none opacity-40" : ""}`}>New version<input type="file" className="hidden" accept=".csv,.xlsx,.json,.zip,image/*"
                onChange={(e) => { const file = e.target.files?.[0]; if (!file) return; const fd = new FormData(); fd.append("file", file); fd.append("notes", prompt("Version notes (optional)") ?? ""); void act(() => upload<DS>(`/api/admin/datasets/${sel.id}/versions`, fd)); e.target.value = ""; }} /></label>
            </div>
          </div>
        </Card>}
      </div>
      <UploadDialog open={up} onClose={() => setUp(false)} onDone={(d) => { setUp(false); void refresh(d); }} />
    </div>
  );
}

function UploadDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (d: DS) => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { onDone(await upload<DS>("/api/admin/datasets", new FormData(e.currentTarget))); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Upload dataset" wide>
      <form onSubmit={submit} className="grid grid-cols-2 gap-3">
        <label className="col-span-2"><span className="label">Name *</span><input name="name" required minLength={3} className="input" /></label>
        <label><span className="label">Category *</span><select name="category" className="input" required>{CATEGORIES.map((c) => <option key={c} value={c}>{pretty(c)}</option>)}</select></label>
        <label><span className="label">Data source *</span><select name="source_type" className="input" required>{SOURCES.map((c) => <option key={c} value={c}>{pretty(c)}</option>)}</select></label>
        <label><span className="label">Licence *</span><input name="license" required className="input" placeholder="e.g. CC BY 4.0" /></label>
        <label><span className="label">Species</span><input name="species" defaultValue="mixed" className="input" /></label>
        <label className="col-span-2"><span className="label">Source / citation</span><input name="source" className="input" placeholder="URL, DOI, device or farm" /></label>
        <label className="col-span-2"><span className="label">Description</span><textarea name="description" rows={2} className="input" /></label>
        <label className="col-span-2"><span className="label">File (CSV, XLSX, JSON, ZIP, image) *</span><input name="file" type="file" required className="input" accept=".csv,.xlsx,.json,.zip,image/*" /></label>
        <p className="col-span-2 text-xs text-slate-500">Validation checks format/magic bytes, duplicates (rows + file hash), missing values, unit ranges, timestamps and label distributions. ZIPs are inspected, never extracted or executed; scripts, executables and pickled models are rejected.</p>
        <div className="col-span-2"><ErrorBox error={err} /></div>
        <div className="col-span-2 flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy}>{busy ? "Uploading…" : "Upload & validate"}</button></div>
      </form>
    </Modal>
  );
}

/* ================================ MODELS ================================ */
type MV = { id: string; version: number; algorithm: string; status: string; dataset_version_id: string | null; training_info: Record<string, unknown>; metrics: Record<string, unknown>; notes: string; created_at: string; trained_at: string | null; deployed_at: string | null; has_artifact: boolean; task: string; model_name: string };
type MM = { id: string; name: string; task: string; description: string; versions: MV[] };
const MST: Record<string, string> = { registered: "bg-slate-100", training: "bg-sky-100 text-sky-800", trained: "bg-indigo-100 text-indigo-800", approved: "bg-teal-100 text-teal-800", deployed: "bg-emerald-500 text-white", deactivated: "bg-slate-200 text-slate-500", failed: "bg-red-100 text-red-700" };

function Metrics({ mv }: { mv: MV }) {
  const m = mv.metrics as Record<string, never>;
  if (!m || !Object.keys(m).length) return <span className="text-xs text-slate-400">{mv.notes || "No metrics"}</span>;
  return (
    <div className="space-y-2 text-xs">
      {mv.task === "do_forecast" && <table className="w-full"><thead><tr className="text-slate-500"><th className="text-left">Horizon</th><th>MAE</th><th>RMSE</th><th>Persistence MAE</th><th>Improvement</th></tr></thead>
        <tbody>{[15, 30, 60].map((h) => { const x = m[`h${h}`] as Record<string, number> | undefined; return x ? <tr key={h} className="text-center"><td className="text-left">{h} min</td><td>{x.mae}</td><td>{x.rmse}</td><td>{x.persistence_mae}</td><td className="font-semibold text-emerald-700">{x.improvement_vs_persistence_pct}%</td></tr> : null; })}</tbody></table>}
      {mv.task === "risk_classification" && m.macro_f1 !== undefined && <>
        <div>Macro-F1: <b>{m.macro_f1}</b></div>
        <div className="flex flex-wrap gap-1">{Object.entries(m.per_class_recall as Record<string, number>).map(([k, r]) => <Badge key={k}>{k} recall {r}</Badge>)}</div>
        {(m.confusion_matrix as { labels: string[]; matrix: number[][] }) && <table className="mt-1"><tbody>{(m.confusion_matrix as { labels: string[]; matrix: number[][] }).matrix.map((row, i) => (
          <tr key={i}><td className="pr-2 text-slate-500">{(m.confusion_matrix as { labels: string[] }).labels[i]}</td>{row.map((c, j) => <td key={j} className={`px-1.5 text-center ${i === j ? "bg-emerald-50 font-semibold" : ""}`}>{c}</td>)}</tr>))}</tbody></table>}
      </>}
      {m.feature_importance && <div className="text-slate-500">Top features: {Object.keys(m.feature_importance as object).slice(0, 5).join(", ")}</div>}
      <div className="text-slate-500">Train {m.train_rows} · test {m.test_rows} rows · split: {m.split}</div>
      {m.caveat && <div className="rounded-lg bg-amber-50 px-2 py-1 text-amber-800">{m.caveat}</div>}
      {mv.notes && <div className="text-slate-500">{mv.notes}</div>}
    </div>
  );
}

export function Models({ deployView = false }: { deployView?: boolean }) {
  const { data, reload } = useApi<MM[]>("/api/admin/ml/models", 5000);
  const cat = useApi<{ tasks: Record<string, string>; trainable_tasks: string[]; algorithms: Record<string, string>; not_available: Record<string, string> }>("/api/admin/ml/catalog");
  const ds = useApi<DS[]>("/api/admin/datasets?status=approved");
  const [create, setCreate] = useState(false);
  const [train, setTrain] = useState<MM | null>(null);
  const [ext, setExt] = useState<MM | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<"registry" | "deploy">(deployView ? "deploy" : "registry");
  useEffect(() => setTab(deployView ? "deploy" : "registry"), [deployView]);
  const act = async (vid: string, action: string) => { setErr(null); try { await post(`/api/admin/ml/versions/${vid}/action`, { action, reason: prompt("Reason (audit log):") ?? "" }); void reload(); } catch (e) { setErr((e as Error).message); } };
  const deployed = useMemo(() => (data ?? []).flatMap((m) => m.versions.filter((v) => v.status === "deployed").map((v) => ({ ...v, model: m }))), [data]);
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Data & AI · Super administrator only" title={deployView ? "Model Deployment" : "ML Model Registry"}
        subtitle="Train from approved datasets, compare versions, approve, deploy, deactivate and roll back. Artifacts are built by the server only — uploaded scripts or pickles are never executed."
        actions={<button className="btn-primary" onClick={() => setCreate(true)}>+ New model</button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "registry", label: "Registry & versions" }, { id: "deploy", label: "Deployments" }]} />
      {cat.data && <Notice>Available algorithms: {Object.values(cat.data.algorithms).join(", ")}. {Object.values(cat.data.not_available).join(" · ")}. Trainable tasks: {cat.data.trainable_tasks.map(pretty).join(", ")}.</Notice>}
      <ErrorBox error={err} />
      {tab === "deploy" && <Card title="Currently deployed (serving predictions)" pad={false}>
        <Table rows={deployed} rowKey={(v) => v.id} empty="No models deployed — the app shows predictions as 'not available'."
          cols={[{ h: "Task", c: (v) => pretty(v.task) }, { h: "Model", c: (v) => `${v.model.name} v${v.version}` }, { h: "Algorithm", c: (v) => pretty(v.algorithm) },
            { h: "Deployed", c: (v) => fmtDateTime(v.deployed_at) }, { h: "Dataset", c: (v) => String(v.training_info.dataset ?? "—") },
            { h: "", c: (v) => <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(v.id, "deactivate")}>Deactivate</button> }]} />
      </Card>}
      <div className="space-y-4">{(data ?? []).map((m) => (
        <Card key={m.id} title={<span>{m.name} <Badge className="ml-2">{cat.data?.tasks[m.task] ?? m.task}</Badge></span>}
          actions={<>{cat.data?.trainable_tasks.includes(m.task) && <button className="btn-teal py-1 text-xs" onClick={() => setTrain(m)}>Train new version</button>}<button className="btn-ghost py-1 text-xs" onClick={() => setExt(m)}>Register external</button></>}>
          {m.description && <p className="mb-3 text-xs text-slate-500">{m.description}</p>}
          {m.versions.length === 0 ? <p className="text-sm text-slate-400">No versions — this model is shown to users as <b>not available</b>.</p> : (
            <div className="space-y-3">{[...m.versions].reverse().map((v) => (
              <div key={v.id} className="grid gap-3 rounded-2xl border border-slate-200 p-4 lg:grid-cols-[220px_1fr_auto]">
                <div className="text-sm"><div className="flex items-center gap-2 font-semibold">v{v.version} <Badge className={MST[v.status]}>{v.status}</Badge></div>
                  <div className="text-xs text-slate-500">{pretty(v.algorithm)}</div><div className="text-xs text-slate-500">{String(v.training_info.dataset ?? (v.training_info.external ? "External (metadata only)" : "—"))}</div>
                  <div className="text-[11px] text-slate-400">{v.trained_at ? `Trained ${fmtDateTime(v.trained_at)}` : `Created ${fmtDateTime(v.created_at)}`}</div></div>
                <Metrics mv={v} />
                <div className="flex flex-col gap-1">
                  {v.status === "trained" && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(v.id, "approve")}>Approve</button>}
                  {v.status === "approved" && <button className="btn-teal px-2 py-1 text-xs" onClick={() => act(v.id, "deploy")}>Deploy</button>}
                  {v.status === "deactivated" && v.has_artifact && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(v.id, "rollback")}>Roll back to this</button>}
                  {v.status === "deployed" && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(v.id, "deactivate")}>Deactivate</button>}
                  {v.status === "training" && <span className="text-xs text-sky-700">Training…</span>}
                  {v.status === "registered" && !v.has_artifact && <span className="max-w-[140px] text-[11px] text-slate-400">External — not servable in this build</span>}
                </div>
              </div>
            ))}</div>
          )}
        </Card>
      ))}</div>
      <FormModal open={create} onClose={() => setCreate(false)} title="New model" initial={{ task: "do_forecast" }}
        fields={[{ name: "name", label: "Model name", required: true, full: true }, { name: "task", label: "Task", type: "select", required: true, options: Object.entries(cat.data?.tasks ?? {}).map(([k, l]) => ({ value: k, label: l })) }, { name: "description", label: "Description", type: "textarea" }]}
        onSubmit={async (v) => { await post("/api/admin/ml/models", v); void reload(); }} />
      <FormModal open={!!train} onClose={() => setTrain(null)} title={`Train — ${train?.name}`} initial={{ algorithm: "random_forest" }}
        fields={[{ name: "algorithm", label: "Algorithm", type: "select", required: true, options: Object.entries(cat.data?.algorithms ?? {}).map(([k, l]) => ({ value: k, label: l })) },
          { name: "dataset_version_id", label: "Approved dataset version", type: "select", required: true, options: (ds.data ?? []).filter((d) => d.latest_version).map((d) => ({ value: d.latest_version!.id, label: `${d.name} v${d.latest_version!.version_number}` })) },
          { name: "notes", label: "Notes", type: "textarea" }]}
        onSubmit={async (v) => { await post(`/api/admin/ml/models/${train!.id}/train`, v); void reload(); }} />
      <FormModal open={!!ext} onClose={() => setExt(null)} title={`Register externally trained version — ${ext?.name}`} initial={{ algorithm: "lstm", metrics: "{}" }}
        extra={<Notice tone="warn">Metadata only. No artifact is uploaded or executed, so this version cannot be deployed until a controlled serving environment exists.</Notice>}
        fields={[{ name: "algorithm", label: "Algorithm", required: true }, { name: "metrics", label: "Reported metrics (JSON)", type: "textarea" }, { name: "notes", label: "Notes / where it was trained", type: "textarea" }]}
        onSubmit={async (v) => { let metrics = {}; try { metrics = JSON.parse(String(v.metrics || "{}")); } catch { throw new Error("Metrics must be JSON"); } await post(`/api/admin/ml/models/${ext!.id}/register-external`, { algorithm: v.algorithm, metrics, notes: v.notes }); void reload(); }} />
    </div>
  );
}
