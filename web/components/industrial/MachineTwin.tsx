import { artFor, VIEW, type Spot } from "@/components/industrial/MachineArt";
import { sensorKind, statusWord, type IndStatus, type Origin } from "@/lib/industrial";

const FILL: Record<string, string> = { NORMAL: "fill-ok", ADVISORY: "fill-advisory", ALARM: "fill-critical", NO_SIGNAL: "fill-unknown" };

export type TwinSensor = { sensor_id: string; name: string; unit: string; origin: Origin; status: IndStatus };
export type TwinComponent = { component_id: string; name: string; status: IndStatus; sensors?: TwinSensor[] };

/** The status as a shape as well as a colour: a tick, an exclamation mark or a question mark. */
function StatusGlyph({ status, x, y, r }: { status: string; x: number; y: number; r: number }) {
  const k = r / 13;
  if (status === "NORMAL") {
    return <path d={`M${x - 5 * k} ${y} l${3.5 * k} ${4 * k} l${7 * k} ${-8 * k}`} className="fill-none stroke-paper-3" strokeWidth={2.4 * k} strokeLinecap="round" strokeLinejoin="round" />;
  }
  return <text x={x} y={y} dy="0.36em" textAnchor="middle" className="fill-paper-3 font-bold" style={{ fontSize: 15 * k }}>{status === "NO_SIGNAL" ? "?" : "!"}</text>;
}

function Highlight({ spot }: { spot: Spot }) {
  const b = spot.region;
  return b.round
    ? <ellipse cx={b.x + b.w / 2} cy={b.y + b.h / 2} rx={b.w / 2 + 6} ry={b.h / 2 + 6} className="fill-cool/15 stroke-cool" strokeWidth="2" />
    : <rect x={b.x - 5} y={b.y - 5} width={b.w + 10} height={b.h + 10} rx="6" className="fill-cool/15 stroke-cool" strokeWidth="2" />;
}

/**
 * A machine drawing with its monitored components marked at illustrative positions. Every marker is a link.
 * `full` adds labels, sensor markers and the legend; the compact form (overview tiles) shows components only.
 */
export function MachineTwin({ machineId, machineType, machineName, components, selected, componentHref, sensorHref, full = false }: {
  machineId: string; machineType: string; machineName: string; components: TwinComponent[]; selected?: string;
  componentHref: (componentId: string) => string; sensorHref?: (sensorId: string, componentId: string) => string; full?: boolean;
}) {
  const art = artFor(machineType);
  if (!art) return <p className="text-sm text-muted">No drawing for this machine type; its components are listed below.</p>;
  const placed = components.filter((c) => art.spots[c.name]);
  const unplaced = components.filter((c) => !art.spots[c.name]);
  const sel = placed.find((c) => c.component_id === selected);
  const R = full ? 13 : 16;
  return (
    <figure>
      <svg viewBox={`0 0 ${VIEW.w} ${VIEW.h}`} role="group" aria-label={`${machineName} (${machineId}): ${art.title}. Component positions are illustrative.`} className="block h-auto w-full">
        <title>{`${machineName}: ${art.title}`}</title>
        <art.Drawing />
        {sel && <Highlight spot={art.spots[sel.name]} />}
        {full && placed.map((c) => {
          const s = art.spots[c.name];
          const [lx, ly] = s.label;
          return (
            <g key={`l-${c.component_id}`} aria-hidden>
              <line x1={s.x} y1={s.y} x2={lx} y2={ly + (ly < s.y ? 6 : -14)} className="stroke-rule-2" strokeWidth="1" strokeDasharray="2 2" />
              <text x={lx} y={ly} textAnchor="middle" className={`text-[13px] ${c.component_id === selected ? "fill-cool font-medium" : "fill-ink"}`}>{c.name}</text>
            </g>
          );
        })}
        {full && sensorHref && placed.flatMap((c) => (c.sensors ?? []).map((sn) => {
          const k = sensorKind(sn.unit);
          const pos = art.spots[c.name].sensors[k.glyph];
          if (!pos) return null;
          return (
            <a key={sn.sensor_id} href={sensorHref(sn.sensor_id, c.component_id)} aria-label={`Sensor ${sn.sensor_id}, ${k.word}, ${sn.origin === "synthetic" ? "synthetic" : "real replayed data"}: ${statusWord(sn.status)}`} className="group">
              <title>{`${sn.name} (${sn.sensor_id}) · ${k.word} · ${sn.origin === "synthetic" ? "synthetic data" : "real replayed public data"} · ${statusWord(sn.status)}`}</title>
              <circle cx={pos[0]} cy={pos[1]} r={11} className={`fill-paper-3 ${sn.origin === "synthetic" ? "stroke-ink-2" : "stroke-ink"}`} strokeWidth="1.5" strokeDasharray={sn.origin === "synthetic" ? "3 2" : undefined} />
              <circle cx={pos[0]} cy={pos[1]} r={7.5} className={`${FILL[sn.status]} transition-opacity duration-[var(--dur-micro)] group-hover:opacity-80`} />
              <text x={pos[0]} y={pos[1]} dy="0.35em" textAnchor="middle" className="fill-paper-3 text-[9px] font-bold">{k.glyph}</text>
            </a>
          );
        }))}
        {placed.map((c) => {
          const s = art.spots[c.name];
          const on = c.component_id === selected;
          return (
            <a key={c.component_id} href={componentHref(c.component_id)} aria-label={`${c.name}: ${statusWord(c.status)}`} aria-current={on ? "true" : undefined} className="group">
              <title>{`${c.name} · ${statusWord(c.status)}`}</title>
              {on && <circle cx={s.x} cy={s.y} r={R + 6} className="fill-none stroke-cool" strokeWidth="2.5" />}
              <circle cx={s.x} cy={s.y} r={R + 8} className="fill-transparent" />
              <circle cx={s.x} cy={s.y} r={R} className={`${FILL[c.status]} stroke-paper-3 transition-[stroke-width] duration-[var(--dur-micro)] group-hover:stroke-[4]`} strokeWidth="2.5" />
              <StatusGlyph status={c.status} x={s.x} y={s.y} r={R} />
            </a>
          );
        })}
      </svg>
      {full && (
        <figcaption className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted">
          <span className="flex items-center gap-1.5"><Dot cls="bg-ok" /> Normal ✓</span>
          <span className="flex items-center gap-1.5"><Dot cls="bg-advisory" /> Advisory !</span>
          <span className="flex items-center gap-1.5"><Dot cls="bg-critical" /> Alarm !</span>
          <span className="flex items-center gap-1.5"><span className="inline-block size-3 rounded-full border-[1.5px] border-ink" /> sensor, real replayed data</span>
          <span className="flex items-center gap-1.5"><span className="inline-block size-3 rounded-full border-[1.5px] border-dashed border-ink-2" /> sensor, synthetic</span>
          <span>Letters: V vibration · T temperature · P pressure · F flow · N speed · X shaft position · I current</span>
          <span className="basis-full">Drawing and positions are illustrative, not measured sensor locations. Parts marked &quot;not monitored&quot; have no sensors.</span>
        </figcaption>
      )}
      {unplaced.length > 0 && (
        <p className="mt-2 text-xs text-muted">Not placed on the drawing: {unplaced.map((c) => `${c.name} (${statusWord(c.status)})`).join(", ")}.</p>
      )}
    </figure>
  );
}

function Dot({ cls }: { cls: string }) {
  return <span aria-hidden className={`inline-block size-3 rounded-full ${cls}`} />;
}
