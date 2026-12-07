import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { DEMO, MOCK_ACCOUNT, MOCK_POSITIONS, QUOTES } from "./mockData";
import { useStore, type Tick } from "./store";

const shown = new Set<string>();

/** One WebSocket per account; pushes ticks, positions, account equity and live AI updates. */
export function useLive(accountId: number | null, symbols: string[]) {
  const qc = useQueryClient();
  const wsRef = useRef<WebSocket | null>(null);
  const symsRef = useRef(symbols);
  symsRef.current = symbols;
  const key = symbols.join(",");

  useEffect(() => {
    if (!accountId) return;
    if (DEMO) {
      // public demo: no server, so move the sample quotes a little every second
      const { applySnapshot, setLive } = useStore.getState();
      setLive(true);
      const drift: Record<string, number> = {};
      const tick = () => {
        const ticks: Record<string, Tick> = {};
        for (const [sym, q] of Object.entries(QUOTES)) {
          drift[sym] = Math.max(-25, Math.min(25, (drift[sym] ?? 0) + (Math.random() - 0.5) * 4));
          const bid = Number((q.bid * (1 + drift[sym] / 100000)).toFixed(q.digits));
          ticks[sym] = [bid, Number((bid + q.spread).toFixed(q.digits)), Date.now()];
        }
        applySnapshot({ ticks, positions: MOCK_POSITIONS, orders: [], account: MOCK_ACCOUNT.info });
      };
      tick();
      const id = setInterval(tick, 1000);
      return () => clearInterval(id);
    }
    let closed = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout>;
    const { applySnapshot, setLive } = useStore.getState();

    const open = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${location.host}/api/ws/${accountId}`);
      wsRef.current = ws;
      ws.onopen = () => {
        retry = 0;
        setLive(true);
        ws.send(JSON.stringify({ type: "subscribe", symbols: symsRef.current }));
      };
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === "snapshot") {
          applySnapshot(msg);
          for (const n of msg.notices ?? []) {
            if (shown.has(n.id)) continue;
            shown.add(n.id);
            (n.level === "error" ? toast.error : toast.success)(n.text, { duration: 10000 });
          }
        } else if (msg.type === "ai_analysis" && msg.symbol && msg.data) {
          // Quietly update browser TanStack Query cache
          qc.setQueryData(["analysis", "ai", accountId, msg.symbol], msg.data);
          qc.setQueryData(["analysis", "base", accountId, msg.symbol], msg.data);
          qc.invalidateQueries({ queryKey: ["ai-worker"] });
          qc.invalidateQueries({ queryKey: ["ai-model"] });
        }
      };
      ws.onclose = (e) => {
        setLive(false);
        if (closed || e.code === 4401 || e.code === 4404) return;
        timer = setTimeout(open, Math.min(1000 * 2 ** retry++, 15000));
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(timer);
      wsRef.current?.close();
      setLive(false);
    };
  }, [accountId]);

  useEffect(() => {
    const ws = wsRef.current;
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "subscribe", symbols }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
}
