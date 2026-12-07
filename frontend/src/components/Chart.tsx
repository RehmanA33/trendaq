import { useQuery } from "@tanstack/react-query";
import {
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  HistogramSeries,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { api, type Candle } from "../api";
import { useSettings, useSymbolInfo } from "../queries";
import { useStore } from "../store";
import { Seg, Spinner } from "../ui";

const TFS = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"] as const;
type TF = (typeof TFS)[number];
const TF_SEC: Record<TF, number> = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400, D1: 86400 };
const TF_LABEL: Record<TF, string> = { M1: "1m", M5: "5m", M15: "15m", M30: "30m", H1: "1h", H4: "4h", D1: "1D" };
const isTF = (v: unknown): v is TF => TFS.includes(v as TF);
const css = (v: string) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

export default function Chart({ symbol }: { symbol: string }) {
  const aid = useStore((s) => s.accountId);
  // Chart is free to switch, but every load (and every Apply in Analysis settings) starts on the saved analysis timeframe.
  const saved = useSettings().data?.analysis_tf;
  const [tf, setTf] = useState<TF>(isTF(saved) ? saved : "M5");
  useEffect(() => {
    if (isTF(saved)) setTf(saved);
  }, [saved]);
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const candles = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volume = useRef<ISeriesApi<"Histogram"> | null>(null);
  const last = useRef<{ time: number; open: number; high: number; low: number; close: number } | null>(null);
  const lines = useRef<IPriceLine[]>([]);
  const info = useSymbolInfo(symbol);
  const q = useQuery({
    queryKey: ["candles", aid, symbol, tf],
    queryFn: () => api<{ candles: Candle[] }>(`/${aid}/candles?symbol=${encodeURIComponent(symbol)}&tf=${tf}&count=600`),
    enabled: !!aid,
    staleTime: 30000,
  });

  // create once
  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: css("--color-muted"), fontFamily: "Inter, sans-serif", fontSize: 13, attributionLogo: false },
      grid: { vertLines: { color: "rgba(17,17,22,0.04)" }, horzLines: { color: "rgba(17,17,22,0.04)" } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.1, bottom: 0.18 } },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, rightOffset: 6 },
    });
    candles.current = c.addSeries(CandlestickSeries, {
      upColor: css("--color-buy"), downColor: css("--color-sell"),
      wickUpColor: css("--color-buy"), wickDownColor: css("--color-sell"), borderVisible: false,
    });
    volume.current = c.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.86, bottom: 0 } });
    chart.current = c;
    return () => {
      c.remove();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const d = info.data?.digits;
    if (d != null) candles.current?.applyOptions({ priceFormat: { type: "price", precision: d, minMove: 1 / 10 ** d } });
  }, [info.data?.digits]);

  // data
  useEffect(() => {
    const rows = q.data?.candles;
    if (!rows || !candles.current) return;
    const bars = rows.map(([t, o, h, l, c]) => ({ time: t as UTCTimestamp, open: o, high: h, low: l, close: c }));
    candles.current.setData(bars);
    volume.current?.setData(rows.map(([t, o, , , c, v]) => ({ time: t as UTCTimestamp, value: v, color: c >= o ? "rgba(15,157,110,0.22)" : "rgba(224,65,79,0.22)" })));
    last.current = bars.length ? { ...bars[bars.length - 1], time: bars[bars.length - 1].time as number } : null;
    chart.current?.timeScale().scrollToRealTime();
  }, [q.data]);

  // live last bar from ticks
  useEffect(() => {
    return useStore.subscribe((s, p) => {
      const t = s.ticks[symbol];
      if (!t || t === p.ticks[symbol] || !last.current || !candles.current) return;
      const bid = t[0];
      const bucket = Math.floor(t[2] / 1000 / TF_SEC[tf]) * TF_SEC[tf];
      const lb = last.current;
      const bar = bucket > lb.time
        ? { time: bucket, open: bid, high: bid, low: bid, close: bid }
        : { ...lb, high: Math.max(lb.high, bid), low: Math.min(lb.low, bid), close: bid };
      last.current = bar;
      candles.current.update({ ...bar, time: bar.time as UTCTimestamp });
    });
  }, [symbol, tf]);

  // position lines
  const positions = useStore((s) => s.positions);
  const orders = useStore((s) => s.orders);
  useEffect(() => {
    const series = candles.current;
    if (!series) return;
    lines.current.forEach((l) => series.removePriceLine(l));
    lines.current = [];
    for (const p of positions.filter((x) => x.symbol === symbol)) {
      const col = p.side === "buy" ? css("--color-buy") : css("--color-sell");
      lines.current.push(series.createPriceLine({ price: p.price_open, color: col, lineWidth: 1, lineStyle: LineStyle.Solid, title: `${p.side.toUpperCase()} ${p.volume}` }));
      if (p.tp) lines.current.push(series.createPriceLine({ price: p.tp, color: css("--color-buy"), lineWidth: 1, lineStyle: LineStyle.Dashed, title: "TP" }));
      if (p.sl) lines.current.push(series.createPriceLine({ price: p.sl, color: css("--color-sell"), lineWidth: 1, lineStyle: LineStyle.Dashed, title: "SL" }));
    }
    // pending limit/stop orders: dotted line at the order price
    for (const o of orders.filter((x) => x.symbol === symbol)) {
      const col = o.side === "buy" ? css("--color-buy") : css("--color-sell");
      lines.current.push(series.createPriceLine({ price: o.price, color: col, lineWidth: 1, lineStyle: LineStyle.Dotted, title: `${o.side.toUpperCase()} ${o.kind.toUpperCase()} ${o.volume}` }));
    }
  }, [positions, orders, symbol]);

  return (
    <div className="relative h-full">
      <div className="absolute left-2 top-2 z-10 flex items-center gap-2">
        <Seg value={tf} onChange={setTf} options={TFS.map((t) => ({ value: t, label: t === saved ? <span title="Analysis timeframe">{TF_LABEL[t]}<span className="ml-1 inline-block size-1 rounded-full bg-gold align-middle" /></span> : TF_LABEL[t] }))} />
        {q.isFetching && <Spinner className="size-3.5" />}
      </div>
      <div ref={box} className="h-full" />
    </div>
  );
}