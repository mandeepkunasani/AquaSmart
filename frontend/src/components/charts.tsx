import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtAxis, fmtDateTime } from "../lib/format";

const SERIES_COLORS = ["#0b4f6c", "#20a39e", "#d97706", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#475569"];
export { SERIES_COLORS };

type Pt = Record<string, number | string | null>;

export function TimeChart({ data, lines, height = 260, longRange = false, thresholds, unit, area }: {
  data: Pt[]; lines: { key: string; label: string; color?: string; dashed?: boolean }[]; height?: number; longRange?: boolean;
  thresholds?: { y: number; label: string; color: string }[]; unit?: string; area?: { y1: number; y2: number; color: string }[];
}) {
  if (!data.length) return <div className="flex h-40 items-center justify-center text-sm text-slate-400">No readings in this period</div>;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#eef2f6" vertical={false} />
        <XAxis dataKey="ts" tickFormatter={(v) => fmtAxis(String(v), longRange)} tick={{ fontSize: 11, fill: "#64748b" }} minTickGap={40} axisLine={false} tickLine={false} />
        <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} width={44} domain={["auto", "auto"]} />
        {area?.map((a, i) => <ReferenceArea key={i} y1={a.y1} y2={a.y2} fill={a.color} fillOpacity={0.07} ifOverflow="extendDomain" />)}
        {thresholds?.map((t) => <ReferenceLine key={t.label} y={t.y} stroke={t.color} strokeDasharray="4 4" label={{ value: t.label, fontSize: 10, fill: t.color, position: "insideTopRight" }} />)}
        <Tooltip labelFormatter={(v) => fmtDateTime(String(v))} formatter={(v: number, n) => [v === null || v === undefined ? "—" : `${Number(v).toFixed(2)} ${unit ?? ""}`, n]}
          contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
        {lines.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />}
        {lines.map((l, i) => (
          <Line key={l.key} type="monotone" dataKey={l.key} name={l.label} stroke={l.color ?? SERIES_COLORS[i % 8]} strokeWidth={2}
            dot={false} connectNulls={false} strokeDasharray={l.dashed ? "5 4" : undefined} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function MiniArea({ data, k, color = "#20a39e", height = 48 }: { data: Pt[]; k: string; color?: string; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
        <defs><linearGradient id={`g-${k}-${color}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={color} stopOpacity={0.3} /><stop offset="100%" stopColor={color} stopOpacity={0} /></linearGradient></defs>
        <YAxis hide domain={["auto", "auto"]} />
        <Area type="monotone" dataKey={k} stroke={color} strokeWidth={1.6} fill={`url(#g-${k}-${color})`} isAnimationActive={false} connectNulls />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function Bars({ data, x, bars, height = 240, xFormat }: { data: Pt[]; x: string; bars: { key: string; label: string; color?: string }[]; height?: number; xFormat?: (v: string) => string }) {
  if (!data.length) return <div className="flex h-40 items-center justify-center text-sm text-slate-400">No data</div>;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#eef2f6" vertical={false} />
        <XAxis dataKey={x} tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} tickFormatter={xFormat} />
        <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
        <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} cursor={{ fill: "#f1f5f9" }} />
        {bars.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
        {bars.map((b, i) => <Bar key={b.key} dataKey={b.key} name={b.label} fill={b.color ?? SERIES_COLORS[i]} radius={[6, 6, 0, 0]} maxBarSize={36} isAnimationActive={false} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}
