import Link from "next/link";
import { MiniTrace } from "@/components/charts/SeriesChart";
import { OriginTag } from "@/components/app/OriginTag";
import { StatusChip } from "@/components/StatusChip";
import { LimitGauge } from "@/components/industrial/Gauge";
import { dateTime, int, num, sig } from "@/lib/format";
import {
  sensorKind, STATUS_ORDER, statusLevel, statusWord,
  type IndComponent, type IndEvent, type IndSensor, type Maintenance, type MachineDetail, type When,
} from "@/lib/industrial";

export function when(w: When): string {
  if (w.timestamp) return dateTime(w.timestamp);
  if (w.elapsed_h !== null) return `${num(w.elapsed_h, 2)} h into run`;
  return `window ${w.seq} (${w.segment.split("/").pop()})`;
}

export function sensorStatusText(s: { status: string; simulated_alerts?: boolean }): string {
  return s.simulated_alerts && s.status !== "NORMAL" ? `Simulated ${statusWord(s.status).toLowerCase()}` : statusWord(s.status);
}

const STRIP: Record<string, string> = { NORMAL: "bg-ok", ADVISORY: "bg-advisory", ALARM: "bg-critical", NO_SIGNAL: "bg-unknown" };
const SOFT: Record<string, string> = { NORMAL: "bg-ok-soft", ADVISORY: "bg-advisory-soft", ALARM: "bg-critical-soft", NO_SIGNAL: "bg-unknown-soft" };

/** One sensor: what it measures, its latest reading large, where that sits against its limits, and a short trend. */
export function SensorCard({ s, href, selected = false }: { s: IndSensor; href: string; selected?: boolean }) {
  const k = sensorKind(s.unit);
  const real = s.origin === "real_public_dataset";
  const L = s.latest;
  return (
    <article className={`panel flex flex-col gap-2 overflow-hidden p-4 pl-5 ${selected ? "ring-2 ring-cool" : ""}`} aria-label={`${k.word} sensor ${s.sensor_id}`}>
      <span aria-hidden className={`absolute inset-y-0 left-0 w-1 ${STRIP[s.status]}`} />
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm text-ink"><span aria-hidden className="measured mr-1.5 inline-grid size-5 place-items-center rounded-full bg-paper-3 text-[10px] text-ink-2">{k.glyph}</span>{k.word}</p>
          <p className="measured truncate text-xs text-muted" title={s.name}>{s.sensor_id} · {s.name}</p>
        </div>
        <StatusChip level={statusLevel(s.status)}>{sensorStatusText(s)}</StatusChip>
      </header>
      <p className="flex items-baseline gap-1.5">
        {L && L.value !== null
          ? <><span className="measured text-2xl text-ink">{sig(L.value)}</span><span className="text-sm text-muted">{s.unit}</span></>
          : <span className="text-sm text-muted">No reading</span>}
      </p>
      {real && L?.score !== null && L?.score !== undefined && (
        <p className="-mt-1 text-xs text-muted">Model reconstruction error <span className="measured text-ink-2">{sig(L.score)}</span>{L.threshold ? <>, threshold <span className="measured">{sig(L.threshold)}</span></> : null}</p>
      )}
      <LimitGauge s={s} />
      <p className="text-xs text-muted">
        {s.limits ? `Advisory ${s.limits.direction === "high" ? "≥" : "≤"} ${sig(s.limits.advisory)}, alarm ${s.limits.direction === "high" ? "≥" : "≤"} ${sig(s.limits.alarm)} ${s.unit}` : real ? "Advisory when the model flags a snapshot; alarm on 3 or more in a row" : "No limits defined"}
      </p>
      <MiniTrace values={s.sparkline} refs={s.limits ? [s.limits.advisory, s.limits.alarm] : []} label={`${s.sensor_id} trend, last ${s.sparkline.length} points${s.limits ? ", dashed lines are the limits" : ""}`} />
      <footer className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
        <OriginTag origin={s.origin} />
        <span className="text-muted">{L ? when(L) : ""}</span>
        <Link href={href} aria-label={`Inspect ${s.sensor_id}`} className="basis-full">Open full chart and provenance</Link>
      </footer>
    </article>
  );
}

/** The selected component: what it does, its status and every sensor on it. */
export function ComponentPanel({ c, sensorHref, closeHref, sid }: { c: IndComponent; sensorHref: (id: string) => string; closeHref: string; sid?: string }) {
  return (
    <section aria-labelledby="component-title" className="panel overflow-hidden" id="component">
      <header className={`flex flex-wrap items-start justify-between gap-3 border-b border-rule px-5 py-4 ${SOFT[c.status]}`}>
        <div>
          <p className="text-xs text-muted">Selected component</p>
          <h3 id="component-title" className="text-lg font-normal text-ink">{c.name}</h3>
          <p className="measured text-xs text-muted">{c.component_id} · {c.type}</p>
        </div>
        <div className="flex items-center gap-3">
          <StatusChip level={statusLevel(c.status)}>{statusWord(c.status)}</StatusChip>
          <Link href={closeHref} className="text-sm" aria-label="Close component">Close</Link>
        </div>
      </header>
      <div className="px-5 py-4">
        {c.role && <p className="text-sm text-ink-2"><span className="text-muted">What it does: </span>{c.role}.</p>}
        <p className="mt-1 text-xs text-muted">Status is the worst latest status of its {c.sensor_count} sensors.</p>
      </div>
      <div className="grid gap-3 px-5 pb-5 sm:grid-cols-2 lg:grid-cols-1 2xl:grid-cols-2">
        {(c.sensors ?? []).map((s) => <SensorCard key={s.sensor_id} s={s} href={sensorHref(s.sensor_id)} selected={s.sensor_id === sid} />)}
      </div>
    </section>
  );
}

/** Without a selection: the components as a list to choose from, worst first. */
export function ComponentPicker({ components, href }: { components: IndComponent[]; href: (id: string) => string }) {
  const sorted = [...components].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);
  return (
    <section aria-labelledby="pick-title" className="panel p-5">
      <h3 id="pick-title" className="text-base font-normal text-ink">Components</h3>
      <p className="mt-1 text-sm text-muted">Select a marker on the drawing, or a component here, to see its sensors.</p>
      <ul className="mt-4 flex flex-col gap-2">
        {sorted.map((c) => (
          <li key={c.component_id}>
            <Link href={href(c.component_id)} className="flex items-center justify-between gap-3 rounded-md border border-rule px-3 py-2 text-ink no-underline hover:border-rule-2 hover:bg-paper-3">
              <span><span aria-hidden className={`mr-2 inline-block size-2.5 rounded-full ${STRIP[c.status]}`} />{c.name}<span className="block pl-[1.1rem] text-xs text-muted">{c.role}</span></span>
              <StatusChip level={statusLevel(c.status)}>{statusWord(c.status)}</StatusChip>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

type Lookup = Map<string, { machine: MachineDetail; component?: IndComponent; sensor?: IndSensor }>;

/** sensor id -> where it sits; built from the machine details so alert cards can name things and quote limits. */
export function sensorLookup(machines: MachineDetail[]): Lookup {
  const m: Lookup = new Map();
  for (const md of machines) for (const c of md.components) for (const s of c.sensors ?? []) m.set(s.sensor_id, { machine: md, component: c, sensor: s });
  return m;
}

function detected(e: IndEvent, s?: IndSensor): string {
  const kind = sensorKind(e.unit).word.toLowerCase();
  if (e.peak_score !== null && e.threshold) {
    return `The model flagged ${int(e.samples)} snapshots in a row on the ${kind} signal. Peak reconstruction error ${sig(e.peak_score)}, which is ${sig(e.peak_score / e.threshold)} times the threshold of ${sig(e.threshold)}.`;
  }
  const lim = s?.limits;
  const level = e.severity === "ALARM" ? "alarm" : "advisory";
  const side = lim?.direction === "low" ? "below" : "above";
  const limit = lim ? ` ${lim.direction === "low" ? "≤" : "≥"} ${sig(e.severity === "ALARM" ? lim.alarm : lim.advisory)} ${e.unit}` : "";
  return `${sensorKind(e.unit).word} ${side} its ${level} limit${limit} for ${int(e.samples)} hourly samples. ${lim?.direction === "low" ? "Lowest" : "Highest"} value ${sig(e.peak_value)} ${e.unit}.`;
}

/** Active alerts as cards; each links to its component on the machine drawing. */
export function AlertCards({ events, lookup, current }: { events: IndEvent[]; lookup: Lookup; current?: string }) {
  if (!events.length) return <div className="panel p-6 text-sm text-muted">No active alerts. Every sensor is within its limits.</div>;
  const sorted = [...events].sort((a, b) => STATUS_ORDER[a.severity] - STATUS_ORDER[b.severity] || a.machine_id.localeCompare(b.machine_id));
  return (
    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {sorted.map((e) => {
        const at = lookup.get(e.sensor_id);
        const sev = e.simulated ? `Simulated ${statusWord(e.severity).toLowerCase()}` : statusWord(e.severity);
        return (
          <li key={e.event_id} className="panel flex flex-col overflow-hidden pl-1" aria-label={`${sev}: ${at?.machine.name ?? e.machine_id}, ${at?.component?.name ?? e.component_id}`}>
            <span aria-hidden className={`absolute inset-y-0 left-0 w-1.5 ${STRIP[e.severity]}`} />
            <div className={`flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 ${SOFT[e.severity]}`}>
              <StatusChip level={statusLevel(e.severity)}>{sev}</StatusChip>
              {e.machine_id === current && <span className="text-xs text-ink-2">On the selected machine</span>}
            </div>
            <div className="flex flex-1 flex-col gap-2 px-4 py-3 text-sm">
              <p className="text-ink"><span className="text-base">{at?.component?.name ?? e.component_id}</span><span className="block text-xs text-muted">{at?.machine.name ?? e.machine_id} · <span className="measured">{e.sensor_id}</span> {sensorKind(e.unit).word.toLowerCase()}</span></p>
              <p className="text-ink-2">{detected(e, at?.sensor)}</p>
              <p className="text-xs text-muted">Rule: {e.rule}. Since {when(e.start)}{e.ongoing ? ", still active" : ""}.</p>
              {e.label_detail && <p className="text-xs text-muted">Dataset label at the peak: {e.label_detail}</p>}
              <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-2">
                <OriginTag origin={e.origin} />
                <Link href={`/app/machines?tab=plant&${new URLSearchParams({ machine: e.machine_id, component: e.component_id, sensor: e.sensor_id })}#twin`}>Show on machine</Link>
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Alarm and advisory counts per machine as a row of small bars. */
export function AlertSummary({ events, machines }: { events: IndEvent[]; machines: { machine_id: string; name: string }[] }) {
  const max = Math.max(1, ...machines.map((m) => events.filter((e) => e.machine_id === m.machine_id).length));
  return (
    <ul className="panels sm:grid-cols-3" aria-label="Active alerts per machine">
      {machines.map((m) => {
        const mine = events.filter((e) => e.machine_id === m.machine_id);
        const al = mine.filter((e) => e.severity === "ALARM").length, ad = mine.length - al;
        return (
          <li key={m.machine_id} className="p-4 text-sm">
            <p className="text-ink">{m.name}</p>
            <div className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-paper-3" aria-hidden>
              <span className="bg-critical" style={{ width: `${(al / max) * 100}%` }} />
              <span className="bg-advisory" style={{ width: `${(ad / max) * 100}%` }} />
            </div>
            <p className="measured mt-2 text-xs text-ink-2">{al} alarm · {ad} advisory</p>
          </li>
        );
      })}
    </ul>
  );
}

/** Events on a timeline per clock: simulated time and each recorded dataset's own axis are never merged. */
export function EventTimeline({ events, componentName }: { events: IndEvent[]; componentName: (id: string) => string }) {
  if (!events.length) return <div className="panel p-6 text-sm text-muted">No events on this machine.</div>;
  const groups = new Map<string, IndEvent[]>();
  for (const e of events) {
    const key = e.simulated ? "Simulated clock (synthetic telemetry)" : `Recorded clock of the replayed dataset on ${e.sensor_id}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  return (
    <div className="flex flex-col gap-6">
      {[...groups].map(([clock, list]) => (
        <div key={clock}>
          <h3 className="mb-2 text-sm font-normal text-muted">{clock}</h3>
          <ol className="relative ml-2 border-l border-rule-2">
            {[...list].sort((a, b) => a.start.seq - b.start.seq).map((e) => (
              <li key={e.event_id} className="relative pb-3 pl-5 last:pb-0">
                <span aria-hidden className={`absolute top-3.5 -left-[6.5px] size-3 rounded-full ring-4 ring-paper ${STRIP[e.severity]}`} />
                <details className="panel group">
                  <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                    <StatusChip level={statusLevel(e.severity)}>{e.simulated ? `Simulated ${statusWord(e.severity).toLowerCase()}` : statusWord(e.severity)}</StatusChip>
                    <span className="text-ink">{componentName(e.component_id)}</span>
                    <span className="text-muted">{sensorKind(e.unit).word} · <span className="measured">{e.sensor_id}</span></span>
                    <span className="measured ml-auto text-xs text-ink-2">{when(e.start)} → {e.ongoing ? "still active" : when(e.end)}</span>
                  </summary>
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 border-t border-rule px-4 py-3 text-xs">
                    <dt className="text-muted">Samples</dt><dd className="measured">{int(e.samples)}</dd>
                    <dt className="text-muted">Peak</dt><dd className="measured">{e.peak_score !== null ? `error ${sig(e.peak_score)} (threshold ${sig(e.threshold)}) · value ${sig(e.peak_value)} ${e.unit}` : `${sig(e.peak_value)} ${e.unit}`}</dd>
                    <dt className="text-muted">Rule</dt><dd>{e.rule}</dd>
                    {e.label_detail && <><dt className="text-muted">Dataset label</dt><dd>{e.label_detail}</dd></>}
                    <dt className="text-muted">Data</dt><dd><OriginTag origin={e.origin} /></dd>
                    <dt className="text-muted">Sensor</dt><dd>{e.sensor_name}</dd>
                  </dl>
                </details>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </div>
  );
}

/** Maintenance records, newest first. */
export function MaintenanceTimeline({ rows, componentName }: { rows: Maintenance[]; componentName: (id: string) => string }) {
  if (!rows.length) return <div className="panel p-6 text-sm text-muted">No maintenance records.</div>;
  const sorted = [...rows].sort((a, b) => (b.performed_at ?? "").localeCompare(a.performed_at ?? ""));
  return (
    <ol className="relative ml-2 border-l border-rule-2">
      {sorted.map((r) => {
        const synthetic = r.maintenance_type.startsWith("SIMULATED_");
        return (
          <li key={r.maintenance_id} className="relative pb-3 pl-5 last:pb-0">
            <span aria-hidden className="absolute top-3.5 -left-[6.5px] size-3 rounded-full bg-cool ring-4 ring-paper" />
            <details className="panel">
              <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                <span className="measured text-xs text-ink-2">{r.performed_at ? dateTime(r.performed_at) : "date n/a"}</span>
                <span className="text-ink">{r.component_id ? componentName(r.component_id) : "Whole machine"}</span>
                {synthetic ? <StatusChip level="unknown">Synthetic record</StatusChip> : <span className="text-xs text-muted">{r.maintenance_type}</span>}
                <span className="basis-full truncate text-xs text-muted">{r.description}</span>
              </summary>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 border-t border-rule px-4 py-3 text-xs">
                <dt className="text-muted">Record</dt><dd className="text-ink-2">{r.description}</dd>
                <dt className="text-muted">Type</dt><dd className="measured">{r.maintenance_type}</dd>
                <dt className="text-muted">Component</dt><dd className="measured">{r.component_id ?? r.machine_id}</dd>
                <dt className="text-muted">Record id</dt><dd className="measured">{r.maintenance_id}</dd>
              </dl>
            </details>
          </li>
        );
      })}
    </ol>
  );
}
