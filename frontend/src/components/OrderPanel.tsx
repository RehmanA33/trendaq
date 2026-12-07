import { Minus, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { post } from "../api";
import { fmt, stepDigits } from "../format";
import { useSymbolInfo } from "../queries";
import { useStore, type OrderKind } from "../store";
import { cx, Seg } from "../ui";

/** Lot / TP$ / SL$ / Market-or-Limit state shared by the desktop dock, the mobile sheet and the mobile bar. */
export function useOrderForm(symbol: string) {
  const aid = useStore((s) => s.accountId);
  const draft = useStore((s) => s.draft);
  const info = useSymbolInfo(symbol);
  const [lot, setLot] = useState("0.01");
  const [tp, setTp] = useState("");
  const [sl, setSl] = useState("");
  const [kind, setKind] = useState<OrderKind>("market");
  const [price, setPrice] = useState("");
  const [busy, setBusy] = useState<"buy" | "sell" | null>(null);

  // "Fill the order form" from the AI panel
  useEffect(() => {
    if (!draft) return;
    if (draft.lot) setLot(String(draft.lot));
    if (draft.tp !== undefined) setTp(draft.tp ? String(draft.tp) : "");
    if (draft.sl !== undefined) setSl(draft.sl ? String(draft.sl) : "");
    setKind(draft.kind ?? "market");
    setPrice(draft.kind === "limit" && draft.price ? String(draft.price) : "");
  }, [draft]);

  const i = info.data;
  const step = i?.volume_step ?? 0.01;
  const vd = stepDigits(step);
  const vol = Number(lot) || 0;
  const bump = (dir: 1 | -1) => setLot(Math.max(i?.volume_min ?? step, +(vol + dir * step).toFixed(vd)).toFixed(vd));
  const ppu = (i?.ppu_lot ?? 0) * vol;
  const dist = (usd: string) => (ppu && Number(usd) > 0 ? Number(usd) / ppu : null);
  const limitPrice = kind === "limit" ? Number(price) || null : null;

  const send = async (side: "buy" | "sell") => {
    if (!vol) return toast.error("Enter a valid lot size");
    if (kind === "limit" && !limitPrice) return toast.error("Enter a limit price");
    setBusy(side);
    try {
      const res = await post<{ kind?: string }>(`/${aid}/order`, {
        symbol, side, volume: vol, tp_usd: Number(tp) || null, sl_usd: Number(sl) || null,
        ...(kind === "limit" ? { type: "limit", price: limitPrice } : {}),
      });
      const what = kind === "limit" ? `${side === "buy" ? "Buy" : "Sell"} ${res?.kind ?? "limit"} placed @ ${limitPrice}` : `${side === "buy" ? "Bought" : "Sold"}`;
      toast.success(`${what} · ${vol} ${symbol}`, { description: Number(tp) ? `TP +$${tp}${Number(sl) ? ` · SL -$${sl}` : ""}` : undefined });
      return true;
    } catch (e) {
      toast.error((e as Error).message);
      return false;
    } finally {
      setBusy(null);
    }
  };
  return { lot, setLot, tp, setTp, sl, setSl, kind, setKind, price, setPrice, limitPrice, busy, send, bump, info: i, tpDist: dist(tp), slDist: dist(sl) };
}

type Form = ReturnType<typeof useOrderForm>;

export function LotStepper({ f }: { f: Form }) {
  return (
    <div className="flex h-9 items-center rounded-md border border-line bg-raised focus-within:border-faint">
      <button onClick={() => f.bump(-1)} className="grid h-full w-9 place-items-center text-muted hover:text-fg"><Minus className="size-3.5" /></button>
      <input value={f.lot} onChange={(e) => f.setLot(e.target.value)} inputMode="decimal" className="num h-full w-full bg-transparent text-center text-sm font-medium outline-none" />
      <button onClick={() => f.bump(1)} className="grid h-full w-9 place-items-center text-muted hover:text-fg"><Plus className="size-3.5" /></button>
    </div>
  );
}

export function UsdField({ label, value, onChange, tone, preview }: { label: string; value: string; onChange: (v: string) => void; tone: "buy" | "sell"; preview?: string }) {
  const on = Number(value) > 0;
  return (
    <div className={cx("rounded-md border bg-raised px-2.5 py-1.5 transition-colors focus-within:border-faint", on ? (tone === "buy" ? "border-buy/30" : "border-sell/30") : "border-line")}>
      <div className="flex items-center justify-between text-xs">
        <span className={on ? (tone === "buy" ? "text-buy" : "text-sell") : "text-faint"}>{label}</span>
        {preview && <span className="num text-faint">{preview}</span>}
      </div>
      <div className="flex items-baseline gap-0.5">
        <span className="num text-sm text-faint">$</span>
        <input value={value} onChange={(e) => onChange(e.target.value)} inputMode="decimal" placeholder="off" className="num w-full bg-transparent text-sm font-medium outline-none placeholder:font-normal placeholder:text-faint" />
      </div>
    </div>
  );
}

function PriceField({ f }: { f: Form }) {
  return (
    <div className={cx("rounded-md border bg-raised px-2.5 py-1.5 focus-within:border-faint", f.limitPrice ? "border-accent/40" : "border-line")}>
      <div className="text-xs text-accent">Limit price</div>
      <input value={f.price} onChange={(e) => f.setPrice(e.target.value)} inputMode="decimal" placeholder="price" className="num w-full bg-transparent text-sm font-medium outline-none placeholder:font-normal placeholder:text-faint" />
    </div>
  );
}

export function KindSwitch({ f }: { f: Form }) {
  return (
    <Seg value={f.kind} onChange={f.setKind} options={[{ value: "market", label: "Market" }, { value: "limit", label: "Limit" }]} />
  );
}

export function SideButton({ side, price, digits, busy, onClick, sub, limit, blocked }: { side: "buy" | "sell"; price?: number | null; digits: number; busy: boolean; onClick: () => void; sub?: string; limit?: boolean | "limit" | "stop"; blocked?: string }) {
  const buy = side === "buy";
  return (
    <button
      onClick={onClick}
      title={blocked}
      disabled={busy || price == null || !!blocked}
      className={cx(
        "flex min-h-14 flex-col items-center justify-center rounded-md py-1.5 transition active:scale-[0.98] disabled:opacity-50",
        buy ? "bg-buy text-white hover:brightness-110" : "bg-sell text-white hover:brightness-110",
      )}
    >
      <span className="text-xs font-medium opacity-80">{busy ? "Sending…" : `${buy ? "Buy" : "Sell"}${limit ? ` ${limit === "stop" ? "stop" : "limit"}` : ""}`}</span>
      <span className="num text-base font-semibold leading-tight">{price != null ? fmt(price, digits) : "—"}</span>
      {blocked ? <span className="text-xs leading-4 opacity-90">{blocked}</span> : sub && <span className="num text-xs leading-4 opacity-70">{sub}</span>}
    </button>
  );
}

/** Prices the two buttons show, and the TP each would get. A limit order uses the limit price for both. */
/** "HMR 1:100 (until 6:31 PM) · 0.01 lot ≈ $40.60 margin" + a warning when free margin is short. */
export function MarginHint({ symbol, f }: { symbol: string; f: Form }) {
  const m = useStore((s) => s.margins[symbol]);
  const free = useStore((s) => s.account?.margin_free);
  if (!m) return null;
  const need = m.per_lot * (Number(f.lot) || 0);
  const t = (x: number) => new Date(x * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const short = free != null && need > free;
  return (
    <p className={cx("text-xs", short ? "text-sell" : m.hmr.active ? "text-warn" : "text-faint")}>
      {m.hmr.active && <>HMR: leverage 1:{m.hmr.active.leverage} (until {t(m.hmr.active.until)}) · </>}
      {f.lot} lot ≈ ${need.toFixed(2)} margin{free != null && <> · free ${free.toFixed(2)}</>}
      {short && <> · {f.kind === "limit" ? "Exness will cancel it on trigger" : "the order will be rejected"}</>}
      {!m.hmr.active && m.hmr.next && <> · HMR 1:{m.hmr.next.leverage} from {t(m.hmr.next.start)}</>}
    </p>
  );
}

function useSides(symbol: string, f: Form) {
  const tick = useStore((s) => s.ticks[symbol]);
  const d = f.info?.digits ?? 2;
  const bid = f.limitPrice ?? tick?.[0] ?? f.info?.bid;
  const ask = f.limitPrice ?? tick?.[1] ?? f.info?.ask;
  const tpSub = (p: number | undefined, sign: 1 | -1) => (f.tpDist != null && p != null ? `TP ${fmt(p + sign * f.tpDist, d)}` : undefined);
  return { d, bid, ask, sellSub: tpSub(bid, -1), buySub: tpSub(ask, 1), ...limitBlocks(f, tick) };
}

type PendingKind = "limit" | "stop";

/** Like the Exness web terminal: buy below ask = BUY LIMIT, above = BUY STOP; sell above bid = SELL LIMIT,
 * below = SELL STOP. Only a price exactly at the market can't be a pending order. */
export function limitBlocks(f: Form, tick?: [number, number, number] | null) {
  const p = f.kind === "limit" ? f.limitPrice : null;
  const bid = tick?.[0] ?? f.info?.bid;
  const ask = tick?.[1] ?? f.info?.ask;
  const buyKind: PendingKind | null = p == null || ask == null ? "limit" : p < ask ? "limit" : p > ask ? "stop" : null;
  const sellKind: PendingKind | null = p == null || bid == null ? "limit" : p > bid ? "limit" : p < bid ? "stop" : null;
  const atMarket = "Price is at the market: use a Market order";
  return {
    buyKind: (buyKind ?? "limit") as PendingKind, sellKind: (sellKind ?? "limit") as PendingKind,
    buyBlocked: p != null && buyKind === null ? atMarket : undefined,
    sellBlocked: p != null && sellKind === null ? atMarket : undefined,
  };
}

export default function OrderPanel({ symbol }: { symbol: string }) {
  const f = useOrderForm(symbol);
  const { d, bid, ask, sellSub, buySub, buyBlocked, sellBlocked, buyKind, sellKind } = useSides(symbol, f);
  const limit = f.kind === "limit";

  return (
    <div className="space-y-3 p-4">
      <KindSwitch f={f} />
      <div className={cx("grid gap-2", limit ? "grid-cols-2" : "grid-cols-1")}>
        <div>
          <div className="mb-1 flex items-center justify-between text-xs">
            <span className="text-muted">Lot size</span>
            {f.info && <span className="num text-faint">min {f.info.volume_min} · step {f.info.volume_step}</span>}
          </div>
          <LotStepper f={f} />
        </div>
        {limit && <div className="self-end"><PriceField f={f} /></div>}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <UsdField label="Take profit" tone="buy" value={f.tp} onChange={f.setTp} preview={f.tpDist != null ? `±${fmt(f.tpDist, d)}` : undefined} />
        <UsdField label="Stop loss" tone="sell" value={f.sl} onChange={f.setSl} preview={f.slDist != null ? `±${fmt(f.slDist, d)}` : undefined} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <SideButton side="sell" limit={limit && sellKind} price={bid} digits={d} busy={f.busy === "sell"} onClick={() => f.send("sell")} sub={sellSub} blocked={sellBlocked} />
        <SideButton side="buy" limit={limit && buyKind} price={ask} digits={d} busy={f.busy === "buy"} onClick={() => f.send("buy")} sub={buySub} blocked={buyBlocked} />
      </div>
      <MarginHint symbol={symbol} f={f} />
      {limit && <p className="text-xs text-muted">Below the market: Buy limit / Sell stop. Above the market: Buy stop / Sell limit. The order opens when price reaches it.</p>}
    </div>
  );
}

/** Wide order form for the bottom dock's Trade tab. */
export function TradeForm({ symbol }: { symbol: string }) {
  const f = useOrderForm(symbol);
  const { d, bid, ask, sellSub, buySub, buyBlocked, sellBlocked, buyKind, sellKind } = useSides(symbol, f);
  const limit = f.kind === "limit";
  return (
    <div className="space-y-3 p-4">
      <div className="flex items-center gap-3">
        <KindSwitch f={f} />
        {limit && <span className="text-xs text-muted">The order opens when price reaches the level (limit or stop is picked automatically)</span>}
        {f.info && <span className="num ml-auto text-xs text-faint">step {f.info.volume_step}</span>}
      </div>
      <div className={cx(
        "grid grid-cols-2 gap-3 xl:items-end",
        limit ? "xl:grid-cols-[150px_140px_130px_130px_minmax(240px,1fr)]" : "xl:grid-cols-[170px_140px_140px_minmax(260px,1fr)]",
      )}>
        <div className={cx(!limit && "col-span-2 xl:col-span-1")}>
          <div className="mb-1.5 text-xs text-muted">Lot size</div>
          <LotStepper f={f} />
        </div>
        {limit && <PriceField f={f} />}
        <UsdField label="Take profit" tone="buy" value={f.tp} onChange={f.setTp} preview={f.tpDist != null ? `±${fmt(f.tpDist, d)}` : undefined} />
        <UsdField label="Stop loss" tone="sell" value={f.sl} onChange={f.setSl} preview={f.slDist != null ? `±${fmt(f.slDist, d)}` : undefined} />
        <div className="col-span-2 grid grid-cols-2 gap-2 xl:col-span-1">
          <SideButton side="sell" limit={limit && sellKind} price={bid} digits={d} busy={f.busy === "sell"} onClick={() => f.send("sell")} sub={sellSub} blocked={sellBlocked} />
          <SideButton side="buy" limit={limit && buyKind} price={ask} digits={d} busy={f.busy === "buy"} onClick={() => f.send("buy")} sub={buySub} blocked={buyBlocked} />
        </div>
      </div>
      <MarginHint symbol={symbol} f={f} />
    </div>
  );
}
