import { num } from "@/lib/format";

/**
 * ISO 10816-3 zones as one horizontal band (A | B | C | D) on a mm/s axis with a marker at the
 * estimated velocity. Replaces the gauge: same information, readable at a glance, honest scale.
 */
export function ZoneBand({ velocity, bounds, upper }: { velocity: number | null; bounds: [number, number, number]; upper?: number | null }) {
  const [ab, bc, cd] = bounds;
  const max = Math.max(cd * 1.6, (velocity ?? 0) * 1.1);
  const pct = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  const zones = [
    { z: "A", from: 0, to: ab, cls: "bg-ok-soft", word: "Good" },
    { z: "B", from: ab, to: bc, cls: "bg-ok-soft/60", word: "Acceptable" },
    { z: "C", from: bc, to: cd, cls: "bg-advisory-soft", word: "Unsatisfactory" },
    { z: "D", from: cd, to: max, cls: "bg-critical-soft", word: "Dangerous" },
  ];
  return (
    <figure>
      <div className="relative">
        <div className="flex h-12 overflow-hidden rounded-control border border-rule">
          {zones.map((z) => (
            <div key={z.z} className={`${z.cls} flex flex-col justify-center border-r border-rule px-2 last:border-r-0`} style={{ width: pct(z.to - z.from) }}>
              <span className="text-sm font-medium text-ink">Zone {z.z}</span>
              <span className="hidden text-xs text-muted sm:block">{z.word}</span>
            </div>
          ))}
        </div>
        {velocity !== null && (
          <div className="absolute -top-2 -bottom-2 w-0.5 bg-ink" style={{ left: pct(velocity) }} aria-hidden>
            <span className="measured absolute -top-6 left-1/2 -translate-x-1/2 text-sm whitespace-nowrap text-ink">{num(velocity, 2)}</span>
          </div>
        )}
        {upper ? (
          <div className="absolute -bottom-2 h-3 w-0.5 bg-muted" style={{ left: pct(upper) }} aria-hidden />
        ) : null}
      </div>
      <div className="measured relative mt-3 h-4 text-xs text-muted" aria-hidden>
        {[0, ab, bc, cd].map((b) => <span key={b} className="absolute -translate-x-1/2" style={{ left: pct(b) }}>{num(b, 1)}</span>)}
      </div>
      <figcaption className="mt-2 text-xs text-muted">Velocity in mm/s RMS, Group limits {num(ab, 1)} / {num(bc, 1)} / {num(cd, 1)}.{velocity !== null ? ` Marker at ${num(velocity, 2)} mm/s.` : ""}</figcaption>
    </figure>
  );
}
