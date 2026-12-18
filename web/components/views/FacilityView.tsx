import Link from "next/link";
import { Callout, Facts, ViewHeader, Section, Segmented, TechnicalDetails } from "@/components/app/Page";
import { FacilityOverview } from "@/components/industrial/FacilityOverview";
import { MachineTwin } from "@/components/industrial/MachineTwin";
import { AlertCards, AlertSummary, ComponentPanel, ComponentPicker, EventTimeline, MaintenanceTimeline, SensorCard, sensorLookup, sensorStatusText, when } from "@/components/industrial/Parts";
import { MiniTrace, SeriesChart, type XPoint } from "@/components/charts/SeriesChart";
import { ErrorState } from "@/components/Notice";
import { OriginTag } from "@/components/app/OriginTag";
import { StatusChip } from "@/components/StatusChip";
import { api, demoRequested, one } from "@/lib/api";
import { requirePermission } from "@/lib/auth";
import { dateTime, int, sig } from "@/lib/format";
import { statusLevel, statusWord, STATUS_ORDER, type Facility, type IndComponent, type IndEvent, type IndSensor, type MachineDetail, type Maintenance, type SensorSeries } from "@/lib/industrial";


function reading(s: IndSensor): React.ReactNode {
  if (!s.latest) return <span className="text-muted">no reading</span>;
  return <><span className="measured text-ink">{sig(s.latest.value)}</span> <span className="text-muted">{s.unit}</span></>;
}

function limitText(s: IndSensor): React.ReactNode {
  if (s.limits) {
    const op = s.limits.direction === "high" ? "≥" : "≤";
    return <span className="measured">{op} {sig(s.limits.advisory)} / {op} {sig(s.limits.alarm)} {s.unit}</span>;
  }
  if (s.latest?.threshold !== null && s.latest?.threshold !== undefined) {
    return <span><span className="measured">error {sig(s.latest.score)}</span> vs <span className="measured">threshold {sig(s.latest.threshold)}</span></span>;
  }
  return <span className="text-muted">n/a</span>;
}

function EventsTable({ events, caption, showMachine = false }: { events: IndEvent[]; caption: string; showMachine?: boolean }) {
  if (!events.length) return <div className="panel p-6 text-sm text-muted">None.</div>;
  return (
    <div className="panels overflow-x-auto">
      <table className="w-full min-w-[52rem] text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="text-left text-muted">
          <tr className="border-b border-rule">
            {[...(showMachine ? ["Machine"] : []), "Sensor", "Data", "Severity", "From", "To", "Samples", "Peak", "Note"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.event_id} className="border-b border-rule last:border-b-0">
              {showMachine && <td className="measured px-4 py-2.5"><Link href={`/app/machines?tab=plant&machine=${e.machine_id}`}>{e.machine_id}</Link></td>}
              <td className="px-4 py-2.5"><Link href={`/app/machines?tab=plant&machine=${e.machine_id}&sensor=${e.sensor_id}`} className="measured">{e.sensor_id}</Link><span className="block text-xs text-muted">{e.sensor_name}</span></td>
              <td className="px-4 py-2.5"><OriginTag origin={e.origin} /></td>
              <td className="px-4 py-2.5"><StatusChip level={statusLevel(e.severity)}>{e.simulated ? `Simulated ${statusWord(e.severity).toLowerCase()}` : statusWord(e.severity)}</StatusChip></td>
              <td className="measured px-4 py-2.5">{when(e.start)}</td>
              <td className="measured px-4 py-2.5">{e.ongoing ? "open" : when(e.end)}</td>
              <td className="measured px-4 py-2.5 text-right">{int(e.samples)}</td>
              <td className="measured px-4 py-2.5 text-right">{e.peak_score !== null ? `error ${sig(e.peak_score)}` : `${sig(e.peak_value)} ${e.unit}`}</td>
              <td className="px-4 py-2.5 text-xs text-muted">{e.label_detail ?? e.rule}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MaintenanceTable({ rows }: { rows: Maintenance[] }) {
  if (!rows.length) return <div className="panel p-6 text-sm text-muted">No maintenance records.</div>;
  return (
    <div className="panels overflow-x-auto">
      <table className="w-full min-w-[44rem] text-sm">
        <caption className="sr-only">Maintenance records</caption>
        <thead className="text-left text-muted">
          <tr className="border-b border-rule">{["Date, UTC", "Component", "Type", "Record"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.maintenance_id} className="border-b border-rule last:border-b-0">
              <td className="measured px-4 py-2.5 whitespace-nowrap">{r.performed_at ? dateTime(r.performed_at) : "n/a"}</td>
              <td className="measured px-4 py-2.5">{r.component_id ?? r.machine_id}</td>
              <td className="px-4 py-2.5">{r.maintenance_type.startsWith("SIMULATED_") ? <StatusChip level="unknown">Synthetic record</StatusChip> : r.maintenance_type}</td>
              <td className="px-4 py-2.5 text-ink-2">{r.description}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SensorView({ s }: { s: SensorSeries }) {
  const real = s.origin === "real_public_dataset";
  const axis = real ? s.real_source?.time_axis : "timestamp";
  const t0 = s.points.find((p) => p.timestamp)?.timestamp;
  const xOf = (p: SensorSeries["points"][number]) =>
    axis === "window" ? p.seq : axis === "elapsed" ? (p.elapsed_h ?? 0) : (new Date(p.timestamp as string).getTime() - new Date(t0 as string).getTime()) / 36e5;
  const xLabel = axis === "window" ? "Window index (separate recordings shown one after another; not a time axis)"
    : axis === "elapsed" ? "Hours since the start of the recorded run"
    : real ? `Hours since ${t0 ? dateTime(t0) : "start"} UTC (recorded)` : `Hours since ${t0 ? dateTime(t0) : "start"} UTC (simulated clock)`;
  const breaks = axis === "window" ? s.points.filter((p, i) => i > 0 && p.segment !== s.points[i - 1].segment).map((p) => ({ at: p.seq, label: p.segment.split("/").pop() as string })) : [];
  const tip = (p: SensorSeries["points"][number], v: number | null) => `${statusWord(p.status)} · ${sig(v)}${p.label_detail ? ` · ${p.label_detail}` : ""}`;
  const valuePts: XPoint[] = s.points.map((p) => ({ x: xOf(p), v: p.value, status: real ? undefined : p.status, tip: tip(p, p.value), gap: p.status === "NO_SIGNAL" }));
  const scorePts: XPoint[] = s.points.map((p) => ({ x: xOf(p), v: p.score, status: p.status, tip: tip(p, p.score), gap: p.status === "NO_SIGNAL" }));
  const thr = s.points.find((p) => p.threshold !== null)?.threshold;
  return (
    <Section title={`Sensor ${s.sensor_id}`} note={<OriginTag origin={s.origin} />} id="sensor">
      <p className="mb-3 text-sm text-ink-2">{s.name}: {s.measurement}, {s.unit}. {s.origin_text}</p>
      {real ? (
        <>
          <div className="panel p-4"><SeriesChart points={scorePts} log title={`${s.sensor_id} reconstruction error with the model threshold`} xLabel={xLabel} yLabel="Reconstruction error, log" refs={thr ? [{ at: thr, label: "threshold" }] : []} breaks={breaks} /></div>
          <p className="mt-2 text-xs text-muted">Markers: <StatusChip level="advisory">Advisory</StatusChip> flagged by the model, <StatusChip level="critical">Alarm</StatusChip> flagged on 3 or more consecutive snapshots. Hover a marker for its label.</p>
          <div className="panel mt-4 p-4"><SeriesChart points={valuePts} title={`${s.sensor_id} recorded vibration RMS`} xLabel={xLabel} yLabel={`Recorded ${s.measurement.toLowerCase()}, ${s.unit}`} breaks={breaks} height={200} /></div>
          {s.real_source && (
            <div className="mt-4">
              <Facts rows={[
                ["Dataset", s.real_source.dataset],
                ["Recording", s.real_source.recording],
                ["What was measured", s.real_source.rig],
                ["Ground truth", <>{s.real_source.labels} <StatusChip level={s.real_source.label_kind === "real" ? "ok" : "advisory"}>{s.real_source.label_kind === "real" ? "Real labels" : "Proxy labels"}</StatusChip></>],
                ["Scored by", s.real_source.model],
                ["Threshold", s.real_source.threshold_rule],
                ["Source files", <span key="f" className="measured">{s.real_source.source_files.join(", ")}</span>],
                ...(s.real_source.note ? [["Note", s.real_source.note] as [string, React.ReactNode]] : []),
              ]} />
            </div>
          )}
        </>
      ) : (
        <>
          <div className="panel p-4">
            <SeriesChart points={valuePts} title={`${s.sensor_id} synthetic ${s.measurement.toLowerCase()}`} xLabel={xLabel} yLabel={`Synthetic ${s.measurement.toLowerCase()}, ${s.unit}`}
              refs={s.limits ? [{ at: s.limits.advisory, label: "advisory" }, { at: s.limits.alarm, label: "alarm" }] : []} />
          </div>
          <p className="mt-2 text-xs text-muted">Markers: <StatusChip level="advisory">Simulated advisory</StatusChip> beyond the advisory limit, <StatusChip level="critical">Simulated alarm</StatusChip> beyond the alarm limit.</p>
          {s.limits && <div className="mt-4"><Facts rows={[["Instrument (modelled)", s.instrument], ["Limits", `advisory ${s.limits.direction === "high" ? "≥" : "≤"} ${s.limits.advisory} ${s.unit}, alarm ${s.limits.direction === "high" ? "≥" : "≤"} ${s.limits.alarm} ${s.unit}`], ["Basis of the limits", s.limits.basis], ["Generation", "Deterministic generator; assumptions in docs/INDUSTRIAL_DEMO.md and outputs/industrial/manifest.json"]]} /></div>}
        </>
      )}
    </Section>
  );
}

export async function FacilityView({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  await requirePermission("fleet:read");
  const demo = await demoRequested();
  const header = (
    <ViewHeader title="Industrial Demonstration Plant">
      A three-machine plant that shows how AutoInfra presents a facility. Kept apart from the IMS bearing rig: its readings never enter the rig&apos;s figures.
    </ViewHeader>
  );
  const fac = await api<Facility>("/industrial/facility", { demo });
  if (!fac.ok) {
    const error = fac.error.kind === "not_found" ? { ...fac.error, kind: "error" as const, message: `${fac.error.message}` } : fac.error;
    return <>{header}<div className="mt-8"><ErrorState error={error} what="the demonstration facility" /></div></>;
  }
  const f = fac.data;
  if (!f.machines.length) {
    return <>{header}<div className="mt-8 panel p-6 text-sm text-muted">No machine of the demonstration facility is visible to your account.</div></>;
  }
  const ids = f.machines.map((m) => m.machine_id);
  const mid = ids.includes(one(sp.machine) ?? "") ? (one(sp.machine) as string) : ids[0];
  // Every visible machine's detail: the selected one is drawn, the others name components and limits on the alert cards.
  const details = await Promise.all(ids.map((id) => api<MachineDetail>(`/industrial/machines/${id}`, { demo })));
  const md = details[ids.indexOf(mid)];
  const lookup = sensorLookup(details.flatMap((d) => (d.ok ? [d.data] : [])));
  const allSensors = md.ok ? md.data.components.flatMap((c) => c.sensors ?? []) : [];
  const sensorId = one(sp.sensor);
  const sid = sensorId && allSensors.some((s) => s.sensor_id === sensorId) ? sensorId : undefined;
  const compParam = one(sp.component) ?? (sid ? allSensors.find((s) => s.sensor_id === sid)?.component_id : undefined);
  const comp = md.ok ? md.data.components.find((c) => c.component_id === compParam) : undefined;
  const series = sid ? await api<SensorSeries>(`/industrial/sensors/${sid}/series`, { demo }) : null;
  const href = (p: Record<string, string>, hash = "") => `/app/machines?tab=plant&${new URLSearchParams({ machine: mid, ...p })}${hash}`;
  const componentName = (id: string) => (md.ok ? md.data.components.find((c) => c.component_id === id)?.name : undefined) ?? id;

  return (
    <>
      {header}
      <Callout level="advisory" title={`Demonstration data: ${f.origins.real_public_dataset.sensors} sensors replay real public recordings, ${f.origins.synthetic.sensors} are synthetic, ${f.origins.live.sensors} are live`}>
        {f.disclaimer}
        {f.source === "demo_definition" && <> The database is down: the hierarchy shown comes from the facility definition file, not from PostgreSQL.</>}
      </Callout>

      <FacilityOverview f={f} selected={mid} />

      <div className="mt-12 flex flex-wrap items-end justify-between gap-4" id="machine">
        <Segmented label="Machine" options={ids} value={mid} href={(v) => `/app/machines?tab=plant&machine=${v}#twin`} />
        <p className="text-xs text-muted">Select a machine, then a component marker, to drill down.</p>
      </div>
      {!md.ok ? (
        <div className="mt-6"><ErrorState error={md.error} what={`machine ${mid}`} /></div>
      ) : (
        <>
          <Section title={md.data.name} note={<StatusChip level={statusLevel(md.data.status)}>{statusWord(md.data.status)}</StatusChip>} id="twin">
            <p className="mb-4 max-w-3xl text-sm text-ink-2">
              <span className="measured text-muted">{md.data.machine_id}</span> · {md.data.type}. {md.data.duty ? `${md.data.duty}.` : ""}{" "}
              {md.data.operating_state.running ? "Running" : "Stopped"}{md.data.operating_state.speed_rpm !== null ? ` at ${Math.round(md.data.operating_state.speed_rpm)} rpm` : ""}{md.data.operating_state.simulated ? " (simulated)" : ""}.
            </p>
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
              <div className="panel p-4">
                <MachineTwin full machineId={md.data.machine_id} machineType={md.data.type} machineName={md.data.name} components={md.data.components} selected={comp?.component_id}
                  componentHref={(c) => href({ component: c }, "#twin")} sensorHref={(s, c) => href({ component: c, sensor: s }, "#sensor")} />
              </div>
              {comp
                ? <ComponentPanel c={comp} sid={sid} sensorHref={(s) => href({ component: comp.component_id, sensor: s }, "#sensor")} closeHref={href({}, "#twin")} />
                : <ComponentPicker components={md.data.components} href={(c) => href({ component: c }, "#twin")} />}
            </div>
            <details className="mt-4 text-sm">
              <summary className="cursor-pointer text-muted">Design data of {md.data.machine_id}</summary>
              <div className="mt-3"><Facts rows={[["Machine", <span key="m" className="measured">{md.data.machine_id}</span>], ["Type", md.data.type], ["Duty", md.data.duty ?? "n/a"], ...Object.entries(md.data.rated).map(([k, v]) => [`${k} (design)`, v] as [string, React.ReactNode])]} /></div>
            </details>
          </Section>

          <Section title="Sensor health" note="Every sensor on this machine, worst first. Select one for its full chart and provenance.">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {[...allSensors].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]).map((s) => (
                <SensorCard key={s.sensor_id} s={s} selected={s.sensor_id === sid} href={href({ component: s.component_id, sensor: s.sensor_id }, "#sensor")} />
              ))}
            </div>
            <details className="mt-4" id="sensor-tables">
              <summary className="cursor-pointer text-sm text-muted">Table view: sensors by component</summary>
              <div className="mt-3 flex flex-col gap-4">
                {md.data.components.map((c) => <ComponentTable key={c.component_id} c={c} sid={sid} href={(s) => href({ component: c.component_id, sensor: s }, "#sensor")} />)}
              </div>
            </details>
          </Section>

          {series && (series.ok ? <SensorView s={series.data} /> : <div className="mt-6"><ErrorState error={series.error} what={`sensor ${sid}`} /></div>)}
        </>
      )}

      <Section title="Active alerts" note="All machines. Simulated alerts come from synthetic telemetry; the others from replayed public recordings.">
        <AlertSummary events={f.active_alerts} machines={f.machines} />
        <div className="mt-4"><AlertCards events={f.active_alerts} lookup={lookup} current={mid} /></div>
        <details className="mt-4">
          <summary className="cursor-pointer text-sm text-muted">Table view</summary>
          <div className="mt-3"><EventsTable events={f.active_alerts} caption="Active alerts in the facility" showMachine /></div>
        </details>
      </Section>

      <TechnicalDetails title="Event history, maintenance records and how status is decided">
      {md.ok && (
        <>
          <Section title="Event history" note={`${md.data.name}. ${md.data.rules.event}`}>
            <EventTimeline events={md.data.events} componentName={componentName} />
            <details className="mt-4">
              <summary className="cursor-pointer text-sm text-muted">Table view</summary>
              <div className="mt-3"><EventsTable events={md.data.events} caption={`Event history of ${mid}`} /></div>
            </details>
          </Section>
          <Section title="Maintenance records" note={`${md.data.name}, newest first. Select a record for details.`}>
            <MaintenanceTimeline rows={md.data.maintenance} componentName={componentName} />
            <details className="mt-4">
              <summary className="cursor-pointer text-sm text-muted">Table view</summary>
              <div className="mt-3"><MaintenanceTable rows={md.data.maintenance} /></div>
            </details>
          </Section>
        </>
      )}

      <Section title="How status is decided">
        <Facts rows={[
          ["Synthetic sensors", f.rules.synthetic],
          ["Real (replayed) sensors", f.rules.real],
          ["Events", f.rules.event],
          ["Component", f.rules.component],
          ["Machine", f.rules.machine],
          ["Not claimed", f.rules.not_claimed],
          ["Data origins", <ul key="o" className="flex flex-col gap-1">{(["real_public_dataset", "synthetic", "live"] as const).map((o) => <li key={o}><OriginTag origin={o} /> <span className="measured">{f.origins[o].sensors}</span> sensors. {o === "live" ? "No sensor is connected to live equipment." : f.origins[o].description}</li>)}</ul>],
          ["Drawings", "Illustrations of each machine type. Marker and sensor positions show which part a sensor belongs to; they are not surveyed mounting positions."],
          ["Telemetry file", f.telemetry.available ? <span key="t" className="measured">{f.telemetry.file} · {f.telemetry.generator_version} · sha256 {f.telemetry.telemetry_sha256?.slice(0, 12)}</span> : "missing: run python -m services.industrial.telemetry"],
          ["Hierarchy from", f.source === "postgresql" ? "PostgreSQL (seeded by python -m database.seed_industrial)" : "Facility definition file (database down)"],
        ]} />
      </Section>
      </TechnicalDetails>
    </>
  );
}

function ComponentTable({ c, sid, href }: { c: IndComponent; sid?: string; href: (sensorId: string) => string }) {
  return (
    <article className="panel" aria-labelledby={`c-${c.component_id}`}>
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-5 py-3">
        <div>
          <h3 id={`c-${c.component_id}`} className="text-base font-normal">{c.name} <span className="measured text-xs text-muted">{c.component_id}</span></h3>
          <p className="text-xs text-muted">{c.type}{c.role ? ` · ${c.role}` : ""}</p>
        </div>
        <StatusChip level={statusLevel(c.status)}>{statusWord(c.status)}</StatusChip>
      </header>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[52rem] text-sm">
          <caption className="sr-only">Sensors of {c.name}</caption>
          <thead className="text-left text-muted">
            <tr className="border-b border-rule">{["Sensor", "Data", "Latest", "Advisory / alarm limit", "Status", "Trend", ""].map((h, i) => <th key={i} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {(c.sensors ?? []).map((s) => (
              <tr key={s.sensor_id} className={`border-b border-rule last:border-b-0 ${s.sensor_id === sid ? "bg-paper-3" : ""}`}>
                <td className="px-4 py-2.5"><span className="measured text-ink">{s.sensor_id}</span><span className="block text-xs text-muted">{s.name}</span></td>
                <td className="px-4 py-2.5"><OriginTag origin={s.origin} /></td>
                <td className="px-4 py-2.5 whitespace-nowrap">{reading(s)}{s.latest && <span className="block text-xs text-muted">{when(s.latest)}</span>}</td>
                <td className="px-4 py-2.5 text-xs">{limitText(s)}</td>
                <td className="px-4 py-2.5"><StatusChip level={statusLevel(s.status)}>{sensorStatusText(s)}</StatusChip></td>
                <td className="w-40 px-4 py-2.5"><MiniTrace values={s.sparkline} refs={s.limits ? [s.limits.advisory, s.limits.alarm] : []} label={`${s.sensor_id} trend`} /></td>
                <td className="px-4 py-2.5 text-right"><Link href={href(s.sensor_id)} aria-label={`Inspect ${s.sensor_id} in table`}>Inspect</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}
