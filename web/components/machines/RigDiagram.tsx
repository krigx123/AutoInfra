import type { Level } from "@/lib/format";

export type RigBearing = {
  id: string;
  level: Level;
  /** the word shown under the bearing, e.g. "High risk" */
  status: string;
  sensor?: string;
  signalLost?: boolean;
  href?: string;
  selected?: boolean;
};

const FILL: Record<Level, string> = { ok: "fill-ok", advisory: "fill-advisory", high: "fill-high", critical: "fill-critical", unknown: "fill-unknown" };
const STROKE: Record<Level, string> = { ok: "stroke-ok", advisory: "stroke-advisory", high: "stroke-high", critical: "stroke-critical", unknown: "stroke-unknown" };

/**
 * The IMS test rig as a component diagram: an AC motor drives one shaft through a rub belt,
 * four bearing housings carry the shaft, and one accelerometer sits on each housing.
 * Each housing is coloured by its bearing's current status and links to that bearing.
 * Drawn from the asset register; nothing here is decorative data.
 */
export function RigDiagram({ bearings, rpm, load, title = "IMS bearing test rig" }: { bearings: RigBearing[]; rpm?: number; load?: number; title?: string }) {
  const W = 960, H = load !== undefined ? 280 : 250, shaftY = 140;
  const xs = bearings.map((_, i) => 300 + i * 180);
  const desc = bearings.map((b) => `${b.id}: ${b.status}${b.signalLost ? ", signal lost" : ""}`).join("; ");
  return (
    // On a phone the drawing keeps a readable size and scrolls sideways inside its panel.
    <div className="overflow-x-auto">
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[600px]" role="group" aria-label={`${title}. ${desc}`}>
      <title>{title}</title>
      {/* motor */}
      <g aria-hidden="true">
        <rect x="24" y="104" width="128" height="92" rx="8" className="fill-paper-3 stroke-rule-2" strokeWidth="1.5" />
        {[0, 1, 2, 3, 4].map((i) => <line key={i} x1={40 + i * 22} y1="112" x2={40 + i * 22} y2="188" className="stroke-rule-2" strokeWidth="1" />)}
        <text x="88" y="92" textAnchor="middle" className="fill-ink-2 text-[15px]">AC motor</text>
        {rpm !== undefined && <text x="88" y="222" textAnchor="middle" className="fill-muted text-[13px]">{rpm.toLocaleString("en-GB")} rpm</text>}
        {/* rub belt to the shaft */}
        <rect x="152" y={shaftY - 14} width="70" height="28" rx="14" fill="none" className="stroke-muted" strokeWidth="1.5" strokeDasharray="4 3" />
        <text x="187" y={shaftY + 36} textAnchor="middle" className="fill-muted text-[12px]">rub belt</text>
        {/* shaft */}
        <rect x="200" y={shaftY - 6} width={W - 230} height="12" rx="3" className="fill-paper-3 stroke-rule-2" strokeWidth="1" />
        <text x={W - 34} y={shaftY + 30} textAnchor="end" className="fill-muted text-[12px]">shaft</text>
        {load !== undefined && bearings.length >= 3 && (
          <g>
            <line x1={(xs[1] + xs[2]) / 2} y1="230" x2={(xs[1] + xs[2]) / 2} y2={shaftY + 12} className="stroke-ink-2" strokeWidth="2" markerEnd="url(#rig-arrow)" />
            <text x={(xs[1] + xs[2]) / 2} y="258" textAnchor="middle" className="fill-ink-2 text-[13px]">{load.toLocaleString("en-GB")} lbf radial load</text>
          </g>
        )}
        <defs>
          <marker id="rig-arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" className="fill-ink-2" /></marker>
        </defs>
      </g>
      {bearings.map((b, i) => {
        const x = xs[i];
        const body = (
          <g>
            {/* pillow-block housing */}
            <rect x={x - 46} y={shaftY - 44} width="92" height="88" rx="10" className={`fill-paper-2 ${b.selected ? "stroke-ink" : STROKE[b.level]}`} strokeWidth={b.selected ? 3 : 2} />
            <rect x={x - 62} y={shaftY + 44} width="124" height="12" rx="2" className="fill-paper-3 stroke-rule-2" strokeWidth="1" />
            <circle cx={x} cy={shaftY} r="30" className={`${FILL[b.level]} opacity-25`} />
            <circle cx={x} cy={shaftY} r="30" fill="none" className={STROKE[b.level]} strokeWidth="2" />
            <circle cx={x} cy={shaftY} r="12" className="fill-paper-3 stroke-rule-2" strokeWidth="1" />
            {/* accelerometer on top of the housing */}
            <rect x={x - 9} y={shaftY - 66} width="18" height="22" rx="3" className={b.signalLost ? "fill-unknown" : "fill-cool"} />
            <line x1={x} y1={shaftY - 66} x2={x} y2={shaftY - 80} className="stroke-muted" strokeWidth="1.5" />
            <text x={x} y={shaftY - 88} textAnchor="middle" className="fill-muted text-[12px]">{b.signalLost ? "signal lost" : b.sensor ?? "accelerometer"}</text>
            <text x={x} y="28" textAnchor="middle" className="measured fill-ink text-[16px]">{b.id}</text>
            <text x={x} y={shaftY + 80} textAnchor="middle" className="fill-ink-2 text-[14px]">{b.status}</text>
          </g>
        );
        return b.href
          ? <a key={b.id} href={b.href} aria-label={`${b.id}, ${b.status}${b.signalLost ? ", signal lost" : ""}`} aria-current={b.selected ? "true" : undefined} className="cursor-pointer [&:hover_rect:first-child]:stroke-ink">{body}</a>
          : <g key={b.id}>{body}</g>;
      })}
    </svg>
    </div>
  );
}
