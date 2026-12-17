import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ErrorBox, Notice } from "../components/ui";
import { post } from "../lib/api";
import { homeFor, useAuth } from "../lib/auth";

function Shell({ children, title, subtitle }: { children: ReactNode; title: string; subtitle: string }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-ocean-950 via-ocean-900 to-ocean-700 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <svg className="absolute -bottom-10 left-0 w-[140%] opacity-20" viewBox="0 0 800 200"><path d="M0 120c80-40 160-40 240 0s160 40 240 0 160-40 240 0 80 20 80 20v80H0z" fill="#3bbfb9" /><path d="M0 150c80-40 160-40 240 0s160 40 240 0 160-40 240 0 80 20 80 20v50H0z" fill="#fff" opacity=".5" /></svg>
        <div className="flex items-center gap-3"><img src="/favicon.svg" className="h-10 w-10" alt="" /><span className="text-xl font-semibold">AquaSmart</span></div>
        <div className="relative max-w-md">
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-teal-400">Intelligent Aquaculture Ecosystem</div>
          <h1 className="mt-3 text-4xl font-semibold leading-tight">Every pond, sensor and aerator — in one place.</h1>
          <p className="mt-4 text-slate-300">Live water quality, dissolved-oxygen forecasting, automatic aeration with local fail-safes, CCTV, alerts and the services your farm depends on.</p>
          <div className="mt-8 grid grid-cols-3 gap-3 text-sm">
            {[["IoT", "ESP32 sensors & MQTT"], ["AI/ML", "DO forecast & risk"], ["Safety", "Local aerator control"]].map(([a, b]) => (
              <div key={a} className="rounded-xl bg-white/5 p-3 ring-1 ring-white/10"><div className="font-semibold text-teal-400">{a}</div><div className="text-xs text-slate-300">{b}</div></div>
            ))}
          </div>
        </div>
        <div className="relative text-xs text-slate-400">Fish & shrimp farming · Farmers · Technicians · Administrators</div>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <div className="mb-6 flex items-center gap-2 lg:hidden"><img src="/favicon.svg" className="h-8 w-8" alt="" /><span className="text-lg font-semibold text-ocean-900">AquaSmart</span></div>
          <h2 className="text-2xl font-semibold text-ocean-900">{title}</h2>
          <p className="mb-6 mt-1 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}

export function Login() {
  const { login, user } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to={homeFor(user.role)} replace />;
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const u = await login(email, pw); nav(homeFor(u.role)); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <Shell title="Sign in" subtitle="Welcome back. Sign in to manage your farms.">
      <form onSubmit={submit} className="space-y-4">
        <label className="block"><span className="label">Email</span><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
        <label className="block"><span className="label">Password</span><input className="input" type="password" required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" /></label>
        <ErrorBox error={err} />
        <button className="btn-primary w-full py-2.5" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      <div className="mt-4 flex justify-between text-sm">
        <Link to="/forgot-password" className="text-teal-500 hover:underline">Forgot password?</Link>
        <Link to="/register" className="text-teal-500 hover:underline">Create a farmer account</Link>
      </div>
      <div className="mt-8"><Notice tone="sim"><b>Demo accounts</b> (demo mode only): admin@ / farmer@ / farmer2@ / technician@aquasmart.example — passwords Admin@12345, Farmer@12345, Tech@12345.</Notice></div>
    </Shell>
  );
}

const FIELDS: [string, string, string, string?][] = [
  ["full_name", "Full name", "text"], ["email", "Email", "email"], ["mobile", "Mobile number", "tel", "10–15 digits"], ["password", "Password", "password", "Min 8 characters with letters and numbers"],
  ["state", "State", "text"], ["district", "District", "text"], ["village", "Village", "text"], ["farm_name", "Farm name", "text"],
];

export function Register() {
  const { register, user } = useAuth();
  const nav = useNavigate();
  const [v, setV] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to={homeFor(user.role)} replace />;
  return (
    <Shell title="Create your farmer account" subtitle="Your first farm is created automatically. You can add more farms and tanks later.">
      <form className="grid grid-cols-2 gap-3" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setErr(null);
        try { await register(v); nav("/farms"); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
      }}>
        {FIELDS.map(([k, l, t, h]) => (
          <label key={k} className={k === "full_name" || k === "email" || k === "farm_name" ? "col-span-2" : ""}>
            <span className="label">{l}</span>
            <input className="input" type={t} required value={v[k] ?? ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            {h && <span className="mt-1 block text-[11px] text-slate-400">{h}</span>}
          </label>
        ))}
        <div className="col-span-2"><ErrorBox error={err} /></div>
        <button className="btn-primary col-span-2 py-2.5" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
      </form>
      <p className="mt-4 text-sm">Already registered? <Link to="/login" className="text-teal-500 hover:underline">Sign in</Link></p>
    </Shell>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <Shell title="Reset your password" subtitle="We'll email a reset link valid for 30 minutes.">
      <form className="space-y-4" onSubmit={async (e) => { e.preventDefault(); const r = await post<{ message: string }>("/api/auth/forgot-password", { email }); setMsg(r.message); }}>
        <input className="input" type="email" required placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        {msg && <Notice tone="ok">{msg}</Notice>}
        <button className="btn-primary w-full">Send reset link</button>
      </form>
      <p className="mt-4 text-sm"><Link to="/login" className="text-teal-500 hover:underline">Back to sign in</Link></p>
    </Shell>
  );
}

export function Reset() {
  const [sp] = useSearchParams();
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  return (
    <Shell title="Choose a new password" subtitle="Use at least 8 characters with letters and numbers.">
      {done ? <Notice tone="ok">Password updated. <Link to="/login" className="underline">Sign in</Link></Notice> : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          try { await post("/api/auth/reset-password", { token: sp.get("token"), new_password: pw }); setDone(true); } catch (x) { setErr((x as Error).message); }
        }}>
          <input className="input" type="password" required value={pw} onChange={(e) => setPw(e.target.value)} />
          <ErrorBox error={err} />
          <button className="btn-primary w-full">Update password</button>
        </form>
      )}
    </Shell>
  );
}
