export const PARAM_LABEL: Record<string, string> = {
  dissolved_oxygen: "Dissolved oxygen", ph: "pH", temperature: "Temperature", turbidity: "Turbidity", salinity: "Salinity",
  ammonia: "Ammonia (TAN)", nitrite: "Nitrite", water_level: "Water level", orp: "ORP",
};
export const PARAM_UNIT: Record<string, string> = {
  dissolved_oxygen: "mg/L", ph: "", temperature: "°C", turbidity: "NTU", salinity: "ppt", ammonia: "mg/L", nitrite: "mg/L",
  water_level: "cm", orp: "mV",
};
export const PARAMS = Object.keys(PARAM_LABEL);

const tz = "Asia/Kolkata";
export const fmtDateTime = (s?: string | null) =>
  s ? new Date(s).toLocaleString("en-IN", { timeZone: tz, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
export const fmtDate = (s?: string | null) =>
  s ? new Date(s).toLocaleDateString("en-IN", { timeZone: tz, day: "2-digit", month: "short", year: "numeric" }) : "—";
export const fmtTime = (s: string) => new Date(s).toLocaleTimeString("en-IN", { timeZone: tz, hour: "2-digit", minute: "2-digit" });
export const fmtAxis = (s: string, long: boolean) =>
  long ? new Date(s).toLocaleDateString("en-IN", { timeZone: tz, day: "2-digit", month: "short" }) + " " + fmtTime(s) : fmtTime(s);
export const num = (v: number | null | undefined, d = 2) => (v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toFixed(d));
export const pretty = (s?: string | null) => (s ? s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : "—");
export const ago = (s?: string | null) => {
  if (!s) return "never";
  const sec = (Date.now() - new Date(s).getTime()) / 1000;
  if (sec < 60) return `${Math.max(0, Math.round(sec))}s ago`;
  if (sec < 3600) return `${Math.round(sec / 60)} min ago`;
  if (sec < 86400) return `${Math.round(sec / 3600)} h ago`;
  return `${Math.round(sec / 86400)} d ago`;
};
export const RISK_STYLE: Record<string, string> = {
  Normal: "bg-emerald-100 text-emerald-800 ring-emerald-200", Warning: "bg-amber-100 text-amber-800 ring-amber-200",
  High_Risk: "bg-orange-100 text-orange-800 ring-orange-200", Critical: "bg-red-100 text-red-700 ring-red-200",
};
export const RISK_COLOR: Record<string, string> = { Normal: "#059669", Warning: "#d97706", High_Risk: "#ea580c", Critical: "#dc2626" };
export const SEV_STYLE: Record<string, string> = {
  info: "bg-sky-100 text-sky-800", warning: "bg-amber-100 text-amber-800", high: "bg-orange-100 text-orange-800", critical: "bg-red-100 text-red-700",
};
