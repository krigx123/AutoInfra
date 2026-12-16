import type { Level } from "@/lib/format";

const TINT: Record<Level, string> = {
  ok: "bg-ok-soft border-ok/60",
  advisory: "bg-advisory-soft border-advisory/60",
  high: "bg-high-soft border-high/60",
  critical: "bg-critical-soft border-critical/60",
  unknown: "bg-unknown-soft border-unknown/50",
};
const SWATCH: Record<Level, string> = {
  ok: "bg-ok", advisory: "bg-advisory", high: "bg-high", critical: "bg-critical", unknown: "bg-unknown",
};

/** A status always carries its word; the tint is a second signal, never the only one. */
export function StatusChip({ level, children }: { level: Level; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-chip border px-1.5 py-0.5 text-xs font-medium text-ink ${TINT[level]}`}>
      <span aria-hidden className={`size-2 rounded-[1px] ${SWATCH[level]}`} />
      {children}
    </span>
  );
}
