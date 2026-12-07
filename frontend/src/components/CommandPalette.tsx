import { useQuery } from "@tanstack/react-query";
import { CornerDownLeft, Search, Star } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import { useWatchlist } from "../queries";
import { useStore } from "../store";
import { cx, Kbd, Spinner } from "../ui";
import { useWatchToggle } from "./WatchStrip";

export default function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const aid = useStore((s) => s.accountId);
  const setSymbol = useStore((s) => s.setSymbol);
  const [q, setQ] = useState("");
  const [deb, setDeb] = useState("");
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const watch = useWatchlist();
  const { starred, toggle } = useWatchToggle();

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => input.current?.focus(), 0);
    }
  }, [open]);
  useEffect(() => {
    const t = setTimeout(() => setDeb(q.trim()), 120);
    return () => clearTimeout(t);
  }, [q]);

  const res = useQuery({
    queryKey: ["search", aid, deb],
    queryFn: () => api<{ results: { name: string; description: string }[] }>(`/${aid}/symbols/search?q=${encodeURIComponent(deb)}`),
    enabled: open && !!aid && deb.length > 0,
    staleTime: 60000,
  });
  const rows = deb ? (res.data?.results ?? []) : (watch.data?.symbols ?? []).map((name) => ({ name, description: "Watchlist" }));

  const pick = (name: string) => {
    setSymbol(name);
    onClose();
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, rows.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
    else if (e.key === "Enter" && rows[idx]) pick(rows[idx].name);
    else if (e.key === "Escape") onClose();
  };

  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center px-3 pt-[10vh]">
      <div className="absolute inset-0 bg-black/25 backdrop-blur-[1px] animate-in" onClick={onClose} />
      <div className="relative w-full max-w-xl overflow-hidden rounded-xl border border-line bg-panel shadow-xl animate-in">
        <div className="flex h-12 items-center gap-2.5 border-b border-line px-4">
          <Search className="size-4 text-muted" />
          <input
            ref={input}
            value={q}
            onChange={(e) => { setQ(e.target.value); setIdx(0); }}
            onKeyDown={onKey}
            placeholder="Search symbol: xau, btc, eurusd…"
            className="h-full flex-1 bg-transparent text-sm outline-none placeholder:text-faint"
          />
          {res.isFetching && <Spinner className="size-3.5" />}
          <Kbd>esc</Kbd>
        </div>
        <div className="max-h-[52vh] overflow-y-auto p-1.5">
          {deb && !res.isFetching && rows.length === 0 && <p className="py-8 text-center text-xs text-muted">No match for "{deb}"</p>}
          {rows.map((r, i) => (
            <div
              key={r.name}
              onMouseEnter={() => setIdx(i)}
              className={cx("group flex h-11 items-center gap-2 rounded-lg px-2", i === idx && "bg-hover")}
            >
              <button
                onClick={() => toggle(r.name)}
                title={starred(r.name) ? "Remove from watchlist" : "Add to watchlist"}
                className="grid size-7 place-items-center rounded-md hover:bg-raised"
              >
                <Star className={cx("size-3.5", starred(r.name) ? "fill-gold text-gold" : "text-faint")} />
              </button>
              <button onClick={() => pick(r.name)} className="flex min-w-0 flex-1 items-baseline gap-2 text-left">
                <span className="text-sm font-semibold">{r.name}</span>
                <span className="truncate text-xs text-muted">{r.description}</span>
              </button>
              <CornerDownLeft className={cx("mr-1 hidden size-3.5 text-faint md:block", i === idx ? "opacity-100" : "opacity-0")} />
            </div>
          ))}
        </div>
        <div className="flex items-center gap-3 border-t border-line px-4 py-2 text-xs text-faint">
          <span className="flex items-center gap-1"><Kbd>↑↓</Kbd> chuno</span>
          <span className="flex items-center gap-1"><Kbd>↵</Kbd> kholo</span>
          <span className="ml-auto">Open a symbol to trade, fill orders from the trade plan</span>
        </div>
      </div>
    </div>,
    document.body,
  );
}
