import { scaleLog, scaleUtc } from "d3-scale";
import { line } from "d3-shape";
import type { SeriesPoint } from "@/lib/api";
import { dateTime, dayLabel, sig } from "@/lib/format";

type Mark = { at: string; label: string };

type Props = {
  points: SeriesPoint[];
  threshold: number;
  title: string;
  /** vertical annotations, e.g. the first held alarm */
  marks?: Mark[];
  height?: number;
  /** viewBox width; smaller means larger text when the chart sits in a narrow column */
  width?: number;
};

const M = { top: 46, right: 84, bottom: 52, left: 64 };

/**
 * Reconstruction error over time on a log axis, with the threshold drawn and labelled,
 * above-threshold snapshots as a rug, DAQ clipping as diamonds and signal loss as a hatched band.
 * Rendered on the server: it reads with scripting off.
 */
export function ErrorTrace({ points, threshold, title, marks = [], height = 380, width = 1200 }: Props) {
  const H = height;
  const W = width;
  const valid = points.filter((p) => !p.signal_lost && p.error > 0);
  const t0 = new Date(points[0].timestamp);
  const t1 = new Date(points[points.length - 1].timestamp);
  const x = scaleUtc().domain([t0, t1]).range([M.left, W - M.right]);
  // Floor the axis two decades under the threshold: healthy snapshots dip far lower, and showing
  // those decades would squash the part that matters. Points below the floor sit on it; the caption says so.
  const hi = Math.max(...valid.map((p) => p.error));
  const floor = Math.pow(10, Math.floor(Math.log10(threshold)) - 2);
  const y = scaleLog().domain([floor, Math.pow(10, Math.ceil(Math.log10(hi)))]).range([H - M.bottom, M.top]).clamp(true);
  const belowFloor = valid.filter((p) => p.error < floor).length;
  const decades = y.ticks().filter((t) => Number.isInteger(Math.log10(t)));

  const path = line<SeriesPoint>()
    .defined((p) => !p.signal_lost && p.error > 0)
    .x((p) => x(new Date(p.timestamp)))
    .y((p) => y(p.error))(points);

  const days: Date[] = [];
  for (let d = new Date(Date.UTC(t0.getUTCFullYear(), t0.getUTCMonth(), t0.getUTCDate() + 1)); d <= t1; d = new Date(d.getTime() + 864e5)) days.push(d);

  const lost = points.filter((p) => p.signal_lost);
  const lostStart = lost.length ? x(new Date(lost[0].timestamp)) - 2 : null;
  const clips = points.filter((p) => p.clipping);
  const above = points.filter((p) => p.anomaly);
  const yThr = y(threshold);
  const rugY = H - M.bottom + 6;

  const summary = `${title}. Log scale, floored at ${sig(floor)}, from ${sig(y.domain()[0])} to ${sig(y.domain()[1])}. Threshold ${sig(threshold, 4)}. ${above.length} of ${points.length} snapshots above it. Last snapshot ${dateTime(t1)}.`;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} className="block h-auto w-full">
      <defs>
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" className="fill-paper-3" />
          <line x1="0" y1="0" x2="0" y2="6" className="stroke-rule-2" strokeWidth="2" />
        </pattern>
      </defs>

      {/* grid and y axis: one line per decade */}
      {decades.map((t) => (
        <g key={t}>
          <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="stroke-rule" strokeWidth="1" />
          <text x={M.left - 10} y={y(t)} dy="0.32em" textAnchor="end" className="measured fill-muted text-[13px]">{sig(t)}</text>
        </g>
      ))}
      <text x={0} y={14} className="fill-muted text-[12px]">Error, log scale{belowFloor ? `; ${belowFloor} values under ${sig(floor)} drawn on the axis` : ""}</text>

      {/* x axis: midnight UTC each day */}
      {days.map((d) => (
        <g key={d.toISOString()}>
          <line x1={x(d)} x2={x(d)} y1={H - M.bottom} y2={H - M.bottom + 4} className="stroke-rule-2" />
          <text x={x(d)} y={H - M.bottom + 30} textAnchor="middle" className="measured fill-muted text-[13px]">{dayLabel(d)}</text>
        </g>
      ))}
      <line x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} className="stroke-rule-2" />

      {/* signal lost: hatched, never drawn as zero */}
      {lostStart !== null && (
        <g>
          <rect x={lostStart} y={M.top} width={Math.max(4, W - M.right - lostStart)} height={H - M.bottom - M.top} className="hatch" />
          <text x={W - M.right + 6} y={M.top + 12} className="fill-muted text-[12px]">Signal</text>
          <text x={W - M.right + 6} y={M.top + 27} className="fill-muted text-[12px]">lost</text>
        </g>
      )}

      {/* annotations */}
      {marks.map((m) => {
        const mx = x(new Date(m.at));
        return (
          <g key={m.at}>
            <line x1={mx} x2={mx} y1={M.top} y2={H - M.bottom} className="stroke-ink-2" strokeWidth="1" />
            <text x={mx - 8} y={M.top + 12} textAnchor="end" className="fill-ink text-[13px] font-medium">{m.label}</text>
            <text x={mx - 8} y={M.top + 29} textAnchor="end" className="measured fill-muted text-[12px]">{dateTime(m.at, false)}</text>
          </g>
        );
      })}

      {/* the series */}
      <path d={path ?? ""} fill="none" className="stroke-cool" strokeWidth="1.5" strokeLinejoin="round" />

      {/* threshold, labelled at the right edge */}
      <line x1={M.left} x2={W - M.right} y1={yThr} y2={yThr} className="stroke-ink" strokeWidth="1" strokeDasharray="6 4" />
      <text x={W - M.right + 6} y={yThr} dy="-0.2em" className="fill-ink text-[12px] font-medium">Threshold</text>
      <text x={W - M.right + 6} y={yThr} dy="1.1em" className="measured fill-ink-2 text-[12px]">{sig(threshold, 4)}</text>

      {/* clipping */}
      {clips.map((p) => {
        const cx = x(new Date(p.timestamp));
        const cy = y(Math.max(p.error, y.domain()[0]));
        return <path key={p.timestamp} d={`M${cx},${cy - 6}L${cx + 6},${cy}L${cx},${cy + 6}L${cx - 6},${cy}Z`} className="fill-paper stroke-ink" strokeWidth="1.5" />;
      })}

      {/* rug of above-threshold snapshots */}
      {above.map((p) => (
        <line key={p.timestamp} x1={x(new Date(p.timestamp))} x2={x(new Date(p.timestamp))} y1={rugY} y2={rugY + 6} className="stroke-cool" strokeWidth="1" />
      ))}
    </svg>
  );
}
