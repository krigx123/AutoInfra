import { scaleLinear, scaleLog } from "d3-scale";
import { line } from "d3-shape";
import { sig } from "@/lib/format";

export type XPoint = { x: number; v: number | null; status?: string; tip?: string; gap?: boolean };
export type HRef = { at: number; label: string };

const MARK: Record<string, string> = { ADVISORY: "fill-advisory", ALARM: "fill-critical" };

/**
 * One series on a numeric x axis (hours, or a window index when the data has no time axis), one y axis.
 * Missing values and gaps break the line; non-normal samples get a status marker that carries a
 * native tooltip, and the status words are in the legend below the chart, so colour is never the only cue.
 * Server-rendered SVG with a text summary for screen readers.
 */
export function SeriesChart({ points, title, xLabel, yLabel, refs = [], log = false, height = 240, breaks = [] }: {
  points: XPoint[]; title: string; xLabel: string; yLabel: string; refs?: HRef[]; log?: boolean; height?: number;
  /** x positions where one recording ends and the next begins (drawn as dashed separators) */
  breaks?: { at: number; label: string }[];
}) {
  const W = 960, H = height, M = { top: 18, right: 120, bottom: 40, left: 64 };
  const vals = points.filter((p) => p.v !== null && (!log || (p.v as number) > 0)).map((p) => p.v as number);
  if (!vals.length || points.length < 2) return <p className="text-sm text-muted">No readings to draw.</p>;
  const x = scaleLinear().domain([points[0].x, points[points.length - 1].x]).range([M.left, W - M.right]);
  const lo = log ? Math.min(...vals) : Math.min(...vals, ...refs.map((r) => r.at));
  const hi = Math.max(...vals, ...refs.map((r) => r.at));
  const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1;
  const y = (log ? scaleLog().domain([lo, hi]) : scaleLinear().domain([lo - pad, hi + pad]).nice()).range([H - M.bottom, M.top]).clamp(true);
  const ok = (p: XPoint) => p.v !== null && !p.gap && (!log || (p.v as number) > 0);
  const d = line<XPoint>().defined(ok).x((p) => x(p.x)).y((p) => y(p.v as number))(points);
  const yTicks = log ? y.ticks().filter((t) => Number.isInteger(Math.log10(t))) : y.ticks(4);
  const xTicks = x.ticks(6);
  const marks = points.filter((p) => ok(p) && p.status && MARK[p.status]);
  const summary = `${title}. ${yLabel}${log ? ", log scale" : ""} from ${sig(y.domain()[0])} to ${sig(y.domain()[1])} over ${points.length} points; ${marks.length} non-normal.`;
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="block h-auto w-full">
        {yTicks.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="stroke-rule" strokeWidth="1" />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="measured fill-muted text-[11px]">{sig(t)}</text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={t} x={x(t)} y={H - M.bottom + 18} textAnchor="middle" className="measured fill-muted text-[11px]">{sig(t)}</text>
        ))}
        <text x={(M.left + W - M.right) / 2} y={H - 6} textAnchor="middle" className="fill-muted text-[11px]">{xLabel}</text>
        <text x={14} y={M.top - 6} className="fill-muted text-[11px]">{yLabel}</text>
        {breaks.map((b) => (
          <g key={b.at}>
            <line x1={x(b.at)} x2={x(b.at)} y1={M.top} y2={H - M.bottom} className="stroke-rule-2" strokeDasharray="2 3" strokeWidth="1" />
            <text x={x(b.at) + 4} y={M.top + 10} className="fill-muted text-[10px]">{b.label}</text>
          </g>
        ))}
        {refs.map((r) => (
          <g key={r.label}>
            <line x1={M.left} x2={W - M.right} y1={y(r.at)} y2={y(r.at)} className="stroke-ink-2" strokeDasharray="4 3" strokeWidth="1" />
            <text x={W - M.right + 6} y={y(r.at)} dy="0.32em" className="fill-ink-2 text-[11px]">{r.label}</text>
          </g>
        ))}
        <path d={d ?? ""} fill="none" className="stroke-cool" strokeWidth="2" strokeLinejoin="round" />
        {marks.map((p) => (
          <circle key={p.x} cx={x(p.x)} cy={y(p.v as number)} r={4} className={`${MARK[p.status as string]} stroke-paper`} strokeWidth="2">
            <title>{p.tip ?? `${p.status}: ${sig(p.v)}`}</title>
          </circle>
        ))}
      </svg>
    </figure>
  );
}

/** A small trace inside a tile: no axes; the limits are the reference lines. */
export function MiniTrace({ values, refs = [], label }: { values: (number | null)[]; refs?: number[]; label: string }) {
  const W = 200, H = 40;
  const v = values.filter((x): x is number => x !== null);
  if (v.length < 2) return null;
  const lo = Math.min(...v, ...refs), hi = Math.max(...v, ...refs);
  const x = scaleLinear().domain([0, values.length - 1]).range([0, W]);
  const y = scaleLinear().domain([lo, hi === lo ? lo + 1 : hi]).range([H - 2, 2]);
  const d = line<number | null>().defined((p) => p !== null).x((_, i) => x(i)).y((p) => y(p as number))(values);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="block h-10 w-full" preserveAspectRatio="none">
      {refs.map((r) => <line key={r} x1="0" x2={W} y1={y(r)} y2={y(r)} className="stroke-rule-2" strokeDasharray="3 3" strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
      <path d={d ?? ""} fill="none" className="stroke-cool" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
