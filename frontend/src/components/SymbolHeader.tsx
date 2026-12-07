import { ChevronDown } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api, type Candle } from "../api";
import { fmt } from "../format";
import { useSymbolInfo } from "../queries";
import { useStore } from "../store";
import { cx } from "../ui";
import { useTickClass } from "./WatchStrip";

export default function SymbolHeader({ symbol, onSearch }: { symbol: string; onSearch: () => void }) {
  const aid = useStore((s) => s.accountId);
  const tick = useStore((s) => s.ticks[symbol]);
  const info = useSymbolInfo(symbol);
  const d1 = useQuery({
    queryKey: ["candles", aid, symbol, "D1", 2],
    queryFn: () => api<{ candles: Candle[] }>(`/${aid}/candles?symbol=${encodeURIComponent(symbol)}&tf=D1&count=2`),
    enabled: !!aid,
    refetchInterval: 60000,
  });
  const d = info.data?.digits ?? 2;
  const bid = tick?.[0] ?? info.data?.bid;
  const ask = tick?.[1] ?? info.data?.ask;
  const cls = useTickClass(bid);
  const pc = info.data?.prev_close;
  const chg = bid != null && pc ? bid - pc : null;
  const today = d1.data?.candles.at(-1);
  const hi = today ? Math.max(today[2], bid ?? 0) : null;
  const lo = today ? Math.min(today[3], bid ?? Infinity) : null;
  const spread = bid != null && ask != null && info.data ? Math.round((ask - bid) / info.data.point) : null;

  return (
    <div className="flex h-14 shrink-0 items-center gap-6 border-b border-line px-3 md:px-4">
      <button onClick={onSearch} title="Change symbol (Ctrl K)" className="-ml-1.5 flex min-w-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-left hover:bg-hover">
        <div className="min-w-0">
          <div className="text-base font-semibold leading-5 tracking-tight">{symbol}</div>
          <div className="hidden max-w-48 truncate text-xs text-faint md:block">{info.data?.description ?? " "}</div>
        </div>
        <ChevronDown className="size-3.5 shrink-0 text-faint" />
      </button>
      <div className="flex items-baseline gap-2">
        <span className={cx("num text-xl font-semibold", cls)}>{bid != null ? fmt(bid, d) : "—"}</span>
        {chg != null && pc && (
          <span className={cx("num text-sm font-medium", chg >= 0 ? "text-buy" : "text-sell")}>
            {chg >= 0 ? "+" : ""}{fmt(chg, d)} ({chg >= 0 ? "+" : ""}{((chg / pc) * 100).toFixed(2)}%)
          </span>
        )}
      </div>
      <div className="ml-auto hidden items-center gap-6 md:flex">
        <HeadStat label="Day high" value={hi != null ? fmt(hi, d) : "—"} />
        <HeadStat label="Day low" value={lo != null && lo !== Infinity ? fmt(lo, d) : "—"} />
        <HeadStat label="Spread" value={spread ?? "—"} />
      </div>
    </div>
  );
}

const HeadStat = ({ label, value }: { label: string; value: React.ReactNode }) => (
  <div className="text-right">
    <div className="text-xs leading-4 text-faint">{label}</div>
    <div className="num text-sm font-medium leading-5">{value}</div>
  </div>
);
