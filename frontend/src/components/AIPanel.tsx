import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Check, ChevronDown, Minus, Plus, RefreshCw, Send, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, post, type Analysis, type Impact, type PillarKey, type TF, type TodaySignal } from "../api";
import { ago, fmt, money, signed } from "../format";
import { useSaveSettings, useSymbolInfo } from "../queries";
import { useStore } from "../store";
import { Button, cx, Pill, Skeleton, Spinner, Tabs } from "../ui";

export const TF_OPTIONS: { value: TF; label: string }[] = [
  { value: "M5", label: "5 min" },
  { value: "M15", label: "15 min" },
  { value: "M30", label: "30 min" },
  { value: "H1", label: "1 hour" },
  { value: "H4", label: "4 hours" },
  { value: "D1", label: "1 day" },
];
const TF_SHORT: Record<TF, string> = { M5: "5m", M15: "15m", M30: "30m", H1: "1h", H2: "2h", H4: "4h", D1: "1D", W1: "1W" };

const IMPACT: Record<Impact, { pill: "buy" | "sell" | "muted" | "warn"; label: string }> = {
  positive: { pill: "buy", label: "Bullish" },
  negative: { pill: "sell", label: "Bearish" },
  neutral: { pill: "muted", label: "Neutral" },
  warning: { pill: "warn", label: "Warning" },
};
const PILLARS: [PillarKey, string][] = [
  ["fundamental", "Fundamental"],
  ["technical", "Technical"],
  ["symbol_news", "Symbol news"],
  ["market_news", "Market news"],
  ["geopolitics", "Geopolitics"],
];
const CHECKS: Record<string, string> = {
  htf_bias: "With the trend (bias)",
  named_liquidity: "Liquidity sweep",
  idm_swept: "Inducement (IDM) sweep",
  choch: "CHoCH",
  displacement: "Displacement candle",
  fvg: "FVG entry zone",
  ote: "OTE 62–79%",
  premium_discount: "Premium / discount",
  killzone: "London / NY session",
  in_zone: "Price in entry zone",
};
const MOMENTUM: Record<string, { label: string; tone: string }> = {
  strong_up: { label: "Strong up", tone: "text-buy" },
  up: { label: "Up", tone: "text-buy" },
  flat: { label: "Flat", tone: "text-muted" },
  down: { label: "Down", tone: "text-sell" },
  strong_down: { label: "Strong down", tone: "text-sell" },
};
const STATE: Record<string, { label: string; tone: string }> = {
  trend_up: { label: "Uptrend", tone: "text-buy" },
  trend_down: { label: "Downtrend", tone: "text-sell" },
  range: { label: "Ranging", tone: "text-warn" },
  unclear: { label: "Mixed structure", tone: "text-muted" },
};

const BiasIcon = ({ b, className }: { b?: string; className?: string }) =>
  b === "bullish" ? <ArrowUpRight className={className} /> : b === "bearish" ? <ArrowDownRight className={className} /> : <Minus className={className} />;

type View = "signal" | "today" | "market" | "setup" | "ask";
const readView = (): View => {
  try {
    return (localStorage.getItem("mt5.aiTab") as View) || "signal";
  } catch {
    return "signal";
  }
};

export default function AIPanel({ symbol }: { symbol: string }) {
  const aid = useStore((s) => s.accountId);
  const qc = useQueryClient();
  const [view, setView] = useState<View>(readView);
  const [refreshing, setRefreshing] = useState(false);
  const [cfgOpen, setCfgOpen] = useState(false);
  const url = `/${aid}/analysis/${encodeURIComponent(symbol)}`;
  // Fast technical part (no AI) renders immediately; the AI part fills in when the AI answers.
  const base = useQuery({
    queryKey: ["analysis", "base", aid, symbol],
    queryFn: () => api<Analysis>(`${url}?run=false`),
    enabled: !!aid,
    refetchInterval: 30000,
  });
  const key = ["analysis", "ai", aid, symbol];
  const q = useQuery({
    queryKey: key,
    // only reads the saved answer: a new AI analysis runs on the Refresh click or the user's auto analysis
    queryFn: () => api<Analysis>(`${url}?run=false`),
    enabled: !!aid,
    refetchInterval: 60000,
    staleTime: 30000,
  });
  const info = useSymbolInfo(symbol);
  const d = info.data?.digits ?? 2;
  // Only show an AI answer that was made for the current timeframe/target.
  const same = (x?: Analysis["config"], y?: Analysis["config"]) => !!x && !!y && x.tf === y.tf && x.target_usd === y.target_usd;
  const fresh = !!q.data && (!base.data || same(q.data.config, base.data.config));
  const a: Analysis | undefined = base.data
    ? { ...base.data, ai: fresh ? q.data!.ai : null, ai_error: fresh ? q.data!.ai_error : null }
    : q.data;
  const refresh = async () => {
    setRefreshing(true);
    try {
      qc.setQueryData(key, await api<Analysis>(`${url}?refresh=true`));
    } finally {
      // the free-request count is OpenRouter's: read it again after every analysis
      qc.invalidateQueries({ queryKey: ["ai-worker"] });
      qc.invalidateQueries({ queryKey: ["ai-model"] });
      setRefreshing(false);
    }
  };
  const busy = q.isLoading || (q.isFetching && !a?.ai) || refreshing;
  // "Today" only exists while there is a signal today
  const shown: View = view === "today" && !a?.today_signal ? "signal" : view;
  const pick = (v: View) => {
    setView(v);
    try {
      localStorage.setItem("mt5.aiTab", v);
    } catch {
      /* private mode */
    }
  };

  return (
    <div className="flex h-full flex-col">
      <header className="relative flex h-11 shrink-0 items-center gap-2 border-b border-line px-4">
        <span className="hidden text-sm font-semibold lg:inline">Analysis</span>
        {a && (
          <button
            onClick={() => setCfgOpen((o) => !o)}
            title="Change timeframe and target"
            className={cx("num flex h-6 items-center gap-1 rounded-md px-2 text-xs transition-colors", cfgOpen ? "bg-hover text-fg" : "bg-raised text-muted hover:text-fg")}
          >
            {TF_SHORT[a.config.tf]} · {money(a.config.target_usd, a.config.currency)} ({a.config.target_pips} pips) <ChevronDown className="size-3" />
          </button>
        )}
        <div className="flex-1" />
        {a?.ai && <span className="text-xs text-faint">{ago(a.ai.age)}</span>}
        <button
          onClick={refresh}
          disabled={refreshing || !a?.ai_configured}
          title="New analysis"
          className="grid size-7 place-items-center rounded-md text-muted hover:bg-hover hover:text-fg disabled:opacity-40"
        >
          <RefreshCw className={cx("size-3.5", refreshing && "animate-spin")} />
        </button>
        {cfgOpen && <ConfigPopover a={a} onClose={() => setCfgOpen(false)} />}
      </header>

      <div className="flex h-10 shrink-0 items-stretch border-b border-line px-4">
        <Tabs
          value={shown}
          onChange={pick}
          items={[
            { value: "signal", label: "Signal" },
            ...(a?.today_signal ? [{ value: "today" as View, label: "Today" }] : []),
            { value: "market", label: "Market" },
            { value: "setup", label: "Setup" },
            ...(a?.ai_configured ? [{ value: "ask" as View, label: "Ask AI" }] : []),
          ]}
        />
      </div>

      {shown === "ask" && a?.ai_configured ? (
        <Ask symbol={symbol} />
      ) : (
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto bg-canvas p-3">
          {shown === "signal" && (
            <>
              <PlanCard a={a} d={d} />
              <Signal a={a} d={d} busy={busy} />
            </>
          )}
          {shown === "today" && a?.today_signal && <TodayCard s={a.today_signal} d={d} currency={a.config.currency} />}
          {shown === "market" && <Market a={a} d={d} />}
          {shown === "setup" && <Setup a={a} d={d} />}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ shared bits

const Block = ({ title, right, children, className }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={cx("rounded-xl border border-line bg-panel p-4 shadow-[0_1px_2px_rgb(17_17_22/0.04)]", className)}>
    {(title || right) && (
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-base font-semibold text-accent">{title}</h3>
        {right}
      </div>
    )}
    {children}
  </section>
);

const BiasPill = ({ b }: { b?: string }) => (
  <Pill tone={b === "bullish" ? "buy" : b === "bearish" ? "sell" : "muted"} className="capitalize">
    <BiasIcon b={b} className="size-3" />
    {b ?? "neutral"}
  </Pill>
);

const KV = ({ label, value, tone, sub, align = "left" }: { label: string; value: ReactNode; tone?: string; sub?: ReactNode; align?: "left" | "right" | "center" }) => (
  <div className={cx("min-w-0", align === "right" && "text-right", align === "center" && "text-center")}>
    <div className="text-xs text-faint">{label}</div>
    <div className={cx("num truncate text-sm font-medium", tone)}>{value}</div>
    {sub && <div className={cx("num text-xs", tone ?? "text-faint")}>{sub}</div>}
  </div>
);

const Note = ({ icon, children, tone = "muted" }: { icon?: ReactNode; children: ReactNode; tone?: "muted" | "warn" }) => (
  <div className={cx("flex gap-2 rounded-md px-3 py-2.5 text-sm", tone === "warn" ? "bg-warn/[0.06] text-warn" : "bg-raised text-fg/90")}>
    {icon && <span className="mt-0.5 shrink-0">{icon}</span>}
    <div className="min-w-0">{children}</div>
  </div>
);

// ------------------------------------------------------------------ config popover

function ConfigPopover({ a, onClose }: { a?: Analysis; onClose: () => void }) {
  const save = useSaveSettings();
  const qc = useQueryClient();
  const ref = useRef<HTMLDivElement>(null);
  const cfg = a?.config;
  const [tf, setTf] = useState<TF>(cfg?.tf ?? "M15");
  const [usd, setUsd] = useState(String(cfg?.target_usd ?? 5));

  useEffect(() => {
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && onClose();
    const t = setTimeout(() => document.addEventListener("mousedown", close), 0);
    return () => {
      clearTimeout(t);
      document.removeEventListener("mousedown", close);
    };
  }, [onClose]);

  const u = Number(usd) || 0;
  // pips for this symbol = $ target / money per pip at 0.01 lot
  const p = cfg?.pip_value ? Math.round((u / cfg.pip_value) * 10) / 10 : null;
  const pct = cfg?.balance_pct != null && cfg.target_money ? (cfg.balance_pct / cfg.target_money) * u : null;

  const apply = () =>
    save.mutate({ analysis_tf: tf, target_usd: u || 5 }, {
      onSuccess: () => {
        qc.invalidateQueries({ queryKey: ["analysis"] });
        onClose();
      },
    });

  return (
    <div ref={ref} className="absolute left-3 right-3 top-10 z-30 rounded-lg border border-line bg-panel p-4 shadow-xl animate-in">
      <h4 className="text-sm font-semibold">Analysis settings</h4>
      <p className="mt-0.5 text-xs text-muted">The strategy and the AI run on this timeframe.</p>

      <div className="mt-4">
        <span className="mb-1.5 block text-xs text-muted">Timeframe</span>
        <div className="grid grid-cols-6 gap-1 rounded-md bg-raised p-0.5">
          {TF_OPTIONS.map((o) => (
            <button
              key={o.value}
              onClick={() => {
                setTf(o.value);
              }}
              className={cx("num h-7 rounded text-xs font-medium transition-colors", tf === o.value ? "bg-panel text-fg shadow-sm ring-1 ring-line" : "text-muted hover:text-fg")}
            >
              {TF_SHORT[o.value]}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3">
        <span className="mb-1.5 block text-xs text-muted">Target ($ profit) · the AI sets the SL</span>
        <div className="flex h-9 items-center rounded-md border border-line bg-raised focus-within:border-faint">
          <button onClick={() => setUsd(String(Math.max(1, u - 1)))} className="grid h-full w-9 place-items-center text-muted hover:text-fg"><Minus className="size-3.5" /></button>
          <span className="pl-1 text-sm text-muted">$</span>
          <input value={usd} onChange={(e) => setUsd(e.target.value)} inputMode="decimal" className="num h-full w-full bg-transparent text-center text-sm font-medium outline-none" />
          <button onClick={() => setUsd(String(u + 1))} className="grid h-full w-9 place-items-center text-muted hover:text-fg"><Plus className="size-3.5" /></button>
        </div>
        {cfg && (
          <p className="num mt-2 text-xs text-muted">
            = <span className="text-buy">{p ?? "–"} pips</span> · {p != null ? fmt(p * cfg.pip_size, 2) : "–"} price move @ {cfg.lot} lot
            {pct != null && <> · {pct.toFixed(3)}% balance</>}
          </p>
        )}
      </div>

      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
        <Button variant="primary" size="sm" loading={save.isPending} onClick={apply}>Apply</Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ the AI's read (timeframes, market state, bias)

const hhmm = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

function PlanCard({ a, d }: { a?: Analysis; d: number }) {
  const p = a?.ai?.plan;
  if (!p) return null;
  const st = STATE[p.market_state ?? "unclear"] ?? STATE.unclear;
  const tf = p.timeframes ?? {};
  const lvl = (x?: { name?: string; price?: number | null }) => (x?.name ? `${x.name}${x.price ? ` · ${fmt(x.price, d)}` : ""}` : "—");
  return (
    <Block title="Bias" right={<span className="text-xs text-faint">{[tf.trend, tf.levels, tf.entry].filter(Boolean).join(" → ")}</span>}>
      <div className="grid grid-cols-3 gap-3">
        <KV label="Structure" value={<span className="font-sans">{st.label}</span>} tone={st.tone} />
        <KV label="Bias" value={<span className="capitalize">{p.bias ?? "none"}</span>} tone={p.bias === "bullish" ? "text-buy" : p.bias === "bearish" ? "text-sell" : undefined} />
        <KV label="News" value={<span className="font-sans">{p.news?.phase === "before" ? "Upcoming" : p.news?.phase === "after" ? "Released" : "None"}</span>} tone={p.news?.phase === "before" ? "text-warn" : undefined} />
      </div>
      {p.state_reason && <p className="mt-3 text-xs leading-relaxed text-muted">{p.state_reason}</p>}
      <dl className="num mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t border-line pt-3 text-xs">
        <dt className="text-faint">Draw on liquidity</dt><dd className="text-right">{lvl(p.draw)}</dd>
        <dt className="text-faint">Key level ahead</dt><dd className="text-right">{lvl(p.obstacle)}</dd>
        <dt className="text-faint">Invalidation</dt><dd className="text-right">{p.invalidation ? fmt(p.invalidation, d) : "—"}</dd>
      </dl>
      {tf.why && <p className="mt-3 text-xs leading-relaxed text-muted"><span className="text-faint">Timeframes · </span>{tf.why}</p>}
      {p.news?.note && <p className="mt-1.5 text-xs leading-relaxed text-muted"><span className="text-faint">News · </span>{p.news.note}</p>}
    </Block>
  );
}

// ------------------------------------------------------------------ today's latest signal

const SIGNAL_STATUS: Record<string, { label: string; tone: "buy" | "sell" | "warn" | "info" | "muted" }> = {
  waiting: { label: "Valid · waiting for entry", tone: "info" },
  running: { label: "Valid · trade running", tone: "buy" },
  tp_hit: { label: "TP hit", tone: "buy" },
  sl_hit: { label: "SL hit", tone: "sell" },
  replaced: { label: "Replaced (new signal)", tone: "muted" },
};

function TodayCard({ s, d, currency }: { s: TodaySignal; d: number; currency: string }) {
  const st = SIGNAL_STATUS[s.status] ?? { label: s.status, tone: "muted" as const };
  const lv = s.levels;
  const kind = s.kind === "MARKET" ? (s.side === "buy" ? "BUY" : "SELL") : s.kind;
  return (
    <Block title="Today's signal" right={<span className="num text-xs text-faint">{hhmm(s.ts)}</span>}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Pill tone={s.side === "buy" ? "buy" : "sell"}>{kind}</Pill>
        <Pill tone={st.tone}>{st.label}</Pill>
        {!s.valid && <span className="text-xs text-faint">no longer valid</span>}
      </div>
      {lv && (
        <div className="mt-4 grid grid-cols-3 gap-3">
          <KV label={lv.is_limit ? "Pending entry" : "Entry"} value={fmt(lv.entry, d)} sub={`${lv.lot} lot`} />
          <KV label="Stop loss" value={fmt(lv.sl, d)} tone="text-sell" sub={lv.sl_usd != null ? `−${money(lv.sl_usd, currency)}` : undefined} />
          <KV label="Target" value={fmt(lv.tp, d)} tone="text-buy" sub={lv.tp_usd != null ? `+${money(lv.tp_usd, currency)}` : undefined} />
        </div>
      )}
      {s.reason && <p className="mt-3 text-sm leading-relaxed text-fg/90">{s.reason}</p>}
      <p className="num mt-2 text-xs text-faint">
        {s.filled_ts ? `Filled ${hhmm(s.filled_ts)}` : ""}{s.closed_ts ? `${s.filled_ts ? " · " : ""}Closed ${hhmm(s.closed_ts)}` : ""}
      </p>
    </Block>
  );
}

// ------------------------------------------------------------------ signal

function Signal({ a, d, busy }: { a?: Analysis; d: number; busy: boolean }) {
  const setDraft = useStore((s) => s.setDraft);
  const v = a?.ai?.verdict;
  const lp = a?.ai?.limit_plan;

  if (busy && !v)
    return (
      <Block>
        <div className="flex items-center gap-2 text-sm text-muted">
          <Spinner className="size-3.5" /> Reading news, chart and strategy… (30–60 sec)
        </div>
        <div className="mt-4 space-y-2.5">
          <Skeleton className="h-8 w-32" />
          <Skeleton className="h-3.5 w-full" />
          <Skeleton className="h-3.5 w-3/4" />
          <Skeleton className="mt-4 h-16 w-full" />
        </div>
      </Block>
    );
  if (a?.ai_error && !v)
    return (
      <Block>
        <Note tone="warn" icon={<AlertTriangle className="size-4" />}>{a.ai_error}</Note>
      </Block>
    );
  if (!v || !a?.ai)
    return (
      <Block>
        <p className="text-sm text-muted">No AI analysis yet. Press Refresh above (or Start Model in Settings). The Market and Setup tabs show the technical data.</p>
      </Block>
    );

  const act = v.action;
  const status = v.status ?? "WAIT";
  const tone = act === "BUY" ? "text-buy" : act === "SELL" ? "text-sell" : "text-warn";
  const lv = v.levels;
  const isLimit = !!lv?.is_limit;
  // the big word: BUY / SELL, "SELL LIMIT" for a pending order, or why there is no trade
  const label = status === "TRAP_WATCH" ? "TRAP WATCH" : isLimit ? (lv?.limit_type ?? act) : act;
  const sub = { TRADE: "New trade · market order now", PENDING: "Pending order · waiting for the zone", TRAP_WATCH: "Capital protection · IDM pending", WAIT: "No new trade now" }[status];
  const score = a.ai.score.value;
  const advice = a.ai.positions_advice ?? [];

  return (
    <>
      <Block>
        <div className="flex items-end justify-between gap-4">
          <div>
            <div className="text-xs text-faint">
              {sub}
            </div>
            <div className={cx("text-2xl font-semibold tracking-tight", tone)}>{label}</div>
          </div>
          <div className="text-right">
            <div className="num text-xl font-semibold">{v.confidence}%</div>
            <div className="text-xs text-faint">confidence</div>
          </div>
        </div>

        <ScoreMeter value={score} />

        <div className="mt-4 flex flex-wrap items-center gap-1.5">
          {v.entry_quality && (
            <Pill tone={v.entry_quality === "good" ? "buy" : v.entry_quality === "bad" ? "sell" : "warn"}>
              {v.entry_quality === "good" ? "Good entry location" : v.entry_quality === "bad" ? "Entry now = chasing" : "Wait for the zone"}
            </Pill>
          )}
          {v.trigger != null && <span className="num text-xs text-warn">Trigger {fmt(v.trigger, d)}</span>}
        </div>

        {a.ai.stale && (
          <div className="mt-3">
            <Note tone="warn" icon={<RefreshCw className="size-4" />}>{a.ai.stale} · Analysis outdated, press Refresh</Note>
          </div>
        )}
        {v.blocked && v.blocked.kind !== "setup" && (
          <div className="mt-3">
            <Note tone="warn" icon={<AlertTriangle className="size-4" />}>
              {v.blocked.action} blocked · {v.blocked.note}
            </Note>
          </div>
        )}

        <p className="mt-3 text-sm leading-relaxed text-fg/90">{v.reason}</p>
        {v.change_reason && (
          <p className="mt-2 text-xs leading-relaxed text-muted"><span className="text-faint">Decision changed · </span>{v.change_reason}</p>
        )}

        {v.wait_for && v.entry_quality !== "good" && (!v.blocked || v.blocked.kind === "setup") && (
          <div className="mt-3">
            <Note><span className="text-faint">Wait for · </span>{v.wait_for}</Note>
          </div>
        )}

        {a.ai.usage && (
          <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 rounded-md border border-line/60 bg-subtle/50 px-2.5 py-1.5 text-xs text-muted">
            <span className="flex items-center gap-1.5">
              <span className="inline-block size-1.5 rounded-full bg-buy" />
              <span>AI Tokens: <strong className="text-fg">{a.ai.usage.total_tokens?.toLocaleString() ?? "—"}</strong></span>
              <span className="text-faint">(Prompt: {a.ai.usage.prompt_tokens?.toLocaleString() ?? 0}, Gen: {a.ai.usage.completion_tokens?.toLocaleString() ?? 0})</span>
            </span>
            {a.ai.usage.remaining_tokens != null && (
              <span>TPM left: <strong className="text-fg">{Number(a.ai.usage.remaining_tokens).toLocaleString()}</strong> / {Number(a.ai.usage.limit_tokens ?? 8000).toLocaleString()}</span>
            )}
            {a.ai.usage.remaining_requests != null && (
              <span>Reqs: <strong className="text-fg">{a.ai.usage.remaining_requests}</strong> left</span>
            )}
          </div>
        )}
      </Block>

      {lv && (
        <Block title="Trade plan" right={lv.rr ? <span className="num text-xs text-muted">R:R 1:{lv.rr}</span> : undefined}>
          <div className="grid grid-cols-3 gap-3">
            <KV label={isLimit ? "Limit entry" : "Entry"} value={fmt(lv.entry, d)} sub={`${lv.lot} lot`} />
            <KV label={lv.sl_source === "ai" ? "Stop loss · AI" : "Stop loss"} value={fmt(lv.sl, d)} tone="text-sell" sub={`${lv.sl_pips} pips${lv.sl_usd != null ? ` · −${money(lv.sl_usd, a.config.currency)}` : ""}`} />
            <KV label={lv.tp_source === "ai" ? "Target · AI" : "Target"} value={fmt(lv.tp, d)} tone="text-buy" sub={`${lv.tp_pips} pips${lv.tp_usd != null ? ` · +${money(lv.tp_usd, a.config.currency)}` : ""}`} />
          </div>
          <Button
            variant="outline"
            className="mt-4 w-full"
            onClick={() => setDraft({ tp: lv.tp_usd, sl: lv.sl_usd, lot: lv.lot, kind: isLimit ? "limit" : "market", price: isLimit ? lv.entry : null })}
          >
            {isLimit ? `Load ${lv.limit_type ?? "Pending"} @ ${fmt(lv.entry, d)} into order form` : "Load into order form"}
          </Button>
          {(v.sl_reason || lv.sl_note) && (
            <p className="mt-3 text-xs leading-relaxed text-muted"><span className="text-faint">SL · </span>{lv.sl_note ?? v.sl_reason}</p>
          )}
          {(v.tp_reason || lv.tp_note) && (
            <p className="mt-1.5 text-xs leading-relaxed text-muted"><span className="text-faint">TP · </span>{lv.tp_note ?? v.tp_reason}</p>
          )}
          {lv.sl_bigger_than_tp && (
            <div className="mt-2"><Note tone="warn" icon={<AlertTriangle className="size-4" />}>SL is bigger than the target (R:R 1:{lv.rr}). Use a smaller lot or wait for a better entry.</Note></div>
          )}
          {v.key_risk && (
            <p className="mt-3 flex gap-2 text-xs leading-relaxed text-muted">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" />
              {v.key_risk}
            </p>
          )}
        </Block>
      )}

      {lp ? (
        <Block title="Limit order · key level" right={<Pill tone={lp.side === "SELL" ? "sell" : "buy"}>{lp.limit_type}</Pill>}>
          <div className="grid grid-cols-3 gap-3">
            <KV label="Limit entry" value={fmt(lp.entry, d)} sub={`${lp.lot} lot · R:R 1:${lp.rr}`} />
            <KV label="Stop loss" value={fmt(lp.sl, d)} tone="text-sell" sub={lp.sl_usd != null ? `−${money(lp.sl_usd, a.config.currency)}` : undefined} />
            <KV label="Target" value={fmt(lp.tp, d)} tone="text-buy" sub={lp.tp_usd != null ? `+${money(lp.tp_usd, a.config.currency)}` : undefined} />
          </div>
          {lp.reason && <p className="mt-3 text-xs leading-relaxed text-muted">{lp.reason}</p>}
          <Button variant="outline" className="mt-3 w-full" onClick={() => setDraft({ tp: lp.tp_usd, sl: lp.sl_usd, lot: lp.lot, kind: "limit", price: lp.entry })}>
            Load {lp.limit_type} @ {fmt(lp.entry, d)} into order form
          </Button>
          <p className="mt-2 text-xs text-faint">Only on the side with more confluence. The order fills only if price reaches this level.</p>
        </Block>
      ) : (
        <Block title="Limit order · key level">
          <p className="text-xs text-muted">No confirmed key level (FVG/OB/Asia low/high) on the majority side right now. Price is mid-range or the setup is not confirmed.</p>
        </Block>
      )}

      {advice.length > 0 && (
        <Block title="Your open trades">
          <div className="space-y-2.5">
            {advice.map((p) => (
              <div key={p.ticket} className="flex items-start gap-2.5">
                <Pill tone={p.action === "CLOSE" ? "sell" : p.action === "HOLD" ? "buy" : "warn"}>
                  {{ CLOSE: "Close", MOVE_SL: "Move SL", MOVE_TP: "Move TP", MOVE_BOTH: "Move SL + TP", HOLD: "Hold" }[p.action] ?? "Hold"}
                </Pill>
                <p className="text-sm leading-snug text-muted">
                  <span className="num text-faint">#{p.ticket} · </span>
                  {p.reason}
                  {(p.new_sl || p.new_tp) && (
                    <span className="num mt-0.5 block text-xs text-fg/80">
                      {p.new_sl ? `New SL ${fmt(p.new_sl, d)}` : ""}{p.new_sl && p.new_tp ? " · " : ""}{p.new_tp ? `New TP ${fmt(p.new_tp, d)}` : ""}
                    </span>
                  )}
                </p>
              </div>
            ))}
          </div>
        </Block>
      )}
    </>
  );
}

/** 1 (very bearish) … 10 (very bullish), drawn as a single marker on a neutral track. */
function ScoreMeter({ value }: { value: number }) {
  const pct = Math.min(100, Math.max(0, ((value - 1) / 9) * 100));
  return (
    <div className="mt-4">
      <div className="relative h-1 rounded-full bg-hover">
        <span className="absolute left-1/2 top-0 h-1 w-px bg-line-strong" />
        <span
          className={cx("absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-bg", value >= 6.5 ? "bg-buy" : value <= 4.5 ? "bg-sell" : "bg-warn")}
          style={{ left: `${pct}%` }}
        />
      </div>
      <div className="mt-1.5 flex justify-between text-xs text-faint">
        <span>Bearish</span>
        <span className="num text-muted">AI score {value}/10</span>
        <span>Bullish</span>
      </div>
    </div>
  );
}

/** Draw on liquidity: where price came from and the liquidity it's heading to. */
function Journey({ a, d }: { a?: Analysis; d: number }) {
  const st = a?.strategy?.stations ?? a?.stations;
  if (!st) return null;
  const bias = a?.strategy?.bias;
  const tone = bias === "bullish" ? "text-buy" : bias === "bearish" ? "text-sell" : "text-fg";
  const bar = bias === "bullish" ? "bg-buy" : bias === "bearish" ? "bg-sell" : "bg-muted";
  return (
    <Block title="Draw on liquidity" right={<span className="num text-xs text-muted">{st.progress_pct}% done</span>}>
      <div className="flex items-start justify-between gap-3">
        <KV label="Origin" value={<span className="font-sans">{st.origin.name}</span>} sub={fmt(st.origin.price, d)} />
        <KV label="Destination" value={<span className={cx("font-sans", tone)}>{st.destination.name}</span>} sub={fmt(st.destination.price, d)} align="right" />
      </div>
      <div className="mt-3 h-1 overflow-hidden rounded-full bg-hover">
        <div className={cx("h-full rounded-full transition-all duration-700", bar)} style={{ width: `${Math.max(3, Math.min(100, st.progress_pct))}%` }} />
      </div>
      <p className="num mt-2 text-xs text-muted">{st.remaining_pips} pips to go</p>
    </Block>
  );
}

// ------------------------------------------------------------------ market

function Market({ a, d }: { a?: Analysis; d: number }) {
  return (
    <>
      <Location a={a} d={d} />
      {a?.ai && <Pillars a={a} />}
      {a?.ai?.outlook && <Outlook a={a} />}
      <Yesterday a={a} d={d} />
    </>
  );
}

/** Where price is today (facts, no AI). Which side to trade from here depends on trend or range: that is the AI's call. */
function Location({ a, d }: { a?: Analysis; d: number }) {
  const c = a?.context;
  const rr = a?.horizon?.recent_range;
  return (
    <Block
      title="Where price is today"
      right={c && (
        <span className="text-xs font-medium text-muted">
          {c.where === "near_low" ? "Near day low" : c.where === "near_high" ? "Near day high" : "Mid-range"}
        </span>
      )}
    >
      {!c ? <Skeleton className="h-24" /> : (
        <>
          <div className="relative h-1 rounded-full bg-hover">
            <span className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-fg ring-2 ring-bg" style={{ left: `${Math.min(100, Math.max(0, c.today.position_pct))}%` }} />
          </div>
          <div className="num mt-1.5 flex justify-between text-xs text-faint">
            <span>L {fmt(c.today.low, d)}</span>
            <span>H {fmt(c.today.high, d)}</span>
          </div>

          <div className="mt-4 grid grid-cols-3 gap-3">
            <KV label="In range" value={`${c.today.position_pct}%`} />
            <KV label="Today's move" value={c.adr_used_pct != null ? `${c.adr_used_pct}% ADR` : "—"} tone={c.extended ? "text-warn" : undefined} />
            <KV label="Momentum" value={<span className="font-sans">{MOMENTUM[c.momentum.state].label}</span>} tone={MOMENTUM[c.momentum.state].tone} />
          </div>
          {c.extended && <p className="mt-3 text-xs text-warn">Today's move is already above average; chasing it further is risky.</p>}

          {rr && (
            <div className="mt-4 rounded-md border border-line px-3 py-2.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-muted">{rr.days}-day range</span>
                <span className="num text-faint">{fmt(rr.low, d)} – {fmt(rr.high, d)}</span>
              </div>
              <p className="num mt-1 text-xs text-muted">
                {rr.size_pips} pips{rr.size_x_avg_day != null && ` (${rr.size_x_avg_day}x ADR)`} · price at {rr.price_position_pct}% · high tested {rr.high_tests}x, low tested {rr.low_tests}x
              </p>
            </div>
          )}

          <div className="mt-4 grid grid-cols-2 gap-3">
            <KV label="Support" value={c.supports.slice(0, 2).map((p) => fmt(p, d)).join(" · ") || "—"} tone="text-buy" />
            <KV label="Resistance" value={c.resistances.slice(0, 2).map((p) => fmt(p, d)).join(" · ") || "—"} tone="text-sell" align="right" />
          </div>
        </>
      )}
    </Block>
  );
}

function Pillars({ a }: { a: Analysis }) {
  const ai = a.ai!;
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Block title={`Impact on ${a.symbol}`}>
      <div className="-my-1 divide-y divide-line">
        {PILLARS.map(([k, label]) => {
          const x = ai.pillars[k];
          if (!x) return null;
          const imp = IMPACT[x.impact] ?? IMPACT.neutral;
          const ev = (x.evidence ?? []).map((id) => ai.headlines[id]).filter(Boolean);
          const isOpen = open === k;
          return (
            <div key={k} className="py-3 first:pt-1 last:pb-1">
              <div className="flex items-center gap-3">
                <span className="min-w-0 flex-1 text-sm font-semibold text-accent/85">{label}</span>
                <Pill tone={imp.pill}>{imp.label}</Pill>
              </div>
              <p className="mt-1 text-sm leading-relaxed text-muted">{x.reason}</p>
              {ev.length > 0 && (
                <button onClick={() => setOpen(isOpen ? null : k)} className="mt-1 flex items-center gap-1 text-xs text-faint hover:text-fg">
                  {ev.length} headline{ev.length > 1 ? "s" : ""} <ChevronDown className={cx("size-3 transition", isOpen && "rotate-180")} />
                </button>
              )}
              {isOpen && (
                <ul className="mt-1.5 space-y-1 border-l border-line pl-3">
                  {ev.map((h) => <li key={h.title} className="text-xs text-muted">{h.title} <span className="text-faint">· {h.source}</span></li>)}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </Block>
  );
}

function Outlook({ a }: { a: Analysis }) {
  const o = a.ai!.outlook!;
  const cal = a.ai!.calendar;
  const byId = Object.fromEntries(cal.upcoming.map((e) => [e.id, e]));
  const t = (x: number) => new Date(x * 1000).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  return (
    <Block
      title="Next 24 hours"
      right={<BiasPill b={o.bias} />}
    >
      <p className="text-sm leading-relaxed text-fg/90">{o.summary}</p>
      {(o.events ?? []).length > 0 && (
        <div className="mt-3 divide-y divide-line rounded-md border border-line">
          {(o.events ?? []).map((ev) => {
            const e = byId[ev.id];
            if (!e) return null;
            return (
              <div key={ev.id} className="px-3 py-2.5">
                <div className="flex items-center gap-2">
                  <span className={cx("size-1.5 shrink-0 rounded-full", e.impact === "High" ? "bg-sell" : "bg-warn")} />
                  <span className="text-xs font-medium text-muted">{e.currency}</span>
                  <span className="truncate text-sm">{e.title}</span>
                  <span className="num ml-auto shrink-0 text-xs text-faint">{t(e.time)}</span>
                </div>
                {(e.forecast || e.previous) && <div className="num mt-1 text-xs text-faint">Forecast {e.forecast || "—"} · Previous {e.previous || "—"}</div>}
                <dl className="mt-2 grid grid-cols-[84px_1fr] gap-x-2 gap-y-1 text-xs">
                  <dt className="text-faint">Above forecast</dt><dd className="text-muted">{ev.if_higher}</dd>
                  <dt className="text-faint">Below forecast</dt><dd className="text-muted">{ev.if_lower}</dd>
                  <dt className="text-faint">Volatility</dt>
                  <dd className={cx("capitalize", ev.volatility === "high" ? "text-sell" : ev.volatility === "medium" ? "text-warn" : "text-muted")}>{ev.volatility}</dd>
                </dl>
              </div>
            );
          })}
        </div>
      )}
    </Block>
  );
}

function Yesterday({ a, d }: { a?: Analysis; d: number }) {
  const y = a?.yesterday;
  const ai = a?.ai?.yesterday;
  const bias = ai?.bias ?? (y ? (y.direction === "up" ? "bullish" : "bearish") : undefined);
  return (
    <Block
      title="Yesterday"
      right={y && <span className={cx("num text-xs font-medium", y.change >= 0 ? "text-buy" : "text-sell")}>{signed(y.change, d)} ({signed(y.change_pct)}%)</span>}
    >
      {!a ? <Skeleton className="h-20" /> : !y ? <p className="text-sm text-muted">No data</p> : (
        <>
          <div className="flex items-start gap-2">
            <BiasPill b={bias} />
            <span className="text-sm text-muted">{y.character}</span>
          </div>
          {ai?.summary && <p className="mt-3 text-sm leading-relaxed text-fg/90">{ai.summary}</p>}
          {ai?.drivers && ai.drivers.length > 0 && (
            <ul className="mt-2 space-y-1">{ai.drivers.map((x) => <li key={x} className="flex gap-2 text-sm text-muted"><span className="text-faint">•</span>{x}</li>)}</ul>
          )}

          <div className="mt-4 grid grid-cols-4 gap-3">
            {(["open", "high", "low", "close"] as const).map((k) => <KV key={k} label={k[0].toUpperCase() + k.slice(1)} value={fmt(y[k], d)} />)}
          </div>
          {y.sessions.length > 0 && (
            <div className="mt-4 grid grid-cols-3 gap-3">
              {y.sessions.map((s) => <KV key={s.name} label={s.name} value={signed(s.move, d)} tone={s.move >= 0 ? "text-buy" : "text-sell"} />)}
            </div>
          )}
          {y.liquidity.length > 0 && (
            <ul className="mt-4 space-y-0.5 text-xs text-faint">{y.liquidity.map((l) => <li key={l}>{l}</li>)}</ul>
          )}
        </>
      )}
    </Block>
  );
}

// ------------------------------------------------------------------ setup

function Setup({ a, d }: { a?: Analysis; d: number }) {
  const st = a?.strategy;
  const s = st?.setup;
  const rev = a?.ai?.strategy_review;
  if (!a || !st) return <Block><Skeleton className="h-32" /></Block>;
  return (
    <>
      {rev && (
        <Block
          title="AI review"
          right={<Pill tone={rev.decision === "TAKE" ? "buy" : rev.decision === "SKIP" ? "sell" : "muted"}>{rev.decision === "NO_SETUP" ? "No setup" : rev.decision === "TAKE" ? "Take" : "Skip"}</Pill>}
        >
          <p className="text-sm leading-relaxed text-fg/90">{rev.reason}</p>
          {a.ai?.chart_read && <p className="mt-2 text-xs leading-relaxed text-muted"><span className="text-faint">Chart · </span>{a.ai.chart_read}</p>}
        </Block>
      )}

      <Journey a={a} d={d} />

      <Block
        title="Sweep + displacement"
        right={s && <span className="num text-xs text-muted">Score <span className="font-medium text-fg">{s.score}</span>/100</span>}
      >
        {!s ? (
          <>
            <p className="text-sm leading-relaxed text-muted">
              No valid setup on {TF_SHORT[a.config.tf]} right now. The strategy is waiting for a CHoCH after a liquidity sweep.
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Pill>{TF_SHORT[st.bias_tf]} bias {st.bias}</Pill>
              {st.zone && <Pill tone={st.zone === "discount" ? "buy" : "sell"}>{st.zone}</Pill>}
              <Pill tone={st.killzone ? "info" : "muted"}>{st.killzone ?? "Outside killzone"}</Pill>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-1.5">
              <Pill tone={s.side === "buy" ? "buy" : "sell"}>{s.side === "buy" ? "Buy setup" : "Sell setup"}</Pill>
              <Pill tone={s.state === "in_zone" ? "info" : s.state === "trap_watch" ? "warn" : "muted"}>
                {s.state === "in_zone" ? "In entry zone" : s.state === "trap_watch" ? "TRAP WATCH · IDM pending" : "Waiting for retrace"}
              </Pill>
              {st.zone && <Pill tone={st.zone === "discount" ? "buy" : "sell"}>{st.zone === "discount" ? "Discount" : "Premium"}</Pill>}
              {st.killzone && <Pill tone="info">{st.killzone}</Pill>}
            </div>

            <ul className="mt-4 grid grid-cols-2 gap-x-3 gap-y-1.5">
              {Object.entries(CHECKS)
                .filter(([k]) => k in s.checks && s.checks[k] !== null)
                .map(([k, label]) => (
                  <li key={k} className={cx("flex items-center gap-1.5 text-xs", s.checks[k] ? "text-fg" : "text-faint")}>
                    {s.checks[k] ? <Check className="size-3.5 shrink-0 text-buy" /> : <X className="size-3.5 shrink-0" />}
                    {label}
                  </li>
                ))}
            </ul>

            <dl className="num mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t border-line pt-3 text-xs">
              <dt className="text-faint">Sweep</dt><dd className="text-right">{s.sweep.level} · {fmt(s.sweep.price, d)}</dd>
              <dt className="text-faint">{s.choch.kind}</dt><dd className="text-right">{fmt(s.choch.level, d)}</dd>
              <dt className="text-faint">{s.zone.poi_type ? `${s.zone.poi_type} (${s.zone.kind})` : `${s.zone.kind} zone`}</dt>
              <dd className="text-right">{fmt(s.zone.bottom, d)} – {fmt(s.zone.top, d)}</dd>
              {s.idm && (
                <>
                  <dt className="text-faint">IDM (inducement)</dt>
                  <dd className="text-right">{fmt(s.idm.price, d)} · {s.idm.swept ? "swept" : "pending"}</dd>
                </>
              )}
              <dt className="text-faint">SL / TP</dt>
              <dd className="text-right"><span className="text-sell">{fmt(s.sl, d)}</span> / <span className="text-buy">{fmt(s.tp, d)}</span></dd>
            </dl>
          </>
        )}
      </Block>

      <Block
        title="Trend"
        right={<BiasPill b={a.overall.trend} />}
      >
        <div className="space-y-2.5">
          {a.trends.map((t) => (
            <div key={t.tf} className="flex items-baseline gap-3">
              <span className="num w-12 shrink-0 text-xs font-medium text-muted">{t.label}</span>
              <span className="text-xs leading-relaxed text-muted">{t.reason}</span>
            </div>
          ))}
        </div>
      </Block>
    </>
  );
}

// ------------------------------------------------------------------ ask

function Ask({ symbol }: { symbol: string }) {
  const aid = useStore((s) => s.accountId);
  const [q, setQ] = useState("");
  const [chat, setChat] = useState<{ q: string; a: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  // Braces: newer Chrome returns a Promise from scrollIntoView, which React would treat as a cleanup.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [chat, busy]);

  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    const question = q.trim();
    if (!question || busy) return;
    setBusy(true);
    setQ("");
    try {
      const r = await post<{ answer: string }>(`/${aid}/analysis/${encodeURIComponent(symbol)}/ask`, { question });
      setChat((c) => [...c, { q: question, a: r.answer }]);
    } catch (err) {
      setChat((c) => [...c, { q: question, a: (err as Error).message }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {chat.length === 0 && !busy ? (
          <div className="pt-6 text-center">
            <p className="text-sm font-medium">Ask anything about {symbol}</p>
            <p className="mt-1 text-xs text-muted">The AI answers from the current analysis and your open trades.</p>
          </div>
        ) : (
          <div className="space-y-5">
            {chat.map((m, i) => (
              <div key={i}>
                <p className="ml-auto w-fit max-w-[85%] rounded-lg bg-raised px-3 py-2 text-sm">{m.q}</p>
                <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-fg/90">{m.a}</p>
              </div>
            ))}
            {busy && <div className="flex items-center gap-2 text-xs text-muted"><Spinner className="size-3.5" /> Thinking…</div>}
          </div>
        )}
        <div ref={end} />
      </div>
      <form onSubmit={ask} className="shrink-0 border-t border-line p-3">
        <div className="flex h-9 items-center gap-2 rounded-md border border-line bg-raised pl-3 pr-1 focus-within:border-faint">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={`e.g. Is a buy on ${symbol} safe right now?`}
            className="h-full w-full bg-transparent text-sm outline-none placeholder:text-faint"
          />
          <button disabled={busy || !q.trim()} title="Send" className="grid size-7 shrink-0 place-items-center rounded bg-fg text-bg disabled:opacity-30">
            <Send className="size-3.5" />
          </button>
        </div>
      </form>
    </div>
  );
}
