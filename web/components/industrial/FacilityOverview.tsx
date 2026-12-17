import Link from "next/link";
import { OriginTag } from "@/components/app/OriginTag";
import { StatusChip } from "@/components/StatusChip";
import { MachineTwin } from "@/components/industrial/MachineTwin";
import { num } from "@/lib/format";
import { statusLevel, statusWord, type Facility, type IndStatus } from "@/lib/industrial";

const BAR: Record<IndStatus, string> = { ALARM: "bg-critical", ADVISORY: "bg-advisory", NO_SIGNAL: "bg-unknown", NORMAL: "bg-ok" };
const RING: Record<IndStatus, string> = { ALARM: "border-critical", ADVISORY: "border-advisory", NO_SIGNAL: "border-unknown", NORMAL: "border-ok" };
const ORDER: IndStatus[] = ["ALARM", "ADVISORY", "NO_SIGNAL", "NORMAL"];

const href = (p: Record<string, string>, hash = "twin") => `/app/machines?tab=plant&${new URLSearchParams(p)}#${hash}`;

/** The top of the page: how many machines, which need attention, where the problems are, and what the data is. */
export function FacilityOverview({ f, selected }: { f: Facility; selected: string }) {
  const ms = f.machines;
  const attention = ms.filter((m) => m.status !== "NORMAL");
  const comp: Record<IndStatus, number> = { ALARM: 0, ADVISORY: 0, NO_SIGNAL: 0, NORMAL: 0 };
  for (const m of ms) for (const c of m.components) comp[c.status] += 1;
  const total = ms.reduce((n, m) => n + m.components.length, 0) || 1;
  const alerts = (id: string, sev: "ALARM" | "ADVISORY") => f.active_alerts.filter((e) => e.machine_id === id && e.severity === sev).length;
  const sensors = (m: (typeof ms)[number]) => Object.values(m.sensor_origins).reduce((a, b) => a + b, 0);

  return (
    <section aria-labelledby="s-facility-overview" className="mt-8">
      <h2 id="s-facility-overview" className="sr-only">Facility overview</h2>
      <div className="panel grid gap-6 p-5 lg:grid-cols-[1.2fr_1fr]">
        <div>
          <p className="text-sm text-muted">{f.factory.name}{f.factory.location ? ` · ${f.factory.location}` : ""}</p>
          <p className="mt-1 flex flex-wrap gap-x-5 text-2xl text-ink">
            <span><span className="measured">{ms.length}</span> machines monitored</span>
            <span className={attention.length ? "text-critical" : "text-ok"}><span className="measured">{attention.length}</span> need attention</span>
            <span className="text-ok"><span className="measured">{ms.length - attention.length}</span> healthy</span>
          </p>
          <p className="mt-2 text-sm text-ink-2">
            {attention.length
              ? <>Problems at: {attention.map((m, i) => <span key={m.machine_id}>{i ? "; " : ""}<Link href={href({ machine: m.machine_id })}>{m.name}</Link> ({m.components.filter((c) => c.status !== "NORMAL").map((c) => `${c.name.toLowerCase()} ${statusWord(c.status).toLowerCase()}`).join(", ")})</span>)}.</>
              : "Every component is within its limits."}
          </p>
        </div>
        <div>
          <p className="text-sm text-muted">{total} components by status</p>
          <div className="mt-2 flex h-4 overflow-hidden rounded-full bg-paper-3" role="img" aria-label={ORDER.map((s) => `${comp[s]} ${statusWord(s).toLowerCase()}`).join(", ")}>
            {ORDER.map((s) => comp[s] ? <span key={s} className={`${BAR[s]} border-r-2 border-paper-2 last:border-r-0`} style={{ width: `${(comp[s] / total) * 100}%` }} /> : null)}
          </div>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
            {ORDER.filter((s) => comp[s]).map((s) => <li key={s}><span aria-hidden className={`mr-1.5 inline-block size-2.5 rounded-full ${BAR[s]}`} /><span className="measured">{comp[s]}</span> {statusWord(s).toLowerCase()}</li>)}
          </ul>
          <ul className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted" aria-label="Sensors by data origin">
            {(["real_public_dataset", "synthetic", "live"] as const).map((o) => <li key={o} className="flex items-center gap-1.5"><OriginTag origin={o} /><span className="measured text-ink-2">{f.origins[o].sensors}</span> sensors</li>)}
          </ul>
        </div>
      </div>

      {/* Plant schematic: all three machines are motor driven, so one electrical supply feeds them. Not to scale. */}
      <div className="mt-6" id="machines">
        <div className="hidden items-center gap-3 px-2 text-xs text-muted md:flex" aria-hidden>
          <span>Plant electrical supply</span><span className="h-0.5 flex-1 bg-rule-2" /><span>schematic, not to scale</span>
        </div>
        <ul className="grid gap-4 md:grid-cols-3" aria-label="Machines">
          {ms.map((m) => {
            const on = m.machine_id === selected;
            const al = alerts(m.machine_id, "ALARM"), ad = alerts(m.machine_id, "ADVISORY");
            return (
              <li key={m.machine_id} className="relative flex flex-col">
                <span aria-hidden className="mx-auto hidden h-5 w-0.5 bg-rule-2 md:block" />
                <article aria-labelledby={`m-${m.machine_id}`} className={`panel flex flex-1 flex-col border-t-4 ${RING[m.status]} ${on ? "ring-2 ring-cool" : ""}`}>
                  <header className="flex items-start justify-between gap-3 px-4 pt-4">
                    <div className="min-w-0">
                      <h3 id={`m-${m.machine_id}`} className="text-base font-normal"><Link href={href({ machine: m.machine_id })} className="text-ink">{m.name}</Link></h3>
                      <p className="measured text-xs text-muted">{m.machine_id} · {m.type}</p>
                    </div>
                    <StatusChip level={statusLevel(m.status)}>{statusWord(m.status)}</StatusChip>
                  </header>
                  <div className="px-2 pt-1">
                    <MachineTwin machineId={m.machine_id} machineType={m.type} machineName={m.name} components={m.components}
                      componentHref={(c) => href({ machine: m.machine_id, component: c })} />
                  </div>
                  <dl className="grid grid-cols-4 gap-px border-t border-rule bg-rule text-center">
                    {[["Components", m.components.length], ["Sensors", sensors(m)], ["Alarms", al], ["Advisories", ad]].map(([k, v]) => (
                      <div key={k} className="bg-paper-2 px-1 py-2">
                        <dt className="text-[11px] text-muted">{k}</dt>
                        <dd className={`measured text-lg ${k === "Alarms" && v ? "text-critical" : k === "Advisories" && v ? "text-advisory" : "text-ink"}`}>{v}</dd>
                      </div>
                    ))}
                  </dl>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule px-4 py-3 text-xs">
                    <span className="text-ink-2">
                      <span aria-hidden className={`mr-1.5 inline-block size-2 rounded-full ${m.operating_state.running ? "bg-ok" : "bg-unknown"}`} />
                      {m.operating_state.running ? "Running" : "Stopped"}{m.operating_state.speed_rpm !== null && <span className="measured"> · {num(m.operating_state.speed_rpm, 0)} rpm</span>}
                      {m.operating_state.simulated && <span className="text-muted"> (simulated)</span>}
                    </span>
                    <Link href={href({ machine: m.machine_id })}>Open {m.machine_id}</Link>
                  </div>
                </article>
                {m.duty && <p className="mt-2 px-1 text-xs text-muted"><span aria-hidden>↓ </span>{m.duty}</p>}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
