import { DEMO, DEMO_MSG, getMockFallback } from "./mockData";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (fn: () => void) => (onUnauthorized = fn);

export async function api<T = unknown>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, ...rest } = init ?? {};
  if (DEMO) {
    // public demo: no backend at all, sample data only
    const fb = getMockFallback<T>(path, rest.method ?? "GET");
    if (fb !== undefined) return fb;
    throw new ApiError(400, DEMO_MSG);
  }
  try {
    const res = await fetch(`/api${path}`, {
      credentials: "same-origin",
      ...rest,
      headers: { "X-Trendaq": "1", ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...rest.headers },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
    if (res.status === 401 && !path.startsWith("/auth/login")) {
      const fb = getMockFallback<T>(path);
      if (fb !== undefined) return fb;
      onUnauthorized();
    }
    const body = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
    if (!res.ok) {
      const fb = getMockFallback<T>(path);
      if (fb !== undefined) return fb;
      const d = body?.detail;
      const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join(", ") : `Error ${res.status}`;
      throw new ApiError(res.status, msg);
    }
    if (path.startsWith("/accounts") && Array.isArray((body as any)?.accounts) && (body as any).accounts.length === 0) {
      const fb = getMockFallback<T>(path);
      if (fb !== undefined) return fb;
    }
    return body as T;
  } catch (err) {
    const fb = getMockFallback<T>(path);
    if (fb !== undefined) return fb;
    throw err;
  }
}

export const post = <T = unknown>(path: string, json?: unknown) => api<T>(path, { method: "POST", json: json ?? {} });

// ---------------------------------------------------------------- types

export interface AccountInfo {
  login: number;
  name: string;
  server: string;
  company: string;
  currency: string;
  balance: number;
  equity: number;
  margin: number;
  margin_free: number;
  margin_level: number;
  profit: number;
  leverage: number;
  trade_mode: number;
}

export interface Account {
  id: number;
  login: number;
  server: string;
  label: string;
  status: "connecting" | "connected" | "error";
  error: string | null;
  mode: "demo" | "live";
  algo_trading: boolean;
  info: AccountInfo | null;
}

export interface Position {
  ticket: number;
  symbol: string;
  side: "buy" | "sell";
  volume: number;
  price_open: number;
  price_current: number;
  sl: number;
  tp: number;
  profit: number;
  swap: number;
  time: number;
}

/** A pending (not yet filled) order, e.g. a BUY LIMIT waiting for price to come down. */
export interface PendingOrder {
  ticket: number;
  symbol: string;
  side: "buy" | "sell";
  kind: "limit" | "stop";
  volume: number;
  price: number;
  sl: number;
  tp: number;
  time: number;
}

export interface SymbolInfo {
  name: string;
  description: string;
  digits: number;
  point: number;
  volume_min: number;
  volume_max: number;
  volume_step: number;
  stops_level: number;
  bid: number;
  ask: number;
  prev_close: number | null;
  ppu_lot: number | null;
}

export interface Settings {
  watchlist: string[];
  analysis_tf: TF;
  target_usd: number;
  ai_key_set: boolean;
  ai_key_own: boolean;
  ai_key_last4: string | null;
  ai_key?: string; // write-only: sent when saving a new key ("" = back to the server's key)
  ai_mode: "free" | "paid";
  ai_model: string;
  ai_fallback: boolean;
}

export interface AIModelChoice {
  id: string;
  name: string;
  free: boolean;
  context: number;
  per_analysis: number; // rough $ of one analysis
  recommended: boolean;
}

export interface AIKeyInfo {
  ok: boolean;
  free_used?: number | null;
  free_limit?: number | null;
  credit_left?: number | null;
  error?: string;
  provider?: string;
  remaining_tokens?: string | number | null;
  limit_tokens?: string | number | null;
  remaining_requests?: string | number | null;
  limit_requests?: string | number | null;
}

export type Candle = [number, number, number, number, number, number];

export type Impact = "positive" | "negative" | "neutral" | "warning";

export interface Trend {
  trend: "bullish" | "bearish" | "range";
  strength: number;
  reason: string;
}

export interface Setup {
  side: "buy" | "sell";
  state: "in_zone" | "waiting_retrace" | "trap_watch";
  score: number;
  entry_top: number;
  entry_bottom: number;
  entry: number;
  sl: number;
  tp: number;
  rr: number;
  sweep: { level: string; price: number; extreme: number; time: number };
  choch: { kind: string; level: number; time: number };
  zone: { kind: string; top: number; bottom: number; poi_type?: string };
  checks: Record<string, boolean | string | null | undefined>;
  idm?: { price: number; swept: boolean; time: number } | null;
}

export interface StationPoint {
  name: string;
  price: number;
  side?: string;
}

export interface StationJourney {
  origin: StationPoint;
  destination: StationPoint;
  progress_pct: number;
  remaining_pips: number;
}

export interface CalEvent {
  title: string;
  currency: string;
  impact: string;
  time: number;
  forecast?: string;
  previous?: string;
  actual?: string;
}

export type TF = "M5" | "M15" | "M30" | "H1" | "H2" | "H4" | "D1" | "W1";
export type PillarKey = "fundamental" | "technical" | "symbol_news" | "market_news" | "geopolitics";
export type CalEventId = CalEvent & { id: string };

export interface AnalysisConfig {
  tf: TF;
  target_usd: number;
  target_pips: number;
  pip_size: number;
  tp_dist: number;
  lot: number;
  pip_value: number;
  target_money: number;
  balance_pct: number | null;
  currency: string;
}

export interface LocationContext {
  price: number;
  today: { high: number; low: number; range: number; position_pct: number };
  adr: number | null;
  adr_used_pct: number | null;
  extended: boolean;
  window_position_pct: number;
  where: "near_low" | "near_high" | "middle";
  supports: number[];
  resistances: number[];
  momentum: { state: "strong_up" | "up" | "flat" | "down" | "strong_down"; net_atr: number; up_candles: number; of: number; streak: number; streak_dir: string; volume_ratio: number | null };
  last_candle: { bull_rejection: boolean; bear_rejection: boolean };
  buy: { zone: [number, number] };
  sell: { zone: [number, number] };
}

export interface TfFacts {
  tf: TF;
  label: string;
  atr_pips: number;
  target_x_atr: number | null;
  trend: Trend["trend"];
  trend_reason: string;
  range?: { high: number; low: number; eq: number; size_pips: number; price_position_pct: number; zone: "premium" | "discount" };
}

export interface Horizon {
  timeframes: TfFacts[];
  recent_range: { days: number; high: number; low: number; size_pips: number; size_x_avg_day: number | null; price_position_pct: number; high_tests: number; low_tests: number } | null;
}

/** The AI's step-by-step read: which timeframes it used, market state, bias, draw, obstacle, news. */
export interface AIPlan {
  timeframes?: { trend?: string; levels?: string; entry?: string; why?: string };
  market_state?: "trend_up" | "trend_down" | "range" | "unclear";
  state_reason?: string;
  bias?: "bullish" | "bearish" | "none";
  draw?: { name?: string; price?: number | null };
  obstacle?: { name?: string; price?: number | null };
  invalidation?: number | null;
  news?: { phase?: "none" | "before" | "after"; note?: string };
}

export interface TodaySignal {
  id: number;
  ts: number;
  side: "buy" | "sell";
  kind: string;
  levels: { entry: number; sl: number; tp: number; tp_usd: number | null; sl_usd: number | null; lot: number; is_limit?: boolean } | null;
  reason: string | null;
  status: "waiting" | "running" | "tp_hit" | "sl_hit" | "replaced";
  valid: boolean;
  filled_ts: number | null;
  closed_ts: number | null;
}

export interface Analysis {
  symbol: string;
  horizon?: Horizon;
  today_signal?: TodaySignal | null;
  price: number;
  config: AnalysisConfig;
  yesterday: {
    date: string;
    open: number;
    high: number;
    low: number;
    close: number;
    change: number;
    change_pct: number;
    direction: "up" | "down";
    range: number;
    character: string;
    liquidity: string[];
    sessions: { name: string; open: number; close: number; high: number; low: number; move: number }[];
  } | null;
  trends: (Trend & { tf: TF; label: string; role: "entry" | "context" })[];
  overall: { trend: Trend["trend"] };
  stations?: StationJourney | null;
  strategy: {
    setup: Setup | null;
    bias: string;
    bias_tf: TF;
    bias_reason?: string;
    zone: "premium" | "discount" | null;
    killzone: string | null;
    dealing_range: { high: number; low: number; eq: number } | null;
    levels: { name: string; price: number; side: string }[];
    stations?: StationJourney | null;
  };
  context: LocationContext;
  atr: number;
  ai_configured: boolean;
  ai_error: string | null;
  ai: null | {
    plan?: AIPlan;
    stale?: string | null;
    yesterday?: { bias: "bullish" | "bearish" | "neutral"; summary: string; drivers?: string[] };
    pillars: Record<PillarKey, { impact: Impact; score?: number; reason: string; evidence?: string[] }>;
    outlook?: {
      bias: "bullish" | "bearish" | "neutral";
      summary: string;
      events?: { id: string; if_higher: string; if_lower: string; volatility: "low" | "medium" | "high" }[];
    };
    strategy_review?: { decision: "TAKE" | "SKIP" | "NO_SETUP"; reason: string };
    chart_read?: string;
    limit_plan?: {
      side: "BUY" | "SELL"; limit_type: string; entry: number; sl: number; tp: number; rr: number; lot: number;
      tp_usd: number | null; sl_usd: number | null; reason: string;
    } | null;
    positions_advice?: {
      ticket: number; action: "HOLD" | "CLOSE" | "MOVE_SL" | "MOVE_TP" | "MOVE_BOTH"; reason: string;
      new_sl?: number | null; new_tp?: number | null;
    }[];
    verdict: {
      action: "BUY" | "SELL" | "WAIT";
      confidence: number;
      reason: string;
      key_risk: string;
      entry_quality?: "good" | "wait" | "bad";
      status?: "TRADE" | "PENDING" | "TRAP_WATCH" | "WAIT";
      change_reason?: string;
      trigger?: number | null;
      wait_for?: string;
      blocked?: { kind: "news" | "rr" | "setup"; note: string; action: "BUY" | "SELL"; status: string } | null;
      sl?: number | null;
      sl_reason?: string;
      tp?: number | null;
      tp_reason?: string;
      levels: null | {
        entry: number; sl: number; tp: number; tp_pips: number; sl_pips: number;
        rr: number | null; tp_usd: number | null; sl_usd: number | null; lot: number;
        is_limit?: boolean; limit_type?: "BUY LIMIT" | "SELL LIMIT" | "BUY STOP" | "SELL STOP" | null;
        sl_source?: "ai" | "strategy"; sl_note?: string | null; sl_bigger_than_tp?: boolean;
        tp_source?: "ai" | "target"; tp_note?: string | null;
      };
    };
    score: { value: number; parts: { pillar: PillarKey; score: number; contribution: number }[] };
    calendar: { upcoming: CalEventId[]; recent: CalEvent[] };
    headlines: Record<string, { title: string; source: string }>;
    generated_at: number;
    age: number;
    usage?: {
      provider?: string;
      model?: string;
      total_tokens?: number;
      prompt_tokens?: number;
      completion_tokens?: number;
      remaining_tokens?: string | number | null;
      limit_tokens?: string | number | null;
      remaining_requests?: string | number | null;
      limit_requests?: string | number | null;
    } | null;
  };
}

export interface ClosedTrade {
  position: number;
  symbol: string;
  side: "buy" | "sell";
  volume: number;
  open_time: number | null;
  open_price: number | null;
  close_time: number;
  close_price: number;
  profit: number;
}

