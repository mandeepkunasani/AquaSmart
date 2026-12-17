import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { post } from "../lib/api";
import { useAuth, type Role } from "../lib/auth";
import { ago } from "../lib/format";
import { useApi } from "../lib/hooks";

type Item = { to: string; label: string; icon: keyof typeof ICONS };
type Group = { title: string; items: Item[] };

const ICONS = {
  home: "M3 11l9-8 9 8M5 10v10h14V10", chat: "M4 5h16v11H8l-4 4z", farm: "M3 20h18M5 20V9l7-5 7 5v11M9 20v-6h6v6",
  tank: "M4 7c0-2 16-2 16 0v10c0 2-16 2-16 0zM4 7c0 2 16 2 16 0", drop: "M12 3c4 5 6 8 6 11a6 6 0 01-12 0c0-3 2-6 6-11z",
  o2: "M8 12a4 4 0 108 0 4 4 0 00-8 0M3 12h2M19 12h2", ai: "M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3M6 6h12v12H6z",
  fish: "M3 12c4-6 12-6 15 0-3 6-11 6-15 0zM18 12l3-3v6z", shrimp: "M5 15c0-6 6-9 12-7 2 1 2 4 0 5-3 1-5 3-5 6M9 9L5 5M12 8l-1-5",
  cam: "M3 8h4l2-3h6l2 3h4v11H3zM12 17a4 4 0 100-8 4 4 0 000 8z", fan: "M12 12m-2 0a2 2 0 104 0 2 2 0 10-4 0M12 10c0-5 6-6 6-2s-4 4-6 4M14 12c5 0 6 6 2 6s-4-4-4-6M10 12c-5 0-6-6-2-6s4 4 4 6",
  chip: "M7 7h10v10H7zM9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4", bell: "M6 16V11a6 6 0 1112 0v5l2 2H4zM10 20a2 2 0 004 0",
  feed: "M4 20h16M6 20l2-10h8l2 10M9 10V6a3 3 0 016 0v4", skull: "M12 3a8 8 0 00-5 14v3h10v-3a8 8 0 00-5-14zM9 12h.01M15 12h.01",
  report: "M6 3h9l4 4v14H6zM9 13h6M9 17h6M9 9h3", shop: "M4 9l2-5h12l2 5M4 9v11h16V9M4 9h16M9 20v-6h6v6",
  wrench: "M14 6a4 4 0 00-5 5l-6 6 3 3 6-6a4 4 0 005-5l-3 3-3-3z", flask: "M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3",
  pill: "M10 14l4-4M7 17a4 4 0 010-6l4-4a4 4 0 016 6l-4 4a4 4 0 01-6 0z", expert: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 4-6 8-6s8 2 8 6",
  support: "M4 12a8 8 0 0116 0v5h-4v-5h4M4 12v5h4v-5H4", lab: "M6 3h12M8 3v8l-4 8h16l-4-8V3", user: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 4-6 8-6s8 2 8 6",
  gear: "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-2-4-2 1-2-2V4h-4v2L9 7 7 6 5 10l2 1v2l-2 1 2 4 2-1 2 2v2h4v-2l2-1 2 1 2-4-2-1z",
  users: "M9 11a3 3 0 100-6 3 3 0 000 6zM17 11a3 3 0 100-6M3 20c0-3 3-5 6-5s6 2 6 5M15 15c3 0 6 2 6 5", map: "M9 4l-6 3v13l6-3 6 3 6-3V4l-6 3zM9 4v13M15 7v13",
  db: "M4 6c0-2 16-2 16 0v12c0 2-16 2-16 0zM4 6c0 2 16 2 16 0M4 12c0 2 16 2 16 0", brain: "M9 4a3 3 0 00-3 3 3 3 0 00-2 5 3 3 0 002 5 3 3 0 006 0V4zM15 4a3 3 0 013 3 3 3 0 012 5 3 3 0 01-2 5 3 3 0 01-6 0",
  rocket: "M5 19l3-1 8-8a6 6 0 00-6-6l-8 8-1 3zM14 6l4 4", list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  chart: "M4 20V10M10 20V4M16 20v-8M22 20H2", shield: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z", live: "M3 12h4l3-7 4 14 3-7h4",
};

const FARMER: Group[] = [
  { title: "Overview", items: [{ to: "/dashboard", label: "Dashboard", icon: "home" }, { to: "/assistant", label: "AI Assistant", icon: "chat" }] },
  { title: "Farm", items: [{ to: "/farms", label: "My Farms", icon: "farm" }, { to: "/tanks", label: "Pond and Tank Management", icon: "tank" }] },
  { title: "Monitoring", items: [{ to: "/water-quality", label: "Water Quality Monitoring", icon: "drop" }, { to: "/do", label: "DO Monitoring and Prediction", icon: "o2" },
    { to: "/ai", label: "AI Intelligence", icon: "ai" }, { to: "/alerts", label: "Alerts and Notifications", icon: "bell" }] },
  { title: "Health", items: [{ to: "/screening/fish", label: "Fish Health Screening", icon: "fish" }, { to: "/screening/shrimp", label: "Shrimp Health Screening", icon: "shrimp" }] },
  { title: "Underwater Intelligence", items: [{ to: "/underwater", label: "Video Upload and Inspections", icon: "fish" }, { to: "/rov", label: "ROV Management", icon: "chip" }] },
  { title: "Equipment", items: [{ to: "/aerators", label: "Aerator Management", icon: "fan" }, { to: "/cctv", label: "CCTV Monitoring", icon: "cam" },
    { to: "/cameras", label: "Camera Management", icon: "cam" }, { to: "/devices", label: "IoT Device Management", icon: "chip" }] },
  { title: "Operations", items: [{ to: "/feeding", label: "Feeding Management", icon: "feed" }, { to: "/mortality", label: "Mortality Records", icon: "skull" },
    { to: "/reports", label: "Reports and Analytics", icon: "report" }] },
  { title: "Services", items: [{ to: "/nearby/feed_shop", label: "Nearby Feed Shops", icon: "shop" }, { to: "/nearby/technician", label: "Nearby Technicians", icon: "wrench" },
    { to: "/nearby/laboratory", label: "Nearby Laboratories", icon: "flask" }, { to: "/nearby/input_shop", label: "Medicine and Input Centres", icon: "pill" },
    { to: "/nearby/expert", label: "Aquaculture Experts", icon: "expert" }, { to: "/technician-support", label: "Technician Support", icon: "support" },
    { to: "/lab-reports", label: "Laboratory Reports", icon: "lab" }] },
  { title: "Account", items: [{ to: "/profile", label: "My Profile", icon: "user" }, { to: "/settings", label: "Settings", icon: "gear" }] },
];
const ADMIN: Group[] = [
  { title: "Overview", items: [{ to: "/admin", label: "Admin Dashboard", icon: "home" }, { to: "/admin/analytics", label: "Platform Analytics", icon: "chart" }] },
  { title: "Users & farms", items: [{ to: "/admin/users", label: "User Management", icon: "users" }, { to: "/admin/farms", label: "Farm Management", icon: "farm" },
    { to: "/admin/tanks", label: "Tank Management", icon: "tank" }, { to: "/admin/map", label: "GPS Farm Map", icon: "map" }] },
  { title: "Devices", items: [{ to: "/admin/devices", label: "IoT Device Management", icon: "chip" }, { to: "/admin/sensors", label: "Sensor Management", icon: "drop" },
    { to: "/admin/aerators", label: "Aerator Management", icon: "fan" }, { to: "/admin/cameras", label: "CCTV and Camera Management", icon: "cam" }] },
  { title: "Monitoring", items: [{ to: "/admin/live", label: "Live Monitoring", icon: "live" }, { to: "/admin/water-quality", label: "Water Quality Analytics", icon: "o2" },
    { to: "/admin/alerts", label: "Alert Management", icon: "bell" }] },
  { title: "Underwater Intelligence", items: [{ to: "/underwater", label: "Video Inspections", icon: "fish" }, { to: "/rov", label: "ROV Management", icon: "chip" }] },
  { title: "Data & AI", items: [{ to: "/admin/datasets", label: "Dataset Management", icon: "db" }, { to: "/admin/models", label: "ML Model Registry", icon: "brain" },
    { to: "/admin/deployments", label: "Model Deployment", icon: "rocket" }, { to: "/admin/predictions", label: "Prediction Logs", icon: "list" }] },
  { title: "Services", items: [{ to: "/admin/providers/feed_shop", label: "Feed Shop Management", icon: "shop" }, { to: "/admin/providers/technician", label: "Technician Management", icon: "wrench" },
    { to: "/admin/providers/laboratory", label: "Laboratory Management", icon: "flask" }, { to: "/admin/providers/input_shop", label: "Supplier Management", icon: "pill" },
    { to: "/admin/service-requests", label: "Service Requests", icon: "support" }] },
  { title: "System", items: [{ to: "/admin/audit", label: "Audit Logs", icon: "shield" }, { to: "/admin/settings", label: "System Settings", icon: "gear" }] },
];
const TECH: Group[] = [
  { title: "Work", items: [{ to: "/tech/requests", label: "Assigned Service Requests", icon: "support" }, { to: "/tech/farms", label: "Assigned Farms", icon: "farm" },
    { to: "/tech/monitoring", label: "Authorized Pond Data", icon: "drop" }, { to: "/alerts", label: "Alerts and Notifications", icon: "bell" }] },
  { title: "Account", items: [{ to: "/profile", label: "My Profile", icon: "user" }] },
];
export const NAV: Record<Role, Group[]> = { farmer: FARMER, super_admin: ADMIN, technician: TECH };

function Icon({ name }: { name: keyof typeof ICONS }) {
  return <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={ICONS[name]} /></svg>;
}

type Notif = { id: string; title: string; body: string; link: string; severity: string; read: boolean; created_at: string };

function Bell() {
  const [open, setOpen] = useState(false);
  const { data, reload } = useApi<{ unread: number; items: Notif[] }>("/api/notifications", 20000);
  const nav = useNavigate();
  return (
    <div className="relative">
      <button onClick={() => setOpen(!open)} className="relative rounded-xl p-2 text-slate-600 hover:bg-slate-100" aria-label="Notifications">
        <Icon name="bell" />
        {!!data?.unread && <span className="absolute -right-0.5 -top-0.5 rounded-full bg-red-500 px-1.5 text-[10px] font-bold text-white">{data.unread > 99 ? "99+" : data.unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-[900] mt-2 w-[22rem] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <span className="text-sm font-semibold">Notifications</span>
            <button className="text-xs text-teal-500 hover:underline" onClick={async () => { await post("/api/notifications/read-all"); void reload(); }}>Mark all read</button>
          </div>
          <div className="max-h-96 overflow-y-auto">
            {!data?.items.length && <div className="px-4 py-8 text-center text-sm text-slate-400">No notifications</div>}
            {data?.items.map((n) => (
              <button key={n.id} onClick={async () => { await post(`/api/notifications/${n.id}/read`); setOpen(false); void reload(); if (n.link) nav(n.link); }}
                className={`block w-full border-b border-slate-50 px-4 py-2.5 text-left hover:bg-slate-50 ${n.read ? "opacity-60" : ""}`}>
                <div className="flex items-start gap-2">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.severity === "critical" ? "bg-red-500" : n.severity === "high" ? "bg-orange-500" : n.severity === "warning" ? "bg-amber-400" : "bg-sky-400"}`} />
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium">{n.title}</div>
                    {n.body && <div className="line-clamp-2 text-xs text-slate-500">{n.body}</div>}
                    <div className="mt-0.5 text-[10px] text-slate-400">{ago(n.created_at)}</div>
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const [mobile, setMobile] = useState(false);
  const loc = useLocation();
  useEffect(() => setMobile(false), [loc.pathname]);
  if (!user) return null;
  const groups = NAV[user.role];
  const roleLabel = { farmer: "Farmer", technician: "Technician", super_admin: "Super Administrator" }[user.role];
  return (
    <div className="flex min-h-screen">
      <aside className={`fixed inset-y-0 left-0 z-[800] w-72 transform bg-gradient-to-b from-ocean-950 via-ocean-900 to-ocean-800 text-slate-200 transition lg:translate-x-0 ${mobile ? "translate-x-0" : "-translate-x-full"}`}>
        <Link to="/" className="flex items-center gap-3 px-5 py-5">
          <img src="/favicon.svg" className="h-9 w-9" alt="" />
          <div>
            <div className="text-[17px] font-semibold tracking-tight text-white">AquaSmart</div>
            <div className="text-[10.5px] text-teal-400">Intelligent Aquaculture Ecosystem</div>
          </div>
        </Link>
        <nav className="h-[calc(100vh-150px)] overflow-y-auto px-3 pb-6">
          {groups.map((g) => (
            <div key={g.title} className="mt-4">
              <div className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400/70">{g.title}</div>
              {g.items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/admin"}
                  className={({ isActive }) => `flex items-center gap-2.5 rounded-xl px-3 py-2 text-[13px] transition ${isActive ? "bg-white/10 font-medium text-white shadow-inner ring-1 ring-white/10" : "text-slate-300 hover:bg-white/5 hover:text-white"}`}>
                  <span className="text-teal-400/90"><Icon name={i.icon} /></span>{i.label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="absolute bottom-0 w-full border-t border-white/10 px-5 py-3 text-[11px] text-slate-400">Signed in as <span className="text-slate-200">{roleLabel}</span></div>
      </aside>
      {mobile && <div className="fixed inset-0 z-[700] bg-black/40 lg:hidden" onClick={() => setMobile(false)} />}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-72">
        <header className="sticky top-0 z-[600] flex items-center justify-between gap-3 border-b border-slate-200/70 bg-white/85 px-4 py-2.5 backdrop-blur lg:px-8">
          <button className="rounded-lg p-2 lg:hidden" onClick={() => setMobile(true)} aria-label="Menu">☰</button>
          <div className="hidden text-xs text-slate-400 lg:block">AquaSmart — AI-Powered Intelligent Aquaculture Ecosystem</div>
          <div className="flex items-center gap-2">
            <Bell />
            <Link to="/profile" className="flex items-center gap-2 rounded-xl px-2 py-1 hover:bg-slate-100">
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-teal-100 text-sm font-semibold text-ocean-800">{user.full_name[0]}</div>
              <div className="hidden text-left sm:block">
                <div className="text-sm font-medium leading-tight">{user.full_name}</div>
                <div className="text-[11px] text-slate-500">{roleLabel}</div>
              </div>
            </Link>
            <button onClick={logout} className="btn-ghost py-1.5 text-xs">Log out</button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 lg:px-8"><Outlet /></main>
      </div>
    </div>
  );
}
