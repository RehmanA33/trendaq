import { Plus, X } from "lucide-react";
import { memo, useEffect, useRef, useState } from "react";
import { fmt } from "../format";
import { useSaveSettings, useSettings, useSymbolInfo, useWatchlist } from "../queries";
import { useStore } from "../store";
import { cx } from "../ui";

const matches = (sym: string, w: string) => {
  const s = sym.toUpperCase(), x = w.toUpperCase();
  return s === x || (s.startsWith(x) && s.length - x.length <= 3);
};

export function useWatchToggle() {
  const settings = useSettings();
  const watch = useWatchlist();
  const save = useSaveSettings();
  const starred = (sym: string) => watch.data?.symbols.includes(sym) ?? false;
  const toggle = (sym: string) => {
    const list = settings.data?.watchlist ?? [];
    save.mutate({ watchlist: starred(sym) ? list.filter((w) => !matches(sym, w)) : [...list, sym] });
  };
  return { starred, toggle };
}

/** Tick-direction colour flash for a live price. */
export function useTickClass(v: number | undefined) {
  const prev = useRef(v);
  const [cls, setCls] = useState("");
  useEffect(() => {
    if (v != null && prev.current != null && v !== prev.current) {
      setCls(v > prev.current ? "tick-up" : "tick-down");
      const t = setTimeout(() => setCls(""), 800);
      prev.current = v;
      return () => clearTimeout(t);
    }
    prev.current = v;
  }, [v]);
  return cls;
}

export default function WatchStrip({ onAdd }: { onAdd: () => void }) {
  const watch = useWatchlist();
  return (
    <div className="no-scrollbar flex h-9 items-stretch overflow-x-auto border-b border-line">
      {(watch.data?.symbols ?? []).map((s) => <Item key={s} symbol={s} />)}
      <button onClick={onAdd} className="flex shrink-0 items-center gap-1 px-3 text-xs text-faint hover:text-fg">
        <Plus className="size-3.5" /> Add
      </button>
    </div>
  );
}

const Item = memo(function Item({ symbol }: { symbol: string }) {
  const bid = useStore((s) => s.ticks[symbol]?.[0]);
  const active = useStore((s) => s.symbol === symbol);
  const setSymbol = useStore((s) => s.setSymbol);
  const info = useSymbolInfo(symbol);
  const { toggle } = useWatchToggle();
  const tick = useTickClass(bid);
  const pc = info.data?.prev_close;
  const chg = bid != null && pc ? ((bid - pc) / pc) * 100 : null;
  return (
    <div
      onClick={() => setSymbol(symbol)}
      className={cx(
        "group relative flex shrink-0 cursor-pointer items-center gap-2.5 border-r border-line pl-3.5 pr-3 text-xs transition-colors",
        active ? "bg-raised" : "hover:bg-panel",
      )}
    >
      {active && <span className="absolute inset-x-0 top-0 h-px bg-fg" />}
      <span className={cx("font-semibold", active ? "text-fg" : "text-muted group-hover:text-fg")}>{symbol}</span>
      <span className={cx("num text-fg", tick)}>{bid != null ? fmt(bid, info.data?.digits ?? 2) : "—"}</span>
      {chg != null && <span className={cx("num", chg >= 0 ? "text-buy" : "text-sell")}>{chg >= 0 ? "+" : ""}{chg.toFixed(2)}%</span>}
      <button
        onClick={(e) => { e.stopPropagation(); toggle(symbol); }}
        title="Remove from watchlist"
        className="-mr-1 hidden size-4 place-items-center rounded text-faint hover:text-sell group-hover:grid"
      >
        <X className="size-3" />
      </button>
    </div>
  );
});
