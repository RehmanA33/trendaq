import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, LogOut, Search, Settings2, Wallet } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, post, setUnauthorizedHandler } from "../api";
import { AccountMenu, AccountsSheet, SettingsSheet } from "../components/AccountSheets";
import AIPanel from "../components/AIPanel";
import Chart from "../components/Chart";
import CommandPalette from "../components/CommandPalette";
import Dock from "../components/Dock";
import OrderPanel, { limitBlocks, SideButton, useOrderForm } from "../components/OrderPanel";
import SymbolHeader from "../components/SymbolHeader";
import WatchStrip from "../components/WatchStrip";
import { money, pnlClass } from "../format";
import { useAccounts, useWatchlist } from "../queries";
import { useStore, type User } from "../store";
import { Button, cx, Empty, Kbd, Seg, Sheet, Spinner } from "../ui";
import { useLive } from "../useLive";
import { DEMO } from "../mockData";
import Logo from "../components/Logo";

export default function Terminal() {
  const nav = useNavigate();
  // Braces matter: returning the handler would make React run it as the effect cleanup (→ instant /login).
  useEffect(() => {
    setUnauthorizedHandler(() => nav("/login", { replace: true }));
    return () => {
      setUnauthorizedHandler(() => {});
    };
  }, [nav]);
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<{ ok: boolean; user: User }>("/auth/me"),
    retry: 2,
    retryDelay: 1000,
  });
  const accounts = useAccounts();
  const watch = useWatchlist();
  const { accountId, setAccount, symbol, setSymbol, setUser } = useStore();
  const [palette, setPalette] = useState(false);
  const [accSheet, setAccSheet] = useState(false);
  const [settings, setSettings] = useState(false);
  const wide = useWide();

  useEffect(() => {
    if (me.data?.user) setUser(me.data.user);
  }, [me.data, setUser]);

  useEffect(() => {
    const list = accounts.data?.accounts;
    if (!list) return;
    if (!list.length) {
      if (accountId) setAccount(null);
    } else if (!list.some((a) => a.id === accountId)) setAccount(list[0].id);
  }, [accounts.data, accountId, setAccount]);

  useEffect(() => {
    const list = watch.data?.symbols;
    if (list?.length && !symbol) setSymbol(list[0]);
  }, [watch.data, symbol, setSymbol]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  const subs = useMemo(() => {
    const s = new Set(watch.data?.symbols ?? []);
    if (symbol) s.add(symbol);
    return [...s];
  }, [watch.data, symbol]);
  useLive(accountId, subs);

  if (me.isLoading || accounts.isLoading) return <div className="grid h-full place-items-center"><Spinner className="size-5" /></div>;
  if (me.isError) return null;

  const acc = accounts.data?.accounts.find((a) => a.id === accountId);
  const noAccount = accounts.data && !accounts.data.accounts.length;

  return (
    <div className="flex h-full flex-col">
      {DEMO && (
        <div className="flex shrink-0 flex-wrap items-center justify-center gap-x-2 border-b border-line bg-accent-soft px-4 py-1.5 text-center text-xs">
          <span className="font-medium">Live demo with sample data</span>
          <span className="text-muted">· no real trades, prices are simulated ·</span>
          <a href="https://github.com/RehmanA33/ai-trading-terminal#quick-start-docker" className="font-medium text-accent hover:underline">Get Trendaq on GitHub →</a>
        </div>
      )}
      <TopBar onManage={() => setAccSheet(true)} onSettings={() => setSettings(true)} onSearch={() => setPalette(true)} />

      {noAccount ? (
        <div className="grid flex-1 place-items-center">
          <Empty
            icon={<Wallet className="size-6" />}
            title="Connect your Exness account"
            hint="Create an API key in Exness Personal Area → API management, then enter the Account ID, API key and Secret key here. No MT5 needed."
            action={<Button variant="primary" onClick={() => setAccSheet(true)}>Connect account</Button>}
          />
        </div>
      ) : (
        <>
          {acc && acc.status !== "connected" && <Banner>{acc.status === "connecting" ? "Connecting account…" : `Account not connected: ${acc.error}`}</Banner>}
          {acc?.status === "connected" && !acc.algo_trading && <Banner>Trading is disabled on this Exness account. Prices are shown but orders will not be placed.</Banner>}
          {symbol ? (
            <>
              <WatchStrip onAdd={() => setPalette(true)} />
              <SymbolHeader symbol={symbol} onSearch={() => setPalette(true)} />
              {wide ? <Desktop symbol={symbol} /> : <Mobile symbol={symbol} />}
            </>
          ) : (
            <div className="grid flex-1 place-items-center"><Button onClick={() => setPalette(true)}><Search className="size-3.5" /> Choose symbol</Button></div>
          )}
        </>
      )}

      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <AccountsSheet open={accSheet} onClose={() => setAccSheet(false)} />
      <SettingsSheet open={settings} onClose={() => setSettings(false)} />
    </div>
  );
}

const Banner = ({ children }: { children: React.ReactNode }) => (
  <div className="flex items-center gap-2 border-b border-warn/20 bg-warn/[0.06] px-4 py-2 text-xs text-warn"><AlertTriangle className="size-3.5 shrink-0" />{children}</div>
);

function TopBar({ onManage, onSettings, onSearch }: { onManage: () => void; onSettings: () => void; onSearch: () => void }) {
  const acc = useStore((s) => s.account);
  const live = useStore((s) => s.live);
  const pnl = acc ? acc.equity - acc.balance : null;

  return (
    <header className="flex h-12 shrink-0 items-center gap-4 border-b border-line px-3 md:px-4">
      <div className="flex items-center gap-2">
        <Logo size={22} />
        <span className={cx("size-1.5 rounded-full", live ? "bg-buy" : "bg-faint")} title={live ? "Live" : "Offline"} />
      </div>
      <button onClick={onSearch} className="hidden h-8 w-56 items-center gap-2 rounded-md border border-line bg-panel px-2.5 text-sm text-faint transition-colors hover:border-line-strong hover:text-muted md:flex">
        <Search className="size-3.5" /> Search symbol <span className="ml-auto"><Kbd>Ctrl K</Kbd></span>
      </button>
      <div className="flex-1" />
      {acc && (
        <div className="flex items-center gap-6">
          <TopStat label="Balance" value={money(acc.balance, acc.currency)} className="hidden lg:block" />
          <TopStat label="Equity" value={money(acc.equity, acc.currency)} />
          <TopStat label="Floating P/L" value={money(pnl, acc.currency)} tone={pnlClass(pnl)} className="hidden sm:block" />
          <TopStat label="Free margin" value={money(acc.margin_free, acc.currency)} className="hidden xl:block" />
        </div>
      )}
      <span className="hidden h-6 w-px bg-line sm:block" />
      <AccountMenu onManage={onManage} />
      <UserMenu onSettings={onSettings} />
    </header>
  );
}

const TopStat = ({ label, value, tone, className }: { label: string; value: string; tone?: string; className?: string }) => (
  <div className={cx("text-right", className)}>
    <div className="text-xs leading-4 text-faint">{label}</div>
    <div className={cx("num text-sm font-medium leading-5", tone)}>{value}</div>
  </div>
);

function UserMenu({ onSettings }: { onSettings: () => void }) {
  const nav = useNavigate();
  const user = useStore((s) => s.user);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const logout = async () => {
    try {
      await post("/auth/logout");
    } finally {
      useStore.getState().setUser(null);
      nav("/login", { replace: true });
    }
  };
  const item = "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-muted hover:bg-hover hover:text-fg";

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        title={user?.username ?? "Account"}
        className="grid size-8 place-items-center rounded-full bg-raised text-xs font-semibold uppercase text-muted ring-1 ring-line transition-colors hover:text-fg hover:ring-line-strong"
      >
        {user?.username?.[0] ?? "?"}
      </button>
      {open && (
        <div className="absolute right-0 top-10 z-40 w-52 rounded-lg border border-line bg-panel p-1 shadow-xl animate-in">
          {user && (
            <div className="border-b border-line px-2.5 pb-2 pt-1.5">
              <div className="text-xs text-faint">Signed in as</div>
              <div className="truncate text-sm font-medium">{user.username}</div>
            </div>
          )}
          <div className="pt-1">
            <button className={item} onClick={() => { setOpen(false); onSettings(); }}><Settings2 className="size-4" /> Settings</button>
            <button className={cx(item, "hover:text-sell")} onClick={logout}><LogOut className="size-4" /> Logout</button>
          </div>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ desktop

function Desktop({ symbol }: { symbol: string }) {
  return (
    <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_380px] 2xl:grid-cols-[minmax(0,1fr)_420px]">
      <div className="flex min-h-0 min-w-0 flex-col">
        <div className="min-h-0 flex-1"><Chart key={symbol} symbol={symbol} /></div>
        <Dock symbol={symbol} className="h-[34%] min-h-[220px] border-t border-line" />
      </div>
      <aside className="min-h-0 border-l border-line">
        <AIPanel key={symbol} symbol={symbol} />
      </aside>
    </div>
  );
}

// ------------------------------------------------------------------ mobile

function Mobile({ symbol }: { symbol: string }) {
  const [tab, setTab] = useState<"ai" | "trades">("ai");
  const [order, setOrder] = useState(false);
  const n = useStore((s) => s.positions.length);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto pb-24">
        <div className="h-[42dvh] min-h-[260px] border-b border-line"><Chart key={symbol} symbol={symbol} /></div>
        <div className="sticky top-0 z-10 flex h-11 items-center border-b border-line bg-bg px-4">
          <Seg value={tab} onChange={setTab} options={[{ value: "ai", label: "Analysis" }, { value: "trades", label: <>Trades{n ? ` · ${n}` : ""}</> }]} />
        </div>
        {tab === "ai" ? <AIPanel key={symbol} symbol={symbol} /> : <Dock showTrade={false} />}
      </div>
      <MobileBar symbol={symbol} onOpen={() => setOrder(true)} />
      <Sheet open={order} onClose={() => setOrder(false)} title={`Order · ${symbol}`}><OrderPanel symbol={symbol} /></Sheet>
    </div>
  );
}

function MobileBar({ symbol, onOpen }: { symbol: string; onOpen: () => void }) {
  const tick = useStore((s) => s.ticks[symbol]);
  const f = useOrderForm(symbol);
  const d = f.info?.digits ?? 2;
  const limit = f.kind === "limit";
  const { buyBlocked, sellBlocked, buyKind, sellKind } = limitBlocks(f, tick);
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-bg/95 px-3 pb-[max(env(safe-area-inset-bottom),10px)] pt-2.5 backdrop-blur-xl lg:hidden">
      <button onClick={onOpen} className="num mb-2 flex w-full items-center justify-center gap-2 text-xs text-muted">
        {limit && <span className="font-sans font-medium text-accent">Limit @ {f.price || "—"} ·</span>}
        {f.lot} lot · TP {Number(f.tp) ? `$${f.tp}` : "off"} · SL {Number(f.sl) ? `$${f.sl}` : "off"} <span className="font-sans text-fg underline underline-offset-2">edit</span>
      </button>
      <div className="grid grid-cols-2 gap-2">
        <SideButton side="sell" limit={limit && sellKind} price={f.limitPrice ?? tick?.[0] ?? f.info?.bid} digits={d} busy={f.busy === "sell"} onClick={() => f.send("sell")} blocked={sellBlocked} />
        <SideButton side="buy" limit={limit && buyKind} price={f.limitPrice ?? tick?.[1] ?? f.info?.ask} digits={d} busy={f.busy === "buy"} onClick={() => f.send("buy")} blocked={buyBlocked} />
      </div>
    </div>
  );
}

function useWide() {
  const mq = "(min-width: 1024px)";
  const [wide, setWide] = useState(() => window.matchMedia(mq).matches);
  useEffect(() => {
    const m = window.matchMedia(mq);
    const on = () => setWide(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return wide;
}
