import { sig } from "@/lib/format";
import type { IndSensor } from "@/lib/industrial";

const ZONE = { ok: "fill-ok-soft", advisory: "fill-advisory-soft", critical: "fill-critical-soft" } as const;
const W = 240, H = 34, BAR_Y = 8, BAR_H = 12;

type Zone = { from: number; to: number; tone: keyof typeof ZONE; word: string };

/**
 * Where the latest reading sits against the sensor's own limits, as a bar of zones.
 * Synthetic sensors: the advisory and alarm limits of the facility definition (mirrored for low limits).
 * Real (replayed) sensors: the model's reconstruction error as a multiple of its threshold, on a log axis.
 * Nothing is drawn when the sensor has no reading or no limit; no zone is invented.
 */
export function LimitGauge({ s }: { s: IndSensor }) {
  const L = s.latest;
  if (!L) return null;
  if (s.limits && L.value !== null) {
    const { advisory: a, alarm: al, direction } = s.limits;
    const span = Math.abs(al - a) || Math.abs(a) * 0.1 || 1;
    const v = L.value;
    let lo: number, hi: number, zones: Zone[];
    if (direction === "high") {
      lo = Math.min(a - span * 3, v); hi = Math.max(al + span * 1.5, v);
      zones = [{ from: lo, to: a, tone: "ok", word: "normal" }, { from: a, to: al, tone: "advisory", word: "advisory" }, { from: al, to: hi, tone: "critical", word: "alarm" }];
    } else {
      lo = Math.min(al - span * 1.5, v); hi = Math.max(a + span * 3, v);
      zones = [{ from: lo, to: al, tone: "critical", word: "alarm" }, { from: al, to: a, tone: "advisory", word: "advisory" }, { from: a, to: hi, tone: "ok", word: "normal" }];
    }
    const x = (t: number) => ((t - lo) / (hi - lo)) * W;
    const op = direction === "high" ? "≥" : "≤";
    return (
      <Bar zones={zones} x={x} at={x(v)} ticks={[{ at: x(a), text: sig(a) }, { at: x(al), text: sig(al) }]}
        label={`Latest ${sig(v)} ${s.unit}; advisory ${op} ${sig(a)}, alarm ${op} ${sig(al)} ${s.unit}`} />
    );
  }
  if (L.score !== null && L.threshold) {
    const r = Math.max(L.score / L.threshold, 1e-3);
    const lo = Math.log10(Math.min(0.1, r)), hi = Math.log10(Math.max(10, r * 1.5));
    const x = (t: number) => ((Math.log10(t) - lo) / (hi - lo)) * W;
    const zones: Zone[] = [{ from: 10 ** lo, to: 1, tone: "ok", word: "below threshold" }, { from: 1, to: 10 ** hi, tone: "advisory", word: "flagged" }];
    return (
      <Bar zones={zones} x={x} at={x(r)} ticks={[{ at: x(1), text: "threshold" }]}
        label={`Reconstruction error ${sig(L.score)} is ${sig(r)} times the threshold ${sig(L.threshold)}`} />
    );
  }
  return null;
}

function Bar({ zones, x, at, ticks, label }: { zones: Zone[]; x: (t: number) => number; at: number; ticks: { at: number; text: string }[]; label: string }) {
  const m = Math.min(Math.max(at, 1), W - 1);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="block h-auto w-full overflow-visible">
      <title>{label}</title>
      {zones.map((z) => <rect key={z.word} x={x(z.from)} y={BAR_Y} width={Math.max(x(z.to) - x(z.from), 0)} height={BAR_H} className={ZONE[z.tone]} />)}
      {ticks.map((t) => (
        <g key={t.text}>
          <line x1={t.at} x2={t.at} y1={BAR_Y - 2} y2={BAR_Y + BAR_H + 2} className="stroke-rule-2" strokeWidth="1" />
          <text x={t.at} y={H} textAnchor="middle" className="measured fill-muted text-[9px]">{t.text}</text>
        </g>
      ))}
      <path d={`M${m - 5} 0 L${m + 5} 0 L${m} ${BAR_Y + 1} Z`} className="fill-ink" />
      <line x1={m} x2={m} y1={BAR_Y} y2={BAR_Y + BAR_H} className="stroke-ink" strokeWidth="2" />
    </svg>
  );
}
