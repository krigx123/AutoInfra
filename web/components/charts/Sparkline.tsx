import { scaleLog, scaleUtc } from "d3-scale";
import { line } from "d3-shape";
import type { SeriesPoint } from "@/lib/api";

/** A trace that rides inside a tile: no axes, no grid, one colour. The threshold is the one reference line. */
export function Sparkline({ points, threshold, label }: { points: SeriesPoint[]; threshold: number; label: string }) {
  const W = 280, H = 72;
  const valid = points.filter((p) => !p.signal_lost && p.error > 0);
  if (!valid.length) return null;
  const x = scaleUtc().domain([new Date(points[0].timestamp), new Date(points[points.length - 1].timestamp)]).range([0, W]);
  const floor = Math.pow(10, Math.floor(Math.log10(threshold)) - 2);
  const hi = Math.max(threshold * 10, ...valid.map((p) => p.error));
  const y = scaleLog().domain([floor, hi]).range([H - 2, 2]).clamp(true);
  const d = line<SeriesPoint>().defined((p) => !p.signal_lost && p.error > 0).x((p) => x(new Date(p.timestamp))).y((p) => y(p.error))(points);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="block h-auto w-full" preserveAspectRatio="none">
      <line x1="0" x2={W} y1={y(threshold)} y2={y(threshold)} className="stroke-ink-2" strokeDasharray="4 3" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      <path d={d ?? ""} fill="none" className="stroke-cool" strokeWidth="1.25" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
