import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Inbox, Pencil, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, post, type ClosedTrade, type PendingOrder, type Position, type SymbolInfo } from "../api";
import { fmt, money, pnlClass, time } from "../format";
import { useStore } from "../store";
import { TradeForm } from "./OrderPanel";
import { Button, cx, Empty, Seg, Skeleton, Spinner, Stat, Tabs } from "../ui";

type Tab = "trade" | "positions" | "history";

export default function Dock({ className, symbol, showTrade = true }: { className?: string; symbol?: string | null; showTrade?: boolean }) {
  const [tab, setTab] = useState<Tab>(showTrade ? "trade" : "positions");
  const n = useStore((s) => s.positions.length + s.orders.length);
  const draft = useStore((s) => s.draft);
  // "fill from AI" jumps to the Trade tab
  useEffect(() => {
    if (draft && showTrade) setTab("trade");
  }, [draft, showTrade]);
  return (
    <div className={cx("flex min-h-0 flex-col", className)}>
      <div className="flex h-10 shrink-0 items-stretch justify-between border-b border-line px-4">
        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            ...(showTrade ? [{ value: "trade" as Tab, label: "Trade" }] : []),
            { value: "positions", label: <>Positions {n > 0 && <span className="num rounded bg-hover px-1.5 text-xs text-muted">{n}</span>}</> },
            { value: "history", label: "History" },
          ]}
        />
        {tab === "positions" && <PositionsActions />}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === "trade" && symbol && <TradeForm symbol={symbol} />}
        {tab === "positions" && <Positions />}
        {tab === "history" && <HistoryTab />}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ positions

function PositionsActions() {
  const positions = useStore((s) => s.positions);
  const aid = useStore((s) => s.accountId);
  const ccy = useStore((s) => s.account?.currency ?? "USD");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!positions.length) return null;
  const total = positions.reduce((a, p) => a + p.profit + p.swap, 0);
  const closeAll = async () => {
    if (!confirm) {
      setConfirm(true);
      setTimeout(() => setConfirm(false), 3000);
      return;
    }
    setBusy(true);
    try {
      const r = await post<{ closed: number; failed: unknown[] }>(`/${aid}/positions/close-all`, {});
      r.failed.length ? toast.warning(`${r.closed} closed, ${r.failed.length} failed`) : toast.success(`${r.closed} positions closed`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };
  return (
    <div className="flex items-center gap-3">
      <span className="text-xs text-faint">Floating</span>
      <span className={cx("num text-sm font-semibold", pnlClass(total))}>{money(total, ccy)}</span>
      <Button size="xs" variant={confirm ? "sell" : "ghost"} loading={busy} onClick={closeAll}>{confirm ? "Confirm close all" : "Close all"}</Button>
    </div>
  );
}

const COLS = "grid-cols-[minmax(120px,1.4fr)_0.6fr_1fr_1fr_1fr_1fr_1fr_88px]";

function Positions() {
  const positions = useStore((s) => s.positions);
  const orders = useStore((s) => s.orders);
  const ccy = useStore((s) => s.account?.currency ?? "USD");
  if (!positions.length && !orders.length) return <Empty icon={<Inbox className="size-5" />} title="No open positions" hint="Buy or Sell from the order panel." />;
  return (
    <div>
      {positions.length > 0 && (
        <>
          <div className={cx("sticky top-0 z-[1] hidden h-8 items-center gap-3 border-b border-line bg-bg px-4 text-xs text-faint md:grid", COLS)}>
            <span>Symbol</span><span>Lot</span><span>Entry</span><span>Price</span><span>Take profit</span><span>Stop loss</span><span className="text-right">P/L</span><span />
          </div>
          {positions.map((p) => <Row key={p.ticket} p={p} ccy={ccy} />)}
        </>
      )}
      {orders.length > 0 && (
        <>
          <div className="flex h-8 items-center border-b border-line bg-canvas px-4 text-xs font-medium text-accent">Pending orders · {orders.length}</div>
          {orders.map((o) => <OrderRow key={o.ticket} o={o} />)}
        </>
      )}
    </div>
  );
}

function OrderRow({ o }: { o: PendingOrder }) {
  const aid = useStore((s) => s.accountId);
  const setSymbol = useStore((s) => s.setSymbol);
  const [busy, setBusy] = useState(false);
  const digits = String(o.price).split(".")[1]?.length ?? 2;
  const cancel = async () => {
    setBusy(true);
    try {
      await post(`/${aid}/orders/${o.ticket}/cancel`);
      toast.success(`${o.symbol} ${o.side} ${o.kind} cancelled`);
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(false);
    }
  };
  const level = (v: number, tone: string) => (v ? <span className={tone}>{fmt(v, digits)}</span> : <span className="text-faint">—</span>);
  return (
    <div className="flex h-11 items-center gap-3 border-b border-line px-4 text-xs hover:bg-raised">
      <span className={cx("h-4 w-0.5 rounded-full", o.side === "buy" ? "bg-buy" : "bg-sell")} />
      <button onClick={() => setSymbol(o.symbol)} className="w-20 text-left font-semibold">{o.symbol}</button>
      <span className={cx("w-20 font-medium capitalize", o.side === "buy" ? "text-buy" : "text-sell")}>{o.side} {o.kind}</span>
      <span className="num w-12">{o.volume}</span>
      <span className="num">@ {fmt(o.price, digits)}</span>
      <span className="num hidden text-faint sm:inline">TP {level(o.tp, "text-buy")} · SL {level(o.sl, "text-sell")}</span>
      <button title="Cancel order" disabled={busy} onClick={cancel} className="ml-auto grid size-7 place-items-center rounded-md text-muted hover:bg-sell/10 hover:text-sell disabled:opacity-40">
        {busy ? <Spinner className="size-3.5" /> : <X className="size-4" />}
      </button>
    </div>
  );
}

function Row({ p, ccy }: { p: Position; ccy: string }) {
  const aid = useStore((s) => s.accountId);
  const setSymbol = useStore((s) => s.setSymbol);
  const qc = useQueryClient();
  const [edit, setEdit] = useState(false);
  const [tp, setTp] = useState("");
  const [sl, setSl] = useState("");
  const [busy, setBusy] = useState<"close" | "save" | null>(null);
  const [ppu, setPpu] = useState(0);
  const digits = String(p.price_open).split(".")[1]?.length ?? 2;
  const pnl = p.profit + p.swap;
  const usd = (price: number) => (price && ppu ? Math.abs(price - p.price_open) * ppu : null);

  const startEdit = async () => {
    const i = await qc.fetchQuery({ queryKey: ["symbol", aid, p.symbol], queryFn: () => api<SymbolInfo>(`/${aid}/symbol/${encodeURIComponent(p.symbol)}`), staleTime: 300000 });
    const k = (i.ppu_lot ?? 0) * p.volume;
    setPpu(k);
    setTp(p.tp && k ? (Math.abs(p.tp - p.price_open) * k).toFixed(2) : "");
    setSl(p.sl && k ? (Math.abs(p.sl - p.price_open) * k).toFixed(2) : "");
    setEdit(true);
  };
  const save = async () => {
    setBusy("save");
    try {
      await post(`/${aid}/positions/${p.ticket}/modify`, { tp_usd: Number(tp) || null, sl_usd: Number(sl) || null });
      toast.success("TP/SL updated");
      setEdit(false);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  const close = async () => {
    setBusy("close");
    try {
      await post(`/${aid}/positions/${p.ticket}/close`);
      toast.success(`${p.symbol} closed`, { description: money(pnl, ccy) });
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(null);
    }
  };

  const level = (v: number, tone: string) => (v ? <span className={tone}>{fmt(v, digits)}</span> : <span className="text-faint">—</span>);

  return (
    <div className="border-b border-line">
      {/* desktop row */}
      <div className={cx("hidden h-10 items-center gap-3 px-4 text-xs hover:bg-panel md:grid", COLS)}>
        <button onClick={() => setSymbol(p.symbol)} className="flex items-center gap-2 text-left">
          <span className={cx("h-4 w-0.5 rounded-full", p.side === "buy" ? "bg-buy" : "bg-sell")} />
          <span className="font-semibold">{p.symbol}</span>
          <span className={cx("text-xs font-medium capitalize", p.side === "buy" ? "text-buy" : "text-sell")}>{p.side}</span>
        </button>
        <span className="num">{p.volume}</span>
        <span className="num text-muted">{fmt(p.price_open, digits)}</span>
        <span className="num">{fmt(p.price_current, digits)}</span>
        <span className="num">{level(p.tp, "text-buy")}</span>
        <span className="num">{level(p.sl, "text-sell")}</span>
        <span className={cx("num text-right font-semibold", pnlClass(pnl))}>{money(pnl, ccy)}</span>
        <div className="flex justify-end gap-0.5">
          <button title="Edit TP/SL" onClick={edit ? () => setEdit(false) : startEdit} className={cx("grid size-7 place-items-center rounded-md hover:bg-hover", edit ? "text-fg" : "text-muted")}><Pencil className="size-3.5" /></button>
          <button title="Close" disabled={!!busy} onClick={close} className="grid size-7 place-items-center rounded-md text-muted hover:bg-sell/10 hover:text-sell disabled:opacity-40">
            {busy === "close" ? <Spinner className="size-3.5" /> : <X className="size-4" />}
          </button>
        </div>
      </div>
      {/* mobile card */}
      <div className="flex items-center gap-3 px-4 py-3 md:hidden">
        <span className={cx("h-8 w-0.5 rounded-full", p.side === "buy" ? "bg-buy" : "bg-sell")} />
        <button onClick={() => setSymbol(p.symbol)} className="min-w-0 flex-1 text-left">
          <div className="flex items-center gap-2 text-sm font-semibold">{p.symbol}<span className={cx("text-xs font-medium capitalize", p.side === "buy" ? "text-buy" : "text-sell")}>{p.side} {p.volume}</span></div>
          <div className="num text-xs text-muted">{fmt(p.price_open, digits)} → {fmt(p.price_current, digits)}</div>
        </button>
        <span className={cx("num text-sm font-semibold", pnlClass(pnl))}>{money(pnl, ccy)}</span>
        <button onClick={edit ? () => setEdit(false) : startEdit} className="grid size-8 place-items-center rounded-md text-muted hover:bg-hover"><Pencil className="size-3.5" /></button>
        <button disabled={!!busy} onClick={close} className="grid size-8 place-items-center rounded-md text-muted hover:text-sell"><X className="size-4" /></button>
      </div>
      {edit && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line bg-panel px-4 py-2.5">
          <EditField label="TP" tone="text-buy" value={tp} onChange={setTp} />
          <EditField label="SL" tone="text-sell" value={sl} onChange={setSl} />
          <Button size="sm" variant="primary" loading={busy === "save"} onClick={save}><Check className="size-3.5" /> Save</Button>
          <Button size="sm" variant="ghost" onClick={() => setEdit(false)}>Cancel</Button>
          <span className="text-xs text-faint">In dollars · empty = remove{usd(p.tp) != null ? ` · current TP $${usd(p.tp)!.toFixed(2)}` : ""}</span>
        </div>
      )}
    </div>
  );
}

const EditField = ({ label, tone, value, onChange }: { label: string; tone: string; value: string; onChange: (v: string) => void }) => (
  <label className="flex h-7 items-center gap-1.5 rounded-md border border-line bg-raised px-2 focus-within:border-faint">
    <span className={cx("text-xs font-semibold", tone)}>{label}</span>
    <span className="num text-xs text-faint">$</span>
    <input value={value} onChange={(e) => onChange(e.target.value)} inputMode="decimal" placeholder="off" className="num w-16 bg-transparent text-xs font-semibold outline-none placeholder:text-faint" />
  </label>
);

// ------------------------------------------------------------------ history

function HistoryTab() {
  const aid = useStore((s) => s.accountId);
  const ccy = useStore((s) => s.account?.currency ?? "USD");
  const [days, setDays] = useState(1);
  const q = useQuery({
    queryKey: ["history", aid, days],
    queryFn: () => api<{ trades: ClosedTrade[]; summary: { count: number; profit: number; wins: number; losses: number; win_rate: number } }>(`/${aid}/history?days=${days}`),
    enabled: !!aid,
    refetchInterval: 30000,
  });
  const s = q.data?.summary;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line px-4 py-2.5">
        <Seg value={days} onChange={setDays} options={[{ value: 1, label: "Today" }, { value: 7, label: "7 days" }, { value: 30, label: "30 days" }]} />
        <Stat label="Net P/L" value={s ? money(s.profit, ccy) : "—"} tone={pnlClass(s?.profit)} />
        <Stat label="Trades" value={s?.count ?? "—"} />
        <Stat label="Win rate" value={s ? `${s.win_rate}%` : "—"} />
        <Stat label="W / L" value={s ? <><span className="text-buy">{s.wins}</span> / <span className="text-sell">{s.losses}</span></> : "—"} />
      </div>
      {q.isLoading ? (
        <div className="space-y-px p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8" />)}</div>
      ) : !q.data?.trades.length ? (
        <Empty title="No closed trades" />
      ) : (
        q.data.trades.map((t) => (
          <div key={t.position} className="flex h-10 items-center gap-3 border-b border-line px-4 text-xs hover:bg-panel">
            <span className={cx("h-4 w-0.5 rounded-full", t.side === "buy" ? "bg-buy" : "bg-sell")} />
            <span className="w-24 font-semibold">{t.symbol}</span>
            <span className={cx("w-10 text-xs font-medium capitalize", t.side === "buy" ? "text-buy" : "text-sell")}>{t.side}</span>
            <span className="num w-12">{t.volume}</span>
            <span className="num hidden flex-1 text-muted sm:block">{t.open_price != null ? fmt(t.open_price, 2) : "—"} → {fmt(t.close_price, 2)}</span>
            <span className="num ml-auto text-faint">{time(t.close_time)}</span>
            <span className={cx("num w-20 text-right font-semibold", pnlClass(t.profit))}>{money(t.profit, ccy)}</span>
          </div>
        ))
      )}
    </div>
  );
}
