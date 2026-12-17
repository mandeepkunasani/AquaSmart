import { Link } from "react-router-dom";
import TankCard from "../components/TankCard";
import { Badge, Card, Empty, ErrorBox, Notice, PageHeader, SevBadge, Spinner, Stat } from "../components/ui";
import { useAuth } from "../lib/auth";
import { ago, num } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Alert, Live, ModelStatus, Prediction } from "../lib/types";

type Dash = {
  totals: Record<string, number>; tanks: Live[]; alerts: Alert[]; predictions: (Prediction & { tank_code: string })[];
  model_status: ModelStatus; any_simulated: boolean;
};

export default function Dashboard() {
  const { user } = useAuth();
  const { data, error, loading } = useApi<Dash>("/api/dashboard", 15000);
  if (loading && !data) return <Spinner />;
  if (!data) return <ErrorBox error={error} />;
  const t = data.totals;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Farmer dashboard" title={`Welcome, ${user?.full_name.split(" ")[0]}`}
        subtitle="Live status of every pond and tank, refreshed automatically."
        actions={<><Link to="/assistant" className="btn-ghost">Ask the assistant</Link><Link to="/tanks" className="btn-primary">Manage tanks</Link></>} />
      {data.any_simulated && <Notice tone="sim"><b>Demo mode:</b> tanks marked SIMULATED show generated data, not hardware measurements.</Notice>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Stat label="Farms" value={t.farms} hint={`${t.acreage} acres`} />
        <Stat label="Tanks" value={t.tanks} />
        <Stat label="Healthy" value={t.healthy_tanks} tone="text-emerald-600" />
        <Stat label="Warning" value={t.warning_tanks} tone="text-amber-600" />
        <Stat label="Critical / High" value={t.critical_tanks + t.high_risk_tanks} tone="text-red-600" />
        <Stat label="Devices online" value={`${t.devices_online}`} hint={`${t.devices_offline} offline`} />
        <Stat label="Aerators ON" value={`${t.aerators_active}/${t.aerators_total}`} />
        <Stat label="Cameras online" value={`${t.cameras_online}/${t.cameras_total}`} />
      </div>
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div>
          <h2 className="mb-3 text-sm font-semibold text-ocean-900">Ponds and tanks</h2>
          {data.tanks.length === 0 ? <Empty title="No tanks yet">Add a farm and register your first pond or tank to start monitoring.</Empty> : (
            <div className="grid gap-4 md:grid-cols-2">{data.tanks.map((l) => <TankCard key={l.tank.id} live={l} />)}</div>
          )}
        </div>
        <div className="space-y-6">
          <Card title="Recent alerts" actions={<Link to="/alerts" className="text-xs text-teal-500 hover:underline">View all</Link>} pad={false}>
            {data.alerts.length === 0 ? <div className="px-5 py-8 text-center text-sm text-slate-400">No open alerts</div> : (
              <ul className="divide-y divide-slate-100">
                {data.alerts.map((a) => (
                  <li key={a.id} className="px-5 py-3">
                    <div className="flex items-center justify-between gap-2"><SevBadge s={a.severity} /><span className="text-[11px] text-slate-400">{ago(a.updated_at)}</span></div>
                    <div className="mt-1 text-sm font-medium">{a.title}</div>
                    <div className="line-clamp-2 text-xs text-slate-500">{a.message}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="AI predictions" actions={<Link to="/ai" className="text-xs text-teal-500 hover:underline">Details</Link>}>
            {!data.model_status.do_forecast.available ? <Notice tone="warn">No DO forecast model is deployed — predictions are unavailable.</Notice> :
              data.predictions.length === 0 ? <div className="text-sm text-slate-400">Waiting for enough recent readings.</div> : (
              <div className="space-y-3">
                {data.predictions.map((p) => (
                  <div key={p.id} className="rounded-xl bg-slate-50 p-3">
                    <div className="flex items-center justify-between"><span className="text-sm font-semibold">{p.tank_code}</span>{p.risk_level && <Badge>{p.risk_level} · {Math.round((p.risk_confidence ?? 0) * 100)}%</Badge>}</div>
                    <div className="mt-2 grid grid-cols-3 gap-2 text-center text-xs">
                      {([["15 min", p.do_15], ["30 min", p.do_30], ["60 min", p.do_60]] as const).map(([l, v]) => (
                        <div key={l}><div className="text-slate-500">{l}</div><div className="text-base font-semibold text-ocean-900">{num(v, 2)}</div><div className="text-[10px] text-slate-400">mg/L</div></div>
                      ))}
                    </div>
                  </div>
                ))}
                <p className="text-[11px] text-slate-400">{data.model_status.do_forecast.caveat}</p>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
