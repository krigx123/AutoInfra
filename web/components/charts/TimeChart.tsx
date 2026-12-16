import { scaleLinear, scaleLog, scaleUtc } from "d3-scale";
import { line } from "d3-shape";
import { dateTime, dayLabel, sig } from "@/lib/format";

export type TPoint = { t: string; v: number | null; lost?: boolean };
export type Band = { from: number; to: number; label: string; className: string };
export type Ref = { at: number; label: string };

type Props = {
  points: TPoint[];
  yLabel: string;
  title: string;
  log?: boolean;
  height?: number;
  /** horizontal reference lines (thresholds), labelled at the right edge */
  refs?: Ref[];
  /** horizontal bands (zones, risk levels), drawn under the series and labelled at the left edge */
  bands?: Band[];
  /** vertical markers */
  marks?: { at: string; label: string }[];
  yDomain?: [number, number];
  /** a highlighted point (the selected snapshot) */
  focus?: string;
  showDays?: boolean;
  digits?: number;
  width?: number;
};


/**
 * Generic time series on one y axis. Missing values and signal-lost points break the line and are
 * hatched, never drawn as zero. Server-rendered SVG with a text summary for screen readers.
 */
export function TimeChart({ points, yLabel, title, log = false, height = 260, refs = [], bands = [], marks = [], yDomain, focus, showDays = true, digits = 3, width = 960 }: Props) {
  const H = height;
  const W = width;
  const M = { top: 30, right: 92, bottom: showDays ? 40 : 14, left: 64 };
  const vals = points.filter((p) => p.v !== null && !p.lost && (!log || (p.v as number) > 0)).map((p) => p.v as number);
  const t0 = new Date(points[0].t), t1 = new Date(points[points.length - 1].t);
  const x = scaleUtc().domain([t0, t1]).range([M.left, W - M.right]);
  const lo = yDomain?.[0] ?? (log ? Math.min(...vals) : Math.min(0, ...vals));
  const hi = yDomain?.[1] ?? Math.max(...vals, ...refs.map((r) => r.at));
  const y = (log ? scaleLog().domain([lo, hi]) : scaleLinear().domain([lo, hi]).nice()).range([H - M.bottom, M.top]).clamp(true);
  const ticks = log ? y.ticks().filter((t) => Number.isInteger(Math.log10(t))) : y.ticks(4);
  const path = line<TPoint>().defined((p) => p.v !== null && !p.lost && (!log || (p.v as number) > 0)).x((p) => x(new Date(p.t))).y((p) => y(p.v as number))(points);
  const days: Date[] = [];
  for (let d = new Date(Date.UTC(t0.getUTCFullYear(), t0.getUTCMonth(), t0.getUTCDate() + 1)); d <= t1; d = new Date(d.getTime() + 864e5)) days.push(d);
  const lost = points.filter((p) => p.lost);
  const lostStart = lost.length ? x(new Date(lost[0].t)) - 2 : null;
  const f = focus ? points.find((p) => p.t === focus) : undefined;
  const summary = `${title}. ${yLabel}${log ? ", log scale" : ""}, ${sig(y.domain()[0])} to ${sig(y.domain()[1])}. ${points.length} points from ${dateTime(t0)} to ${dateTime(t1)}.`;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="block h-auto w-full">
      {bands.map((b) => {
        const y1 = y(Math.min(b.to, y.domain()[1])), y0 = y(Math.max(b.from, y.domain()[0]));
        if (y0 - y1 <= 0) return null;
        return (
          <g key={b.label}>
            <rect x={M.left} y={y1} width={W - M.right - M.left} height={y0 - y1} className={b.className} />
            <text x={M.left + 8} y={y1 + 14} className="fill-muted text-[12px]">{b.label}</text>
          </g>
        );
      })}
      {ticks.map((t) => (
        <g key={t}>
          <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="stroke-rule" />
          <text x={M.left - 10} y={y(t)} dy="0.32em" textAnchor="end" className="measured fill-muted text-[13px]">{sig(t, digits)}</text>
        </g>
      ))}
      <text x={0} y={14} className="fill-muted text-[12px]">{yLabel}{log ? ", log scale" : ""}</text>
      {showDays && days.map((d) => (
        <g key={d.toISOString()}>
          <line x1={x(d)} x2={x(d)} y1={H - M.bottom} y2={H - M.bottom + 4} className="stroke-rule-2" />
          <text x={x(d)} y={H - M.bottom + 24} textAnchor="middle" className="measured fill-muted text-[13px]">{dayLabel(d)}</text>
        </g>
      ))}
      <line x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} className="stroke-rule-2" />
      {lostStart !== null && (
        <rect x={lostStart} y={M.top} width={Math.max(4, W - M.right - lostStart)} height={H - M.bottom - M.top} className="hatch" />
      )}
      {marks.map((m) => (
        <g key={m.at}>
          <line x1={x(new Date(m.at))} x2={x(new Date(m.at))} y1={M.top} y2={H - M.bottom} className="stroke-ink-2" />
          <text x={x(new Date(m.at)) + 6} y={M.top + 12} className="fill-ink-2 text-[12px]">{m.label}</text>
        </g>
      ))}
      <path d={path ?? ""} fill="none" className="stroke-cool" strokeWidth="1.5" strokeLinejoin="round" />
      {refs.map((r) => (
        <g key={r.label}>
          <line x1={M.left} x2={W - M.right} y1={y(r.at)} y2={y(r.at)} className="stroke-ink" strokeDasharray="6 4" />
          <text x={W - M.right + 6} y={y(r.at)} dy="-0.2em" className="fill-ink text-[12px] font-medium">{r.label}</text>
          <text x={W - M.right + 6} y={y(r.at)} dy="1.1em" className="measured fill-ink-2 text-[12px]">{sig(r.at, 4)}</text>
        </g>
      ))}
      {f && f.v !== null && (
        <g>
          <line x1={x(new Date(f.t))} x2={x(new Date(f.t))} y1={M.top} y2={H - M.bottom} className="stroke-ink" />
          <circle cx={x(new Date(f.t))} cy={y(f.v)} r="5" className="fill-paper stroke-ink" strokeWidth="2" />
        </g>
      )}
    </svg>
  );
}
