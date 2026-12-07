export const fmt = (n: number | null | undefined, digits = 2) =>
  n == null || Number.isNaN(n) ? "—" : n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const money = (n: number | null | undefined, ccy = "USD") => {
  if (n == null) return "—";
  const s = Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const sym = ccy === "USD" || ccy === "USC" ? "$" : `${ccy} `;
  return `${n < 0 ? "-" : ""}${sym}${s}`;
};

export const signed = (n: number | null | undefined, digits = 2) =>
  n == null ? "—" : `${n > 0 ? "+" : ""}${fmt(n, digits)}`;

export const pnlClass = (n: number | null | undefined) =>
  n == null || n === 0 ? "text-muted" : n > 0 ? "text-buy" : "text-sell";

export const time = (ts: number | null | undefined) =>
  ts ? new Date(ts * 1000).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";

export const ago = (sec: number) => (sec < 60 ? "just now" : sec < 3600 ? `${Math.floor(sec / 60)} min ago` : `${Math.floor(sec / 3600)} h ago`);

/** Decimal places implied by a volume step, e.g. 0.01 -> 2 */
export const stepDigits = (step: number) => Math.max(0, Math.ceil(-Math.log10(step) - 1e-9));
