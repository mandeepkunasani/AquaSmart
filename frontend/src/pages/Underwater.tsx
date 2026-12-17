import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AuthImage, Badge, Card, Empty, ErrorBox, Notice, PageHeader, Select, Spinner, Stat, Table } from "../components/ui";
import { del, post, put, upload } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime, pretty } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Camera, Tank } from "../lib/types";

interface Video {
  id: string; tank_id: string | null; camera_id: string | null; species_group: string; original_name: string; size_bytes: number;
  duration_s: number | null; fps: number | null; width: number | null; height: number | null; status: string; progress: number; error: string;
  frame_interval_s: number; detector: string; detector_label: string; created_at: string; finished_at: string | null; notes: string;
  quality: { frames_extracted?: number; frames_usable?: number; frames_rejected?: number; reject_reasons?: Record<string, number>; mean_sharpness?: number; mean_brightness?: number; visibility_note?: string };
  summary: {
    max_visible_in_a_frame?: number; mean_visible_per_usable_frame?: number; unique_tracks_observed?: number; observation_kind?: string;
    estimated_population_note?: string; validated_count?: number | null; validated_count_by?: string; limitations?: string[]; model?: string;
    tracks_confirmed_by_reviewer?: number; tracks_rejected_by_reviewer?: number; size?: { note: string };
  };
}
interface Track { id: string; track_no: number; first_t: number; last_t: number; n_obs: number; mean_speed_px_s: number | null; direction_deg: number | null; review_status: string }
interface Frame { id: string; idx: number; t_sec: number; path: string; annotated_path: string | null; usable: boolean; reject_reason: string; n_detections: number; sharpness: number; brightness: number }
interface Size { calibrated: boolean; pixels_per_cm: number | null; tracks: { track_no: number; box_long_side_px: number | null; length_cm: number | null; basis: string }[];
  mean_length_cm: number | null; distribution: { from: number; to: number; count: number }[] | null; warnings: string[] }
interface Bio { available: boolean; reason?: string; avg_weight_g?: number; tracked_total_g?: number; indicative_pond_biomass_kg?: number | null; indicative_note?: string;
  parameters?: { a: number; b: number; source: string; validated: boolean }; warnings?: string[] }
interface Feed { result: string; message?: string; motion_before?: number; motion_after?: number; motion_ratio?: number | null; note: string; uneaten_feed_detection: string; frames_before: number; frames_after: number }
interface Caps { video_formats: string[]; max_video_mb: number; max_video_minutes: number; frame_intervals_s: number[]; detectors: Record<string, string>; notes: string[] }

const STATUS_STYLE: Record<string, string> = {
  uploaded: "bg-slate-100 text-slate-700", queued: "bg-sky-100 text-sky-800", processing: "bg-indigo-100 text-indigo-800",
  completed: "bg-emerald-100 text-emerald-800", failed: "bg-red-100 text-red-800", requires_review: "bg-amber-100 text-amber-800",
};
const StatusBadge = ({ s }: { s: string }) => <Badge className={STATUS_STYLE[s] ?? ""}>{pretty(s)}</Badge>;
const mb = (n: number) => `${(n / 1048576).toFixed(1)} MB`;

export function UnderwaterHub() {
  const { user } = useAuth();
  const nav = useNavigate();
  const { data, error, reload } = useApi<Video[]>("/api/underwater/videos", 4000);
  const { data: caps } = useApi<Caps>("/api/underwater/capabilities");
  const { data: tanks } = useApi<Tank[]>("/api/tanks");
  const { data: cams } = useApi<Camera[]>("/api/cameras");
  const [tank, setTank] = useState("");
  const [cam, setCam] = useState("");
  const [interval, setIntervalS] = useState("1");
  const [detector, setDetector] = useState("motion_candidates");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const canUpload = user?.role !== "technician";
  const tid = tank || tanks?.[0]?.id || "";
  const sel = tanks?.find((t) => t.id === tid);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(null); setMsg(null);
    if (!file || !sel) { setErr("Choose a tank and a video file"); return; }
    const fd = new FormData();
    fd.append("tank_id", sel.id); fd.append("species_group", sel.species_group.toLowerCase()); fd.append("camera_id", cam);
    fd.append("frame_interval_s", interval); fd.append("detector", detector); fd.append("notes", notes); fd.append("file", file);
    setBusy(true);
    try {
      const r = await upload<{ id: string; duplicate_of: string | null }>("/api/underwater/videos", fd);
      setMsg(r.duplicate_of ? "Uploaded. This exact file was uploaded before; both copies are kept." : "Uploaded and queued for background processing.");
      setFile(null); setNotes(""); void reload();
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Underwater Intelligence" title="Underwater Video Inspections"
        subtitle="Import underwater video (for example from a microSD action camera), check image quality and track moving objects. Results are for review, not diagnosis." />
      <Notice tone="warn"><b>No trained fish or shrimp detection model is deployed.</b> The only detector available is <i>motion candidates</i>: it marks anything that moves
        (fish, debris, bubbles, camera shake) and misses still animals. It is a pipeline baseline, not AI species detection. Counts are what the camera saw, never the pond population.</Notice>
      {canUpload && (
        <Card title="Import a video">
          <form className="grid gap-3 md:grid-cols-4" onSubmit={submit}>
            <label className="text-xs font-semibold text-slate-500">Tank
              <Select className="mt-1 w-full" value={tid} onChange={setTank} options={(tanks ?? []).map((t) => ({ value: t.id, label: `${t.code} (${t.species_group})` }))} /></label>
            <label className="text-xs font-semibold text-slate-500">Camera (optional)
              <Select className="mt-1 w-full" value={cam} onChange={setCam} placeholder="None / file import" options={(cams ?? []).filter((c) => c.farm_id === sel?.farm_id).map((c) => ({ value: c.id, label: c.code }))} /></label>
            <label className="text-xs font-semibold text-slate-500">Frame every
              <Select className="mt-1 w-full" value={interval} onChange={setIntervalS} options={(caps?.frame_intervals_s ?? [1]).map((n) => ({ value: String(n), label: `${n} s` }))} /></label>
            <label className="text-xs font-semibold text-slate-500">Detector
              <Select className="mt-1 w-full" value={detector} onChange={setDetector} options={Object.entries(caps?.detectors ?? {}).map(([k, v]) => ({ value: k, label: v }))} /></label>
            <input className="input md:col-span-2" placeholder="Notes (camera position, feeding, conditions)" value={notes} onChange={(e) => setNotes(e.target.value)} />
            <label className="btn-ghost cursor-pointer text-center">{file ? `${file.name.slice(0, 28)} (${mb(file.size)})` : "Choose video file"}
              <input type="file" className="hidden" accept={(caps?.video_formats ?? []).join(",") + ",video/*"} onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
            <button className="btn-primary" disabled={busy}>{busy ? "Uploading…" : "Upload and queue"}</button>
          </form>
          <p className="mt-2 text-xs text-slate-500">Formats: {caps?.video_formats.join(", ")}. Up to {caps?.max_video_mb} MB and {caps?.max_video_minutes} minutes. {caps?.notes[caps.notes.length - 1]}</p>
          <div className="mt-3 space-y-2">{msg && <Notice tone="ok">{msg}</Notice>}<ErrorBox error={err} /></div>
        </Card>
      )}
      <Card title="Inspection history" pad={false}>
        <ErrorBox error={error} />
        {!data ? <Spinner /> : (
          <Table rows={data} rowKey={(v) => v.id} empty="No videos imported yet" onRow={(v) => nav(`/underwater/${v.id}`)} cols={[
            { h: "Video", c: (v) => <div><div className="font-medium">{v.original_name}</div><div className="text-xs text-slate-400">{tanks?.find((t) => t.id === v.tank_id)?.code} · {mb(v.size_bytes)}</div></div> },
            { h: "Status", c: (v) => <div><StatusBadge s={v.status} />{v.status === "processing" && <div className="mt-1 text-xs text-slate-500">{Math.round(v.progress * 100)}%</div>}{v.error && <div className="mt-1 max-w-xs text-xs text-red-600">{v.error}</div>}</div> },
            { h: "Detector", c: (v) => <span className="text-xs">{v.detector_label}</span> },
            { h: "Frames", c: (v) => v.quality.frames_extracted ? `${v.quality.frames_usable}/${v.quality.frames_extracted} usable` : "—" },
            { h: "Tracks seen", c: (v) => v.summary.unique_tracks_observed ?? "—" },
            { h: "Imported", c: (v) => fmtDateTime(v.created_at) },
          ]} />
        )}
      </Card>
    </div>
  );
}

export function UnderwaterDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user } = useAuth();
  const { data: v, error, reload } = useApi<Video & { tracks: Track[]; calibration?: { pixels_per_cm: number; reference_note: string } | null }>(`/api/underwater/videos/${id}`, 4000);
  const { data: frames } = useApi<Frame[]>(v && v.status !== "queued" && v.status !== "processing" ? `/api/underwater/videos/${id}/frames` : null);
  const [only, setOnly] = useState(true);
  const [pos, setPos] = useState(0);
  const [count, setCount] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [refCm, setRefCm] = useState("");
  const [refPx, setRefPx] = useState("");
  const [refNote, setRefNote] = useState("");
  const [feedAt, setFeedAt] = useState("");
  const [feedWin, setFeedWin] = useState("30");
  const [feedRes, setFeedRes] = useState<Feed | null>(null);
  const done = !!v && (v.status === "completed" || v.status === "requires_review");
  const size = useApi<Size>(done ? `/api/underwater/videos/${id}/size?r=${v?.summary?.tracks_confirmed_by_reviewer ?? 0}` : null);
  const bio = useApi<Bio>(done ? `/api/underwater/videos/${id}/biomass?r=${v?.summary?.tracks_confirmed_by_reviewer ?? 0}` : null);
  const canWrite = user?.role !== "technician";
  if (error) return <ErrorBox error={error} />;
  if (!v) return <Spinner />;
  const list = (frames ?? []).filter((f) => !only || f.n_detections > 0);
  const cur = list[Math.min(pos, Math.max(0, list.length - 1))];
  const s = v.summary, q = v.quality;
  const run = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); void reload(); } catch (e) { setErr((e as Error).message); } };

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Underwater Intelligence" title={v.original_name}
        subtitle={<span><Link to="/underwater" className="text-teal-700 underline">All inspections</Link> · {v.duration_s?.toFixed(1)} s · {v.width}×{v.height} · {v.fps} fps · {v.detector_label}</span>}
        actions={canWrite ? <div className="flex gap-2">
          <button className="btn-ghost" disabled={v.status === "processing" || v.status === "queued"} onClick={() => run(() => post(`/api/underwater/videos/${v.id}/reprocess`, {}))}>Reprocess</button>
          <button className="btn-ghost text-red-600" disabled={v.status === "processing"} onClick={() => { if (confirm("Delete this video and all its results?")) void run(async () => { await del(`/api/underwater/videos/${v.id}`); nav("/underwater"); }); }}>Delete</button>
        </div> : undefined} />
      <ErrorBox error={err} />
      <div className="flex flex-wrap items-center gap-2"><StatusBadge s={v.status} />
        {(v.status === "queued" || v.status === "processing") && <span className="text-sm text-slate-500">Processing in the background… {Math.round(v.progress * 100)}%</span>}
        {v.status === "requires_review" && <span className="text-sm text-amber-700">A person must review these results before relying on them.</span>}
        {v.error && <span className="text-sm text-red-600">{v.error}</span>}</div>
      {(v.status === "completed" || v.status === "requires_review") && (<>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <Stat label="Max visible in one frame" value={s.max_visible_in_a_frame ?? 0} hint={`${s.observation_kind ?? ""}`} />
          <Stat label="Mean per usable frame" value={s.mean_visible_per_usable_frame ?? 0} />
          <Stat label="Unique tracks observed" value={s.unique_tracks_observed ?? 0} hint="temporary IDs in this video" />
          <Stat label="Estimated population" value="Not estimated" tone="text-slate-500" hint="needs a validated method" />
          <Stat label="Validated count" value={s.validated_count ?? "—"} hint={s.validated_count_by ? `by ${s.validated_count_by}` : "entered by a person"} />
        </div>
        <Card title="Image quality">
          <div className="grid gap-3 text-sm sm:grid-cols-4">
            <div>Extracted <b>{q.frames_extracted}</b></div><div>Usable <b>{q.frames_usable}</b></div>
            <div>Rejected <b>{q.frames_rejected}</b> {q.reject_reasons && Object.keys(q.reject_reasons).length > 0 && <span className="text-xs text-slate-500">({Object.entries(q.reject_reasons).map(([k, n]) => `${pretty(k)} ${n}`).join(", ")})</span>}</div>
            <div>Sharpness {q.mean_sharpness} · Brightness {q.mean_brightness}</div>
          </div>
          <p className="mt-2 text-xs text-slate-500">{q.visibility_note}</p>
        </Card>
        <Card title="Frames" actions={<label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={only} onChange={(e) => { setOnly(e.target.checked); setPos(0); }} /> Only frames with detections</label>}>
          {!cur ? <Empty title={only ? "No frames with detections" : "No frames"}>{only ? "Untick the filter to browse all extracted frames." : ""}</Empty> : (
            <div className="space-y-3">
              <AuthImage path={cur.annotated_path ?? cur.path} alt={`frame ${cur.idx}`} className="mx-auto max-h-[480px] w-full rounded-xl bg-slate-900 object-contain" />
              <input type="range" min={0} max={list.length - 1} value={Math.min(pos, list.length - 1)} onChange={(e) => setPos(+e.target.value)} className="w-full" />
              <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-500">
                <span>Frame {cur.idx} · {cur.t_sec.toFixed(1)} s · {cur.n_detections} candidate(s)</span>
                <span>{cur.usable ? "Usable" : <Badge className="bg-amber-100 text-amber-800">Rejected: {pretty(cur.reject_reason)}</Badge>}</span>
              </div>
            </div>)}
        </Card>
        <Card title="Tracks (temporary IDs)" pad={false}>
          <Table rows={v.tracks} rowKey={(t) => t.id} empty="No tracks. A track needs repeated sightings across frames." cols={[
            { h: "Track", c: (t) => `#${t.track_no}` }, { h: "Seen", c: (t) => `${t.first_t.toFixed(1)}–${t.last_t.toFixed(1)} s (${t.n_obs} frames)` },
            { h: "Speed", c: (t) => (t.mean_speed_px_s == null ? "—" : `${t.mean_speed_px_s.toFixed(0)} px/s`) },
            { h: "Direction", c: (t) => (t.direction_deg == null ? "—" : `${t.direction_deg.toFixed(0)}°`) },
            { h: "Review", c: (t) => <Badge className={t.review_status === "confirmed" ? "bg-emerald-100 text-emerald-800" : t.review_status === "rejected" ? "bg-slate-200" : "bg-amber-100 text-amber-800"}>{pretty(t.review_status)}</Badge> },
            { h: "", c: (t) => canWrite && <div className="flex gap-1">
              <button className="btn-ghost text-xs" onClick={() => run(() => post(`/api/underwater/videos/${v.id}/tracks/${t.track_no}/review`, { status: "confirmed" }))}>Real animal</button>
              <button className="btn-ghost text-xs" onClick={() => run(() => post(`/api/underwater/videos/${v.id}/tracks/${t.track_no}/review`, { status: "rejected" }))}>Not an animal</button></div> },
          ]} />
          <p className="px-5 pb-4 text-xs text-slate-500">Speeds are in image pixels per second. The camera is not calibrated, so they are not cm/s.</p>
        </Card>
        <Card title="Size and weight estimate (experimental)">
          <Notice tone="warn">Sizes come from calibrated bounding boxes or lengths you enter. A box is not a verified body length, and a calibration is only valid for animals at the
            same distance as the reference object. Only tracks you marked <b>Real animal</b> are used.</Notice>
          {canWrite && (
            <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => { await put(`/api/underwater/videos/${v.id}/calibration`, { reference_length_cm: Number(refCm), reference_pixels: Number(refPx), reference_note: refNote }); size.reload(); bio.reload(); }); }}>
              <label className="text-xs font-semibold text-slate-500">Reference object length (cm)<input className="input mt-1 w-44" type="number" step="any" min="0" required value={refCm} onChange={(e) => setRefCm(e.target.value)} /></label>
              <label className="text-xs font-semibold text-slate-500">Same object in the video (pixels)<input className="input mt-1 w-44" type="number" step="any" min="0" required value={refPx} onChange={(e) => setRefPx(e.target.value)} /></label>
              <input className="input min-w-[12rem] flex-1" placeholder="What object, and how far from the lens?" value={refNote} onChange={(e) => setRefNote(e.target.value)} />
              <button className="btn-primary">{v.calibration ? "Update calibration" : "Save calibration"}</button>
            </form>)}
          <p className="mt-2 text-xs text-slate-500">{v.calibration ? `Calibrated: ${v.calibration.pixels_per_cm.toFixed(2)} px/cm (${v.calibration.reference_note || "no note"})` : "Not calibrated: sizes are shown in pixels only."}</p>
          {size.data && <div className="mt-3 text-sm">
            {size.data.tracks.length === 0 ? <p className="text-slate-500">No confirmed tracks yet. Mark tracks as Real animal above.</p> : (
              <Table rows={size.data.tracks} rowKey={(t) => String(t.track_no)} cols={[
                { h: "Track", c: (t) => `#${t.track_no}` }, { h: "Box long side", c: (t) => (t.box_long_side_px ? `${t.box_long_side_px} px` : "—") },
                { h: "Length", c: (t) => (t.length_cm ? `${t.length_cm} cm` : "—") }, { h: "Basis", c: (t) => pretty(t.basis) },
                { h: "Expert length (cm)", c: (t) => canWrite ? <input className="input w-28 py-1" type="number" step="any" min="0" placeholder="enter" onBlur={(e) => { if (e.target.value) void run(async () => { await put(`/api/underwater/videos/${v.id}/tracks/${t.track_no}/length`, { length_cm: Number(e.target.value) }); size.reload(); bio.reload(); }); }} /> : "—" }]} />)}
            {size.data.mean_length_cm != null && <p className="mt-2">Mean length of these tracks: <b>{size.data.mean_length_cm} cm</b></p>}
            {size.data.distribution && <div className="mt-2 flex flex-wrap gap-2 text-xs">{size.data.distribution.map((d) => <Badge key={d.from}>{d.from}–{d.to} cm: {d.count}</Badge>)}</div>}
            <ul className="mt-2 list-disc pl-5 text-xs text-amber-700">{size.data.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
          </div>}
          {bio.data && <div className="mt-4 rounded-xl bg-slate-50 p-3 text-sm">
            <b>Biomass</b>
            {bio.data.available ? <div className="mt-1 space-y-1">
              <div>Average weight of tracked animals: <b>{bio.data.avg_weight_g} g</b> (W = {bio.data.parameters?.a}·L^{bio.data.parameters?.b}; source: {bio.data.parameters?.source}; {bio.data.parameters?.validated ? "validated" : "NOT validated"})</div>
              <div>Indicative pond biomass: {bio.data.indicative_pond_biomass_kg != null ? <b>{bio.data.indicative_pond_biomass_kg} kg</b> : "—"} <span className="text-xs text-slate-500">{bio.data.indicative_note}</span></div>
              <ul className="list-disc pl-5 text-xs text-amber-700">{bio.data.warnings?.map((w) => <li key={w}>{w}</li>)}</ul></div>
              : <p className="mt-1 text-slate-500">Not available: {bio.data.reason}</p>}
          </div>}
        </Card>
        {canWrite && v.detector === "motion_candidates" && <Card title="Feeding activity (observed motion only)">
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => { setFeedRes(await post<Feed>(`/api/underwater/videos/${v.id}/feeding-analysis`, { feed_start_s: Number(feedAt), window_s: Number(feedWin) })); }); }}>
            <label className="text-xs font-semibold text-slate-500">Feed added at (seconds into video)<input className="input mt-1 w-52" type="number" step="any" min="0" required value={feedAt} onChange={(e) => setFeedAt(e.target.value)} /></label>
            <label className="text-xs font-semibold text-slate-500">Compare window (s)<input className="input mt-1 w-36" type="number" min="5" max="600" value={feedWin} onChange={(e) => setFeedWin(e.target.value)} /></label>
            <button className="btn-primary">Compare before and after</button>
          </form>
          {(feedRes ?? (v.summary as { feeding_analysis?: Feed }).feeding_analysis) && (() => { const f = (feedRes ?? (v.summary as { feeding_analysis?: Feed }).feeding_analysis)!; return (
            <div className="mt-3 text-sm">
              <div>Result: <b>{pretty(f.result)}</b>{f.motion_ratio != null && <> (motion after / before = {f.motion_ratio})</>} {f.message && <span className="text-slate-500">{f.message}</span>}</div>
              <p className="mt-1 text-xs text-slate-500">{f.note} Uneaten feed detection: {f.uneaten_feed_detection}.</p>
            </div>); })()}
        </Card>}
        {canWrite && <Card title="Record your own count">
          <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void run(() => post(`/api/underwater/videos/${v.id}/manual-count`, { count: Number(count), note })); }}>
            <input className="input w-32" type="number" min={0} required placeholder="Count" value={count} onChange={(e) => setCount(e.target.value)} />
            <input className="input flex-1" placeholder="How did you count? (e.g. most animals visible at 12 s)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn-primary">Save validated count</button>
          </form>
        </Card>}
        <Card title="Limitations of this result"><ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">{(s.limitations ?? []).map((l) => <li key={l}>{l}</li>)}<li>{s.estimated_population_note}</li><li>{s.size?.note}</li></ul></Card>
      </>)}
    </div>
  );
}
