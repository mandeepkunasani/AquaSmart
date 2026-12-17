import { Link } from "react-router-dom";
import { MiniArea } from "./charts";
import { Badge, Freshness, RiskBadge, SourceBadge } from "./ui";
import { useApi } from "../lib/hooks";
import { RISK_COLOR, num } from "../lib/format";
import type { Live, Reading } from "../lib/types";

const KEY = [["dissolved_oxygen", "DO", "mg/L"], ["temperature", "Temp", "°C"], ["ph", "pH", ""], ["ammonia", "NH₃", "mg/L"]] as const;

export default function TankCard({ live, linkBase = "/tanks" }: { live: Live; linkBase?: string }) {
  const { data } = useApi<{ points: Reading[] }>(`/api/tanks/${live.tank.id}/readings?range=6h`, 60000);
  const r = live.reading;
  const stale = live.freshness.state !== "live";
  const statusOf = (p: string) => live.parameters.find((x) => x.parameter === p)?.status;
  return (
    <Link to={`${linkBase}/${live.tank.id}`} className="card group block overflow-hidden transition hover:-translate-y-0.5 hover:shadow-lg">
      <div className="h-1" style={{ background: RISK_COLOR[live.risk_level] ?? "#94a3b8" }} />
      <div className="p-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{live.tank.farm_code} · {live.tank.group}</div>
            <div className="font-semibold text-ocean-900 group-hover:text-teal-500">{live.tank.code}</div>
            <div className="text-xs text-slate-500">{live.tank.species}</div>
          </div>
          <div className="flex flex-col items-end gap-1"><RiskBadge level={live.risk_level} /><Freshness f={live.freshness} /></div>
        </div>
        <div className={`mt-3 grid grid-cols-4 gap-2 ${stale ? "opacity-50" : ""}`}>
          {KEY.map(([k, l, u]) => {
            const s = statusOf(k);
            const tone = s === "Critical" ? "text-red-600" : s === "High_Risk" ? "text-orange-600" : s === "Warning" ? "text-amber-600" : "text-ocean-900";
            return (
              <div key={k} className="rounded-xl bg-slate-50 px-2 py-1.5">
                <div className="text-[10px] text-slate-500">{l}</div>
                <div className={`text-sm font-semibold tabular-nums ${tone}`}>{num(r?.[k as keyof Reading] as number | null, k === "ammonia" ? 2 : 1)}<span className="ml-0.5 text-[10px] font-normal text-slate-400">{u}</span></div>
              </div>
            );
          })}
        </div>
        {stale && <div className="mt-2 rounded-lg bg-red-50 px-2 py-1 text-[11px] text-red-700">{live.freshness.message}</div>}
        <div className="mt-2 -mx-1">{data && <MiniArea data={data.points as never} k="dissolved_oxygen" color={RISK_COLOR[live.risk_level] ?? "#20a39e"} />}</div>
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <SourceBadge source={live.data_source} />
          {live.aerators.map((a) => (
            <Badge key={a.id} className={a.fault ? "bg-red-100 text-red-700" : a.state === "on" ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-600"}>
              {a.code} {a.fault ? "FAULT" : a.state.toUpperCase()}
            </Badge>
          ))}
          {live.prediction?.do_60 != null && <Badge className="bg-sky-50 text-sky-800">DO in 60 min ≈ {num(live.prediction.do_60, 1)}</Badge>}
        </div>
      </div>
    </Link>
  );
}
