import { create } from "zustand";
import type { AccountInfo, PendingOrder, Position } from "./api";

export interface MarginInfo {
  per_lot: number;
  leverage: number;
  account_leverage: number;
  hmr: { active: { leverage: number; until: number } | null; next: { leverage: number; start: number; end: number } | null };
}
import { MOCK_ACCOUNT } from "./mockData";

export type Tick = [bid: number, ask: number, ms: number];

const saved = (k: string) => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const save = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* private mode */
  }
};

export type OrderKind = "market" | "limit";

export interface TradeDraft {
  tp?: number | null;
  sl?: number | null;
  lot?: number;
  kind?: OrderKind;
  price?: number | null;
  nonce: number;
}

export interface User {
  id: number;
  username: string;
}

interface State {
  user: User | null;
  accountId: number | null;
  symbol: string | null;
  ticks: Record<string, Tick>;
  positions: Position[];
  orders: PendingOrder[];
  margins: Record<string, MarginInfo>;
  account: AccountInfo | null;
  live: boolean;
  draft: TradeDraft | null;
  setUser: (u: User | null) => void;
  setAccount: (id: number | null) => void;
  setSymbol: (s: string) => void;
  applySnapshot: (s: { ticks: Record<string, Tick>; positions: Position[]; orders?: PendingOrder[]; margins?: Record<string, MarginInfo>; account: AccountInfo | null }) => void;
  setLive: (v: boolean) => void;
  setDraft: (d: Omit<TradeDraft, "nonce">) => void;
}

export const useStore = create<State>((set) => ({
  user: import.meta.env.DEV ? { id: 1, username: "dev_trader" } : null,
  accountId: Number(saved("mt5.account")) || (import.meta.env.DEV ? 1 : null),
  symbol: saved("mt5.symbol") || "XAUUSD",
  ticks: {},
  positions: [],
  orders: [],
  margins: {},
  account: import.meta.env.DEV ? MOCK_ACCOUNT.info : null,
  live: Boolean(import.meta.env.DEV),
  draft: null,
  setUser: (u) => set({ user: u }),
  setAccount: (id) => {
    save("mt5.account", String(id ?? ""));
    set({ accountId: id, ticks: {}, positions: [], orders: [], account: null });
  },
  setSymbol: (s) => {
    save("mt5.symbol", s);
    set({ symbol: s });
  },
  applySnapshot: (s) =>
    set((st) => ({ ticks: { ...st.ticks, ...s.ticks }, positions: s.positions, orders: s.orders ?? [], margins: { ...st.margins, ...(s.margins ?? {}) }, account: s.account ?? st.account })),
  setLive: (v) => set({ live: v }),
  setDraft: (d) => set({ draft: { ...d, nonce: Date.now() } }),
}));
