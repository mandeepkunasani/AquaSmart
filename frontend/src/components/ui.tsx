import { useEffect, useState, type ReactNode } from "react";
import { mediaUrl } from "../lib/api";
import { RISK_STYLE, SEV_STYLE, ago, pretty } from "../lib/format";

export function PageHeader({ title, subtitle, actions, eyebrow }: { title: string; subtitle?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-teal-500">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-ocean-900">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, actions, children, className = "", pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-ocean-900">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </div>
      )}
      <div className={pad ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, tone = "text-ocean-900", icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: string; icon?: ReactNode }) {
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</div>
        {icon && <div className="text-slate-300">{icon}</div>}
      </div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${tone}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Badge({ children, className = "bg-slate-100 text-slate-700" }: { children: ReactNode; className?: string }) {
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ring-black/5 ${className}`}>{children}</span>;
}

export const RiskBadge = ({ level }: { level?: string | null }) =>
  level ? <Badge className={RISK_STYLE[level] ?? "bg-slate-100 text-slate-600"}>{pretty(level)}</Badge> : <Badge>No data</Badge>;
export const SevBadge = ({ s }: { s: string }) => <Badge className={SEV_STYLE[s] ?? ""}>{pretty(s)}</Badge>;

export function StatusDot({ status }: { status?: string | null }) {
  const c = status === "online" || status === "on" ? "bg-emerald-500" : status === "offline" || status === "fault" ? "bg-red-500"
    : status === "simulated" ? "bg-violet-500" : "bg-slate-300";
  return <span className={`inline-block h-2 w-2 rounded-full ${c}`} />;
}

export function SourceBadge({ source }: { source?: string | null }) {
  if (source === "simulated") return <Badge className="bg-violet-100 text-violet-800">SIMULATED</Badge>;
  if (source === "manual") return <Badge className="bg-sky-100 text-sky-800">Manual entry</Badge>;
  if (source === "hardware") return <Badge className="bg-teal-100 text-teal-800">Sensor</Badge>;
  return null;
}

export function Freshness({ f }: { f?: { state: string; message: string; age_seconds: number | null } | null }) {
  if (!f) return null;
  if (f.state === "live") return <Badge className="bg-emerald-50 text-emerald-700"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />Live</Badge>;
  if (f.state === "stale") return <Badge className="bg-red-100 text-red-700">STALE · {f.age_seconds ? ago(new Date(Date.now() - f.age_seconds * 1000).toISOString()) : ""}</Badge>;
  return <Badge>No data</Badge>;
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error" | "sim" | "ok"; children: ReactNode }) {
  const s = { info: "bg-sky-50 text-sky-900 border-sky-200", warn: "bg-amber-50 text-amber-900 border-amber-200",
    error: "bg-red-50 text-red-800 border-red-200", sim: "bg-violet-50 text-violet-900 border-violet-200", ok: "bg-emerald-50 text-emerald-900 border-emerald-200" }[tone];
  return <div className={`rounded-xl border px-4 py-2.5 text-sm ${s}`}>{children}</div>;
}

export const ErrorBox = ({ error }: { error?: string | null }) => (error ? <Notice tone="error">{error}</Notice> : null);

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white/60 px-6 py-12 text-center">
      <svg width="40" height="40" viewBox="0 0 24 24" className="mb-3 text-slate-300" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="M3 15c3-3 6-3 9 0s6 3 9 0M3 9c3-3 6-3 9 0s6 3 9 0" strokeLinecap="round" /></svg>
      <div className="text-sm font-semibold text-slate-700">{title}</div>
      {children && <div className="mt-1 max-w-md text-sm text-slate-500">{children}</div>}
    </div>
  );
}

export const Spinner = () => <div className="flex justify-center p-10"><div className="h-7 w-7 animate-spin rounded-full border-2 border-teal-500 border-t-transparent" /></div>;

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[1000] flex items-start justify-center overflow-y-auto bg-ocean-950/50 p-4 pt-[6vh] backdrop-blur-[2px]" onMouseDown={onClose}>
      <div className={`card w-full ${wide ? "max-w-3xl" : "max-w-lg"}`} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <h3 className="font-semibold text-ocean-900">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Close">✕</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="inline-flex rounded-xl bg-slate-100 p-1">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${value === t.id ? "bg-white text-ocean-900 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Table<T>({ rows, cols, empty = "No records", onRow, rowKey }: {
  rows: T[]; cols: { h: string; c: (r: T) => ReactNode; className?: string }[]; empty?: string; onRow?: (r: T) => void; rowKey: (r: T) => string;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full">
        <thead className="border-b border-slate-100 bg-slate-50/70"><tr>{cols.map((c) => <th key={c.h} className="th">{c.h}</th>)}</tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={cols.length} className="px-4 py-10 text-center text-sm text-slate-400">{empty}</td></tr>}
          {rows.map((r) => (
            <tr key={rowKey(r)} onClick={onRow ? () => onRow(r) : undefined} className={`border-b border-slate-50 last:border-0 ${onRow ? "cursor-pointer hover:bg-teal-50/40" : ""}`}>
              {cols.map((c) => <td key={c.h} className={`td ${c.className ?? ""}`}>{c.c(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AuthImage({ path, alt, className }: { path: string; alt: string; className?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    mediaUrl(path).then((u) => { url = u; setSrc(u); }).catch(() => setErr(true));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [path]);
  if (err) return <div className={`flex items-center justify-center bg-slate-100 text-xs text-slate-400 ${className}`}>Unavailable</div>;
  return src ? <img src={src} alt={alt} className={className} /> : <div className={`animate-pulse bg-slate-100 ${className}`} />;
}

/* ---------- generic form ---------- */
export type Field = {
  name: string; label: string; type?: "text" | "number" | "date" | "datetime-local" | "select" | "textarea" | "checkbox" | "email" | "password" | "tel";
  options?: { value: string; label: string }[]; required?: boolean; placeholder?: string; step?: string; full?: boolean; help?: string;
};
export function FormFields({ fields, values, set }: { fields: Field[]; values: Record<string, unknown>; set: (k: string, v: unknown) => void }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {fields.map((f) => (
        <label key={f.name} className={f.full || f.type === "textarea" ? "sm:col-span-2" : ""}>
          {f.type !== "checkbox" && <span className="label">{f.label}{f.required && <span className="text-red-500"> *</span>}</span>}
          {f.type === "select" ? (
            <select className="input" required={f.required} value={String(values[f.name] ?? "")} onChange={(e) => set(f.name, e.target.value)}>
              <option value="">Select…</option>
              {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          ) : f.type === "textarea" ? (
            <textarea className="input" rows={3} required={f.required} placeholder={f.placeholder} value={String(values[f.name] ?? "")} onChange={(e) => set(f.name, e.target.value)} />
          ) : f.type === "checkbox" ? (
            <span className="flex items-center gap-2 pt-5 text-sm"><input type="checkbox" checked={!!values[f.name]} onChange={(e) => set(f.name, e.target.checked)} className="h-4 w-4 accent-teal-500" />{f.label}</span>
          ) : (
            <input className="input" type={f.type || "text"} step={f.step} required={f.required} placeholder={f.placeholder}
              value={values[f.name] === null || values[f.name] === undefined ? "" : String(values[f.name])}
              onChange={(e) => set(f.name, f.type === "number" ? (e.target.value === "" ? null : Number(e.target.value)) : e.target.value)} />
          )}
          {f.help && <span className="mt-1 block text-[11px] text-slate-400">{f.help}</span>}
        </label>
      ))}
    </div>
  );
}

export function FormModal({ open, onClose, title, fields, initial, onSubmit, submitLabel = "Save", extra }: {
  open: boolean; onClose: () => void; title: string; fields: Field[]; initial: object;
  onSubmit: (v: Record<string, unknown>) => Promise<void>; submitLabel?: string; extra?: ReactNode;
}) {
  const [v, setV] = useState<Record<string, unknown>>(initial as Record<string, unknown>);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { setV(initial as Record<string, unknown>); setErr(null); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal open={open} onClose={onClose} title={title} wide={fields.length > 8}>
      <form onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setErr(null);
        try { await onSubmit(v); onClose(); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
      }} className="space-y-4">
        <FormFields fields={fields} values={v} set={(k, val) => setV((p) => ({ ...p, [k]: val }))} />
        {extra}
        <ErrorBox error={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}

export function Select({ value, onChange, options, className = "", placeholder }: {
  value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; className?: string; placeholder?: string;
}) {
  return (
    <select className={`input w-auto ${className}`} value={value} onChange={(e) => onChange(e.target.value)}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}
