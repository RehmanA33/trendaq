import { cx } from "../ui";

/** Trendaq mark + wordmark. */
export default function Logo({ size = 24, word = true, className }: { size?: number; word?: boolean; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-2", className)}>
      <img src={`${import.meta.env.BASE_URL}trendaq.svg`} alt="" width={size} height={size} className="shrink-0" />
      {word && (
        <span className="text-[15px] font-semibold tracking-tight">
          Trend<span className="text-buy">aq</span>
        </span>
      )}
    </span>
  );
}
