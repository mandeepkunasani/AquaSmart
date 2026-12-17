import { useCallback, useEffect, useRef, useState } from "react";
import { get } from "./api";

/** GET with optional polling. Keeps the last good data while refreshing. */
export function useApi<T>(path: string | null, pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path);
  const alive = useRef(true);
  const load = useCallback(async () => {
    if (!path) return;
    try { const d = await get<T>(path); if (alive.current) { setData(d); setError(null); } }
    catch (e) { if (alive.current) setError((e as Error).message); }
    finally { if (alive.current) setLoading(false); }
  }, [path]);
  useEffect(() => {
    alive.current = true; setLoading(!!path); void load();
    if (!pollMs || !path) return () => { alive.current = false; };
    const id = setInterval(() => { if (!document.hidden) void load(); }, pollMs);
    return () => { alive.current = false; clearInterval(id); };
  }, [load, pollMs, path]);
  return { data, error, loading, reload: load, setData };
}

export function useAsync() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <R,>(fn: () => Promise<R>): Promise<R | undefined> => {
    setBusy(true); setError(null);
    try { return await fn(); } catch (e) { setError((e as Error).message); return undefined; } finally { setBusy(false); }
  }, []);
  return { busy, error, setError, run };
}
