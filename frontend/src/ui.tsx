import clsx from "clsx";
import { Loader2, X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";

export const cx = clsx;

type Variant = "primary" | "ghost" | "outline" | "buy" | "sell" | "danger" | "subtle";
const variants: Record<Variant, string> = {
  primary: "bg-accent text-white hover:opacity-90",
  subtle: "bg-raised text-fg hover:bg-hover",
  ghost: "text-muted hover:text-fg hover:bg-hover",
  outline: "border border-accent/30 bg-accent-soft text-accent hover:border-accent/50",
  buy: "bg-buy text-white hover:brightness-110",
  sell: "bg-sell text-white hover:brightness-110",
  danger: "text-sell hover:bg-sell/10",
};

export function Button({
  variant = "subtle", size = "md", loading, className, children, ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "xs" | "sm" | "md" | "lg"; loading?: boolean }) {
  return (
    <button
      {...p}
      disabled={p.disabled || loading}
      className={cx(
        "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md font-medium transition active:scale-[0.98] disabled:pointer-events-none disabled:opacity-40 select-none",
        size === "xs" && "h-6 px-2 text-xs",
        size === "sm" && "h-7 px-2.5 text-xs",
        size === "md" && "h-9 px-3.5 text-sm",
        size === "lg" && "h-10 px-4 text-sm",
        variants[variant],
        className,
      )}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" />}
      {children}
    </button>
  );
}

export function Field({ label, hint, children, className }: { label?: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      {label && <span className="mb-1 flex items-center justify-between text-xs text-muted">{label}</span>}
      {children}
      {hint && <span className="mt-1 block text-xs leading-snug text-faint">{hint}</span>}
    </label>
  );
}

export function Input({ className, prefix, suffix, ...p }: InputHTMLAttributes<HTMLInputElement> & { prefix?: ReactNode; suffix?: ReactNode }) {
  return (
    <span className={cx("flex h-9 items-center gap-2 rounded-md border border-line bg-raised px-2.5 transition focus-within:border-faint", className)}>
      {prefix && <span className="shrink-0 text-faint">{prefix}</span>}
      <input {...p} className="h-full w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-faint" />
      {suffix && <span className="shrink-0 text-xs text-faint">{suffix}</span>}
    </span>
  );
}

export function Pill({ tone = "muted", children, className }: { tone?: "buy" | "sell" | "warn" | "info" | "muted" | "fg"; children: ReactNode; className?: string }) {
  const tones = {
    buy: "bg-buy/10 text-buy",
    sell: "bg-sell/10 text-sell",
    warn: "bg-warn/10 text-warn",
    info: "bg-info/10 text-info",
    muted: "bg-hover text-muted",
    fg: "bg-fg text-bg",
  };
  return <span className={cx("inline-flex h-5 shrink-0 items-center gap-1 rounded px-1.5 text-xs font-medium", tones[tone], className)}>{children}</span>;
}

export function Tabs<T extends string>({ value, onChange, items, className }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[]; className?: string; size?: "sm" | "md" }) {
  return (
    <div className={cx("flex items-stretch gap-5", className)}>
      {items.map((it) => (
        <button
          key={it.value}
          onClick={() => onChange(it.value)}
          className={cx(
            "relative flex items-center gap-1.5 font-medium transition-colors",
            "text-sm",
            it.value === value ? "text-accent" : "text-muted hover:text-fg",
          )}
        >
          {it.label}
          {it.value === value && <span className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-accent" />}
        </button>
      ))}
    </div>
  );
}

export function Seg<T extends string | number>({ value, options, onChange, className }: { value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; className?: string }) {
  return (
    <div className={cx("inline-flex rounded-md bg-raised p-0.5", className)}>
      {options.map((o) => (
        <button
          key={String(o.value)}
          onClick={() => onChange(o.value)}
          className={cx("h-6 rounded px-2 text-xs font-medium transition-colors", o.value === value ? "bg-panel text-fg shadow-sm ring-1 ring-line" : "text-muted hover:text-fg")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const Kbd = ({ children }: { children: ReactNode }) => (
  <kbd className="num inline-flex h-5 items-center rounded border border-line-strong px-1.5 text-xs text-muted">{children}</kbd>
);

export const Spinner = ({ className }: { className?: string }) => <Loader2 className={cx("size-4 animate-spin text-muted", className)} />;

export const Skeleton = ({ className }: { className?: string }) => <div className={cx("animate-pulse rounded bg-hover", className)} />;

export function Empty({ icon, title, hint, action }: { icon?: ReactNode; title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1.5 px-6 py-8 text-center">
      {icon && <div className="mb-1 text-faint">{icon}</div>}
      <p className="text-sm font-medium">{title}</p>
      {hint && <p className="max-w-xs text-xs text-muted">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Stat({ label, value, tone, className }: { label: ReactNode; value: ReactNode; tone?: string; className?: string }) {
  return (
    <div className={cx("min-w-0", className)}>
      <div className="text-xs text-faint">{label}</div>
      <div className={cx("num truncate text-sm font-medium", tone)}>{value}</div>
    </div>
  );
}

export const Section = ({ title, action, children, className }: { title: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={cx("border-b border-line px-4 py-4 last:border-b-0", className)}>
    <div className="mb-2.5 flex items-center justify-between gap-2">
      <h3 className="flex items-center gap-1.5 text-xs font-medium text-muted">{title}</h3>
      {action}
    </div>
    {children}
  </section>
);

/** Right drawer on desktop, bottom sheet on mobile. */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50">
      <div className="absolute inset-0 bg-black/25 backdrop-blur-[1px] animate-in" onClick={onClose} />
      <div
        className={cx(
          "absolute flex flex-col border-line bg-panel shadow-xl",
          "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-2xl border-t animate-up",
          "md:inset-y-0 md:right-0 md:left-auto md:max-h-none md:rounded-none md:border-l md:border-t-0 md:animate-sheet",
          "md:w-[440px]",
        )}
      >
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-line px-4">
          <h2 className="text-sm font-semibold">{title}</h2>
          <button onClick={onClose} className="grid size-7 place-items-center rounded-md text-muted hover:bg-hover hover:text-fg"><X className="size-4" /></button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto pb-[env(safe-area-inset-bottom)]">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
