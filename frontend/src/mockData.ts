import type { Account, Analysis, Candle, ClosedTrade, Position, SymbolInfo } from "./api";

/** Public demo build (VITE_DEMO=1): no backend, sample data only, no trading. */
export const DEMO = import.meta.env.VITE_DEMO === "1";
export const DEMO_MSG = "Demo mode: sample data only. Install Trendaq and connect your own Exness account to trade.";

/** Sample bid / spread / digits / description per symbol. */
export const QUOTES: Record<string, { bid: number; spread: number; digits: number; desc: string; prev: number }> = {
  XAUUSD: { bid: 2724.8, spread: 0.3, digits: 2, desc: "Gold vs US Dollar", prev: 2715.0 },
  BTCUSD: { bid: 88520.0, spread: 12, digits: 2, desc: "Bitcoin vs US Dollar", prev: 88000.0 },
  EURUSD: { bid: 1.0552, spread: 0.0001, digits: 5, desc: "Euro vs US Dollar", prev: 1.0531 },
  XAGUSD: { bid: 31.42, spread: 0.02, digits: 3, desc: "Silver vs US Dollar", prev: 31.18 },
  USOIL: { bid: 71.35, spread: 0.03, digits: 2, desc: "Crude Oil WTI", prev: 71.9 },
  US30: { bid: 44210.0, spread: 2, digits: 1, desc: "Dow Jones 30 Index", prev: 44105.0 },
};

export const MOCK_ACCOUNT: Account = {
  id: 1,
  login: 12345678,
  server: "Exness-MT5Trial8",
  label: "Exness Demo #12345678",
  mode: "demo",
  status: "connected",
  error: null,
  algo_trading: true,
  info: {
    login: 12345678,
    name: "Quant Scalper",
    server: "Exness-MT5Trial8",
    company: "Exness Technologies Ltd",
    currency: "USD",
    balance: 10000.0,
    equity: 10245.5,
    margin: 150.0,
    margin_free: 9850.0,
    margin_level: 6830.33,
    profit: 245.5,
    leverage: 200,
    trade_mode: 0,
  },
};

export const MOCK_POSITIONS: Position[] = [
  {
    ticket: 948102,
    symbol: "XAUUSD",
    side: "buy",
    volume: 0.01,
    price_open: 2721.5,
    price_current: 2724.8,
    sl: 2718.0,
    tp: 2734.0,
    profit: 33.0,
    swap: 0,
    time: Math.floor(Date.now() / 1000) - 1800,
  },
];

export const MOCK_HISTORY: ClosedTrade[] = [
  {
    position: 948011,
    symbol: "XAUUSD",
    side: "buy",
    volume: 0.02,
    open_price: 2715.0,
    close_price: 2728.5,
    profit: 270.0,
    open_time: Math.floor(Date.now() / 1000) - 7200,
    close_time: Math.floor(Date.now() / 1000) - 3600,
  },
  {
    position: 947890,
    symbol: "BTCUSD",
    side: "sell",
    volume: 0.01,
    open_price: 89200.0,
    close_price: 88700.0,
    profit: 50.0,
    open_time: Math.floor(Date.now() / 1000) - 14400,
    close_time: Math.floor(Date.now() / 1000) - 10800,
  },
];

export function getMockCandles(symbol: string, tf: string = "M5", count: number = 200): { candles: Candle[] } {
  const q = QUOTES[symbol];
  const base = q ? q.bid : 2700.0;
  const stepSec = tf === "M1" ? 60 : tf === "M5" ? 300 : tf === "M15" ? 900 : tf === "H1" ? 3600 : 300;
  const now = Math.floor(Date.now() / 1000);
  const start = now - count * stepSec;
  const candles: Candle[] = [];

  let cur = base;
  for (let i = 0; i < count; i++) {
    const t = start + i * stepSec;
    const wave = Math.sin(i / 10) * (base * 0.003);
    const noise = (Math.random() - 0.48) * (base * 0.002);
    const o = cur;
    const c = o + wave * 0.2 + noise;
    const h = Math.max(o, c) + Math.random() * (base * 0.001);
    const l = Math.min(o, c) - Math.random() * (base * 0.001);
    candles.push([t, o, h, l, c, Math.floor(100 + Math.random() * 500)]);
    cur = c;
  }
  // shift the random walk so the last close matches the mock quote
  const last = q ? q.bid : cur;
  const k = last - cur;
  const dg = q ? q.digits : 2;
  const r2 = (x: number) => Number((x + k).toFixed(dg));
  return { candles: candles.map(([t, o, h, l, c, v]) => [t, r2(o), r2(h), r2(l), r2(c), v] as Candle) };
}

export function getMockSymbolInfo(symbol: string): SymbolInfo {
  const q = QUOTES[symbol] ?? QUOTES.XAUUSD;
  return {
    name: symbol,
    description: q.desc,
    digits: q.digits,
    point: 10 ** -q.digits,
    volume_min: 0.01,
    volume_max: 50.0,
    volume_step: 0.01,
    stops_level: 0,
    bid: q.bid,
    ask: Number((q.bid + q.spread).toFixed(q.digits)),
    prev_close: q.prev,
    ppu_lot: symbol === "XAUUSD" ? 100 : symbol === "EURUSD" ? 100000 : 1,
  };
}

export function getMockAnalysis(symbol: string): Analysis {
  const isGold = symbol === "XAUUSD";
  const price = isGold ? 2724.8 : 88520.0;
  return {
    symbol,
    price,
    ai_configured: true,
    ai_error: null,
    atr: 2.5,
    config: {
      tf: "M5",
      target_usd: 1.5,
      target_pips: 15,
      pip_size: 0.1,
      tp_dist: 1.5,
      lot: 0.01,
      pip_value: 0.1,
      target_money: 1.5,
      balance_pct: 0.015,
      currency: "USD",
    },
    stations: {
      origin: { name: "Asian Low", price: isGold ? 2718.5 : 88100.0, side: "sell" },
      destination: { name: "5m Swing High (BSL)", price: isGold ? 2734.0 : 89200.0, side: "buy" },
      progress_pct: 65,
      remaining_pips: 9.2,
    },
    yesterday: {
      date: "2026-11-04",
      open: 2712.0,
      high: 2730.0,
      low: 2708.5,
      close: 2722.0,
      change: 10.0,
      change_pct: 0.37,
      direction: "up",
      range: 21.5,
      character: "Bullish expansion after London liquidity sweep",
      sessions: [
        { name: "Asia", open: 2712.0, close: 2715.5, high: 2716.0, low: 2710.0, move: 3.5 },
        { name: "London", open: 2715.5, close: 2723.7, high: 2730.0, low: 2714.0, move: 8.2 },
        { name: "New York", open: 2723.7, close: 2722.0, high: 2726.0, low: 2719.0, move: -1.7 },
      ],
      liquidity: ["Asian Low swept @ London Open", "PDH untested"],
    },
    trends: [
      { tf: "M5", label: "5 min", role: "entry", trend: "bullish", strength: 0.85, reason: "Higher highs and higher lows holding" },
    ],
    overall: { trend: "bullish" },
    strategy: {
      bias: "bullish",
      bias_tf: "M5",
      bias_reason: "Displacement candle after a 5m CHoCH",
      zone: "discount",
      killzone: "London Open",
      dealing_range: { high: 2730.0, low: 2718.0, eq: 2724.0 },
      levels: [
        { name: "5m Swing High", price: 2734.0, side: "buy" },
        { name: "5m Swing Low", price: 2718.5, side: "sell" },
      ],
      stations: {
        origin: { name: "Asian Low", price: isGold ? 2718.5 : 88100.0, side: "sell" },
        destination: { name: "5m Swing High (BSL)", price: isGold ? 2734.0 : 89200.0, side: "buy" },
        progress_pct: 65,
        remaining_pips: 9.2,
      },
      setup: {
        side: "buy",
        state: "waiting_retrace",
        score: 88,
        entry_top: 2722.0,
        entry_bottom: 2720.5,
        entry: 2721.0,
        sl: 2717.5,
        tp: 2734.0,
        rr: 3.71,
        sweep: { level: "Asian Low", price: 2718.5, extreme: 2718.2, time: Math.floor(Date.now() / 1000) - 3600 },
        choch: { kind: "CHoCH", level: 2722.5, time: Math.floor(Date.now() / 1000) - 2400 },
        zone: { kind: "FVG", top: 2722.0, bottom: 2720.5, poi_type: "Extreme POI" },
        checks: {
          named_liquidity: true,
          idm_swept: true,
          choch: true,
          displacement: true,
          fvg: true,
          ote: true,
          premium_discount: true,
          killzone: true,
          in_zone: false,
        },
      },
    },
    context: {
      price,
      today: { high: 2728.5, low: 2718.2, range: 10.3, position_pct: 64 },
      adr: 25.0,
      adr_used_pct: 41.2,
      extended: false,
      window_position_pct: 64,
      where: "middle",
      supports: [2721.0, 2718.5, 2715.0],
      resistances: [2728.5, 2734.0, 2740.0],
      momentum: { state: "up", net_atr: 1.8, up_candles: 7, of: 10, streak: 3, streak_dir: "up", volume_ratio: 1.2 },
      last_candle: { bull_rejection: true, bear_rejection: false },
      buy: { zone: [2720.5, 2722.0] },
      sell: { zone: [2732.0, 2734.0] },
    },
    ai: {
      age: 12,
      score: {
        value: 7.8,
        parts: [
          { pillar: "fundamental", score: 1.2, contribution: 1.1 },
          { pillar: "technical", score: 1.8, contribution: 1.6 },
          { pillar: "symbol_news", score: 0.5, contribution: 0.4 },
          { pillar: "market_news", score: 0.8, contribution: 0.7 },
          { pillar: "geopolitics", score: 1.0, contribution: 0.9 },
        ],
      },
      verdict: {
        action: "WAIT",
        confidence: 84,
        entry_quality: "wait",
        wait_for: "Let price retrace to the 2721.00 discount zone (pullback setup)",
        reason: "Gold has swept the Asian low liquidity and the target is the 5m swing high (2734.00). Entering now adds risk; wait for a pullback to the 2721 extreme FVG POI.",
        key_risk: "A candle close below 2717.50 invalidates the bullish structure.",
        levels: {
          is_limit: true,
          limit_type: "BUY LIMIT",
          entry: 2721.0,
          sl: 2717.5,
          tp: 2734.0,
          tp_pips: 130.0,
          sl_pips: 35.0,
          rr: 3.71,
          tp_usd: 13.0,
          sl_usd: 3.5,
          lot: 0.01,
        },
      },
      chart_read: "After a strong bullish displacement candle price is pausing near 2725, with an open FVG below.",
      yesterday: {
        bias: "bullish",
        summary: "Gold swept the low yesterday and expanded steadily higher.",
        drivers: ["Middle East geopolitical tension", "Lower US Treasury yields"],
      },
      pillars: {
        fundamental: { impact: "positive", score: 1.2, reason: "Rate cut expectations support gold.", evidence: ["M1"] },
        technical: { impact: "positive", score: 1.8, reason: "Asian Low sweep + clean 5m CHoCH with high displacement volume.", evidence: ["T1"] },
        symbol_news: { impact: "positive", score: 0.5, reason: "Physical gold demand is strong in the London session.", evidence: ["S1"] },
        market_news: { impact: "neutral", score: 0.0, reason: "The dollar index is range-bound.", evidence: ["M2"] },
        geopolitics: { impact: "positive", score: 1.0, reason: "Safe-haven flows support gold.", evidence: ["G1"] },
      },
      outlook: {
        bias: "bullish",
        summary: "The 2734 swing high liquidity is the likely target in the next sessions.",
        events: [],
      },
      strategy_review: {
        decision: "TAKE",
        reason: "The SMC setup is solid; enter only on a pullback into the discount POI.",
      },
      positions_advice: [
        { ticket: 948102, action: "HOLD", reason: "The trade is in good profit; hold toward the 2734 target." },
      ],
      calendar: { upcoming: [], recent: [] },
      headlines: {},
      generated_at: Math.floor(Date.now() / 1000) - 12,
    },
  };
}

/** Sample analysis for a symbol other than XAUUSD: technical numbers scaled to its price, no AI answer. */
function otherAnalysis(sym: string): Analysis {
  const a = getMockAnalysis("XAUUSD");
  const q = QUOTES[sym] ?? QUOTES.XAUUSD;
  const k = q.bid / QUOTES.XAUUSD.bid;
  const s = (x: number) => Number((x * k).toFixed(q.digits));
  const c = a.context;
  return {
    ...a,
    symbol: sym,
    price: q.bid,
    stations: null,
    yesterday: null,
    strategy: { ...a.strategy, setup: null, stations: null, levels: [] },
    context: {
      ...c,
      price: q.bid,
      today: { ...c.today, high: s(c.today.high), low: s(c.today.low), range: s(c.today.range) },
      supports: c.supports.map(s),
      resistances: c.resistances.map(s),
    },
    ai: null,
    ai_error: "The demo includes a sample AI analysis for XAUUSD only. Open XAUUSD to see it.",
  };
}

const DEMO_SETTINGS = {
  watchlist: ["XAUUSD", "BTCUSD", "EURUSD", "XAGUSD", "USOIL", "US30"],
  analysis_tf: "M5",
  target_usd: 5,
  ai_key_set: true,
  ai_key_own: true,
  ai_key_last4: "demo",
  ai_mode: "free",
  ai_model: "",
  ai_fallback: true,
};

export function getMockFallback<T>(path: string, method = "GET"): T | undefined {
  if (!import.meta.env.DEV && !DEMO) return undefined;
  if (method !== "GET") return path === "/settings" ? (DEMO_SETTINGS as T) : undefined;
  if (path === "/ai/worker") {
    return { running: false, interval_min: 5, symbols: 6, last_cycle: null, last_done: 0, last_note: null, usage: null } as T;
  }
  if (path === "/ai/model") return { ok: true, model: "auto (best free model)" } as T;
  if (path.startsWith("/ai/models")) return { models: [], recommended: "" } as T;
  if (path === "/accounts" || path.startsWith("/accounts?")) {
    return {
      accounts: [MOCK_ACCOUNT],
      slots_total: 1,
      slots_free: 0,
    } as T;
  }
  if (path.includes("/symbols/search")) {
    const q = decodeURIComponent(path.split("q=")[1] ?? "").toLowerCase();
    const results = Object.entries(QUOTES)
      .filter(([name, x]) => (name + x.desc).toLowerCase().includes(q))
      .map(([name, x]) => ({ name, description: x.desc }));
    return { results } as T;
  }
  if (path.includes("/watchlist")) {
    return { symbols: ["XAUUSD", "BTCUSD", "EURUSD", "XAGUSD", "USOIL", "US30"] } as T;
  }
  if (path.includes("/candles")) {
    const symMatch = path.match(/symbol=([^&]+)/);
    const tfMatch = path.match(/tf=([^&]+)/);
    const sym = symMatch ? decodeURIComponent(symMatch[1]) : "XAUUSD";
    const tf = tfMatch ? tfMatch[1] : "M5";
    return getMockCandles(sym, tf, 200) as T;
  }
  if (path.includes("/symbol/")) {
    const parts = path.split("/symbol/");
    const raw = parts[1] ? parts[1].split("?")[0].split("/")[0] : "XAUUSD";
    const sym = decodeURIComponent(raw);
    return getMockSymbolInfo(sym) as T;
  }
  if (path.includes("/analysis/")) {
    const parts = path.split("/analysis/");
    const raw = parts[1] ? parts[1].split("?")[0].split("/")[0] : "XAUUSD";
    const sym = decodeURIComponent(raw);
    return (sym === "XAUUSD" ? getMockAnalysis(sym) : otherAnalysis(sym)) as T;
  }
  if (path.includes("/history")) {
    return {
      trades: MOCK_HISTORY,
      summary: { count: 2, profit: 320.0, wins: 2, losses: 0, win_rate: 100 },
    } as T;
  }
  if (path === "/settings") return DEMO_SETTINGS as T;
  if (path === "/auth/me") {
    return { ok: true, user: { id: 1, username: DEMO ? "demo" : "dev_trader" } } as T;
  }
  return undefined;
}
