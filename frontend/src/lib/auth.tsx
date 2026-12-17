import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { get, post, setUnauthorizedHandler, tokenStore } from "./api";

export type Role = "farmer" | "technician" | "super_admin";
export interface User {
  id: string; full_name: string; email: string; mobile: string; role: Role; state: string; district: string; village: string;
  avatar_path: string | null; is_active: boolean; share_location_with_services: boolean; notify_email: boolean; notify_sms: boolean;
  created_at: string;
}
interface AuthCtx {
  user: User | null; loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (data: Record<string, string>) => Promise<User>;
  logout: () => void; refresh: () => Promise<void>; setUser: (u: User) => void;
}
const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const logout = useCallback(() => {
    if (tokenStore.get()) post("/api/auth/logout").catch(() => {});
    tokenStore.clear(); setUser(null);
  }, []);
  const refresh = useCallback(async () => {
    if (!tokenStore.get()) { setLoading(false); return; }
    try { setUser(await get<User>("/api/auth/me")); } catch { tokenStore.clear(); setUser(null); } finally { setLoading(false); }
  }, []);
  useEffect(() => { setUnauthorizedHandler(() => { tokenStore.clear(); setUser(null); }); void refresh(); }, [refresh]);
  const login = async (email: string, password: string) => {
    const r = await post<{ access_token: string; user: User }>("/api/auth/login", { email, password });
    tokenStore.set(r.access_token); setUser(r.user); return r.user;
  };
  const register = async (data: Record<string, string>) => {
    const r = await post<{ access_token: string; user: User }>("/api/auth/register", data);
    tokenStore.set(r.access_token); setUser(r.user); return r.user;
  };
  return <Ctx.Provider value={{ user, loading, login, register, logout, refresh, setUser }}>{children}</Ctx.Provider>;
}

export const homeFor = (role: Role) => (role === "super_admin" ? "/admin" : role === "technician" ? "/tech/requests" : "/dashboard");
