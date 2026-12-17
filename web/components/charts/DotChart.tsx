import { num } from "@/lib/format";

export type DotSeries = {
  id: string;
  label: string;
  /** a fill-* class for the dot */
  className: string;
  values: (number | null)[];
  /** drawn larger and on top */
  emphasis?: boolean;
  /** shape, so series differ by more than colour */
  shape?: "circle" | "square" | "diamond" | "triangle";
  /** legend entry shared by several series (e.g. "Other detectors"); each mark still names its own series */
  group?: string;
};

type Props = {
  title: string;
  rows: { label: string; note?: string }[];
  series: DotSeries[];
  xLabel: string;
  domain?: [number, number];
  /** text at the right end of each row, e.g. the best model's name */
  rowEnd?: (string | undefined)[];
  /** a vertical reference line, e.g. chance level */
  reference?: { at: number; label: string };
};

function Mark({ shape = "circle", x, y, r, className }: { shape?: DotSeries["shape"]; x: number; y: number; r: number; className: string }) {
  const stroke = "stroke-paper";
  if (shape === "square") return <rect x={x - r} y={y - r} width={2 * r} height={2 * r} className={`${className} ${stroke}`} strokeWidth="1" />;
  if (shape === "diamond") return <path d={`M${x},${y - r * 1.3}L${x + r * 1.3},${y}L${x},${y + r * 1.3}L${x - r * 1.3},${y}Z`} className={`${className} ${stroke}`} strokeWidth="1" />;
  if (shape === "triangle") return <path d={`M${x},${y - r * 1.2}L${x + r * 1.2},${y + r}L${x - r * 1.2},${y + r}Z`} className={`${className} ${stroke}`} strokeWidth="1" />;
  return <circle cx={x} cy={y} r={r} className={`${className} ${stroke}`} strokeWidth="1" />;
}

/**
 * One row per category, one mark per series on a shared value axis. Used for "how good is each
 * model / scenario on each dataset", where a grouped bar chart would need 28-49 bars.
 * Each mark carries a <title> with its exact value. Server-rendered SVG.
 */
export function DotChart({ title, rows, series, xLabel, domain = [0, 1], rowEnd, reference }: Props) {
  const rowH = 40, top = 30, left = 196, right = rowEnd ? 150 : 24, W = 900, bottom = 46;
  const H = top + rows.length * rowH + bottom;
  const x = (v: number) => left + ((v - domain[0]) / (domain[1] - domain[0])) * (W - left - right);
  const ticks = Array.from({ length: 6 }, (_, i) => domain[0] + (i * (domain[1] - domain[0])) / 5);
  return (
    <div>
      {/* below ~760 px the labels would be unreadably small: keep a minimum size and scroll inside the panel */}
      <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[760px]" role="img" aria-label={title}>
        <title>{title}</title>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top - 8} y2={H - bottom} className="stroke-rule" strokeWidth="1" />
            <text x={x(t)} y={H - bottom + 18} textAnchor="middle" className="measured fill-muted text-[13px]">{num(t, 1)}</text>
          </g>
        ))}
        {reference && (
          <g>
            <line x1={x(reference.at)} x2={x(reference.at)} y1={top - 8} y2={H - bottom} className="stroke-ink-2" strokeDasharray="4 3" />
            <text x={x(reference.at) + 4} y={top - 12} className="fill-muted text-[12px]">{reference.label}</text>
          </g>
        )}
        <text x={(left + W - right) / 2} y={H - 8} textAnchor="middle" className="fill-ink-2 text-[14px]">{xLabel}</text>
        {rows.map((r, i) => {
          const y = top + i * rowH + rowH / 2;
          const vals = series.flatMap((s) => (s.values[i] === null ? [] : [s.values[i] as number]));
          return (
            <g key={r.label}>
              <text x={left - 12} y={y - (r.note ? 3 : -4)} textAnchor="end" className="fill-ink text-[14px]">{r.label}</text>
              {r.note && <text x={left - 12} y={y + 12} textAnchor="end" className="fill-muted text-[11px]">{r.note}</text>}
              {vals.length > 1 && <line x1={x(Math.min(...vals))} x2={x(Math.max(...vals))} y1={y} y2={y} className="stroke-rule-2" strokeWidth="2" />}
              {[...series].sort((a, b) => Number(!!a.emphasis) - Number(!!b.emphasis)).map((s) => {
                const v = s.values[i];
                if (v === null || v === undefined) return null;
                return (
                  <g key={s.id}>
                    <title>{`${r.label}, ${s.label}: ${num(v, 3)}`}</title>
                    <Mark shape={s.shape} x={x(Math.max(domain[0], Math.min(domain[1], v)))} y={y} r={s.emphasis ? 7 : 5} className={s.className} />
                  </g>
                );
              })}
              {rowEnd?.[i] && <text x={W - right + 12} y={y + 4} className="fill-ink-2 text-[12px]">{rowEnd[i]}</text>}
            </g>
          );
        })}
      </svg>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-sm text-muted">
        {series.filter((s, i) => !s.group || series.findIndex((o) => o.group === s.group) === i).map((s) => (
          <li key={s.group ?? s.id} className="inline-flex items-center gap-2">
            <svg width="16" height="16" aria-hidden="true"><Mark shape={s.shape} x={8} y={8} r={s.emphasis ? 6 : 5} className={s.className} /></svg>
            {s.group ?? s.label}
          </li>
        ))}
      </ul>
    </div>
  );
}
