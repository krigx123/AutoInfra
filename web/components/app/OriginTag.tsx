import { ORIGIN_LABEL, type Origin } from "@/lib/industrial";

/**
 * Where a reading comes from. Deliberately not a status colour: real data has a solid outline,
 * synthetic a dashed one, and the word is always there.
 */
export function OriginTag({ origin }: { origin: Origin }) {
  const style = origin === "synthetic" ? "border-dashed border-rule-2 text-ink-2" : origin === "live" ? "border-cool text-ink" : "border-ink-2 text-ink";
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-chip border px-1.5 py-0.5 text-xs font-medium ${style}`} data-origin={origin}>
      {ORIGIN_LABEL[origin]}
    </span>
  );
}
