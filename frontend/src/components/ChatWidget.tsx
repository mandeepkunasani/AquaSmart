import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

/** One answer in the bot's built-in knowledge base. `k` holds keywords or short phrases. */
export type KBEntry = { k: string[]; a: string; link?: { to: string; label: string } };
type Msg = { from: "bot" | "me"; text: string; link?: KBEntry["link"]; chips?: string[] };
export type Theme = { accent: string; accentText: string; soft: string; ring: string; header: string };

const STOP = new Set("a an the is are am was were be to of in on for and or how what where when who why which can i you we my me do does did it this that with about tell please show give get your our there any".split(" "));
const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9\u0C00-\u0C7F ]+/g, " ").replace(/\s+/g, " ").trim();
const stem = (w: string) => w.replace(/(ings|ing|ies|es|ed|s)$/, "") || w;
const words = (s: string) => norm(s).split(" ").filter((w) => w && !STOP.has(w)).map(stem);

/** Scores every entry against the question; phrases weigh more than single words. */
export function answer(q: string, kb: KBEntry[]): { best?: KBEntry; score: number; related: KBEntry[] } {
  const nq = ` ${norm(q)} `, qw = new Set(words(q));
  const scored = kb.map((e) => {
    let s = 0;
    for (const key of e.k) {
      const nk = norm(key);
      if (nk.includes(" ")) { if (nq.includes(` ${nk} `)) s += 4; else { const kw = words(nk); const hit = kw.filter((w) => qw.has(w)).length; if (kw.length && hit === kw.length) s += 3; else s += hit; } }
      else if (qw.has(stem(nk))) s += 2;
    }
    return { e, s };
  }).sort((x, y) => y.s - x.s);
  const top = scored[0];
  return { best: top && top.s >= 2 ? top.e : undefined, score: top?.s ?? 0, related: scored.slice(1, 3).filter((x) => x.s >= 2).map((x) => x.e) };
}

export default function ChatWidget({ name, tagline, welcome, suggestions, kb, theme, credit, fallback, fallbackFirst }: {
  name: string; tagline: string; welcome: string; suggestions: string[]; kb: KBEntry[]; theme: Theme; credit?: string;
  /** Optional live answer source (e.g. an API) used when the knowledge base has no good match. */
  fallback?: (q: string) => Promise<string | null>;
  /** Ask the fallback before the knowledge base (for cheap lookups that return null when they don't apply). */
  fallbackFirst?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([{ from: "bot", text: welcome, chips: suggestions }]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: "smooth" }); }, [msgs, open]);

  const ask = async (q: string) => {
    q = q.trim(); if (!q || busy) return;
    setMsgs((m) => [...m, { from: "me", text: q }]); setInput(""); setBusy(true);
    const r = answer(q, kb);
    let reply: Msg;
    let first: string | null = null;
    if (fallback && fallbackFirst) { try { first = await fallback(q); } catch { first = null; } }
    if (first) reply = { from: "bot", text: first };
    else if (r.best && r.score >= 3) reply = { from: "bot", text: r.best.a, link: r.best.link, chips: r.related.map((e) => e.k[0]) };
    else {
      let live: string | null = null;
      if (fallback && !fallbackFirst) { try { live = await fallback(q); } catch { live = null; } }
      if (live) reply = { from: "bot", text: live };
      else if (r.best) reply = { from: "bot", text: r.best.a, link: r.best.link, chips: r.related.map((e) => e.k[0]) };
      else reply = { from: "bot", text: "I'm not sure about that one yet. Here are things I can help with:", chips: suggestions };
    }
    await new Promise((res) => setTimeout(res, 350));
    setMsgs((m) => [...m, reply]); setBusy(false);
  };

  return (
    <div className="fixed bottom-5 right-5 z-[1000] print:hidden">
      {open && (
        <div role="dialog" aria-label={`${name} chat`} className="mb-3 flex h-[min(560px,calc(100vh-120px))] w-[min(380px,calc(100vw-40px))] flex-col overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-black/10">
          <div className={`${theme.header} flex items-center gap-3 px-4 py-3 text-white`}>
            <div className="grid h-9 w-9 place-items-center rounded-full bg-white/15 text-lg">✦</div>
            <div className="flex-1"><div className="text-sm font-semibold">{name}</div><div className="text-[11px] opacity-80">{tagline}</div></div>
            <button onClick={() => setOpen(false)} className="rounded-lg p-1.5 hover:bg-white/15" aria-label="Close chat">✕</button>
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-4">
            {msgs.map((m, i) => (
              <div key={i} className={`flex ${m.from === "me" ? "justify-end" : ""}`}>
                <div className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${m.from === "me" ? `${theme.accent} ${theme.accentText} rounded-br-md` : "rounded-bl-md bg-white text-slate-800 ring-1 ring-slate-200"}`}>
                  <div className="whitespace-pre-line">{m.text}</div>
                  {m.link && (m.link.to.includes("#")
                    ? <a href={m.link.to} onClick={() => setOpen(false)} className={`mt-2 inline-block rounded-full px-3 py-1 text-xs font-medium ${theme.soft}`}>{m.link.label} →</a>
                    : <Link to={m.link.to} onClick={() => setOpen(false)} className={`mt-2 inline-block rounded-full px-3 py-1 text-xs font-medium ${theme.soft}`}>{m.link.label} →</Link>)}
                  {m.chips && m.chips.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{m.chips.map((c) => (
                    <button key={c} onClick={() => ask(c)} className={`rounded-full bg-white px-2.5 py-1 text-xs text-slate-700 ring-1 ring-slate-200 ${theme.ring}`}>{c}</button>))}</div>}
                </div>
              </div>
            ))}
            {busy && <div className="flex gap-1 px-2 py-1"><span className="h-2 w-2 animate-bounce rounded-full bg-slate-400" /><span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:120ms]" /><span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:240ms]" /></div>}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); ask(input); }} className="flex items-center gap-2 border-t border-slate-200 bg-white p-3">
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask me anything…" aria-label="Your question"
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 outline-none focus:border-slate-400" />
            <button disabled={busy || !input.trim()} className={`${theme.accent} ${theme.accentText} rounded-xl px-3.5 py-2 text-sm font-medium disabled:opacity-40`}>Send</button>
          </form>
          {credit && <div className="bg-white pb-2 text-center text-[10px] text-slate-400">{credit}</div>}
        </div>
      )}
      <button onClick={() => setOpen(!open)} aria-label={open ? "Close chat" : `Chat with ${name}`}
        className={`${theme.header} ml-auto grid h-14 w-14 place-items-center rounded-full text-2xl text-white shadow-xl transition hover:scale-105`}>
        {open ? "✕" : "💬"}
      </button>
    </div>
  );
}
