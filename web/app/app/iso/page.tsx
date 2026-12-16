import type { Metadata } from "next";
import { bearingsFor, requirePermission } from "@/lib/auth";
import { Callout, Facts, PageHeader, Section, Segmented } from "@/components/app/Page";
import { SnapshotSlider } from "@/components/app/SnapshotSlider";
import { TimeChart } from "@/components/charts/TimeChart";
import { ZoneBand } from "@/components/charts/ZoneBand";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, demoRequested, one, pickBearing, type IsoCheck, type IsoCitation, type IsoEstimate, type IsoTimeline, type Series } from "@/lib/api";
import { dateTime, num, sig, titleCase, zoneLevel } from "@/lib/format";

export const metadata: Metadata = { title: "ISO 10816-3 check" };
export const dynamic = "force-dynamic";

const DEFECT: Record<string, string> = { shaft_1x: "Shaft", bpfo: "BPFO", bpfi: "BPFI", bsf: "BSF", ftf: "FTF" };
const LABEL = "Indicative ISO zone, estimated from acceleration, not measured velocity";

type Params = { bearing: string; group: string; basis: string; mode: string; v?: string; ts?: string };
function href(p: Params, change: Partial<Params>) {
  const q = new URLSearchParams(Object.entries({ ...p, ...change }).filter(([, v]) => v !== undefined && v !== "") as [string, string][]);
  return `/app/iso?${q.toString()}`;
}

function Citations({ items }: { items: IsoCitation[] }) {
  if (!items.length) return null;
  return (
    <details className="panel mt-6 p-5">
      <summary className="cursor-pointer text-sm text-ink">Where these limits come from ({items.length} passages)</summary>
      <ul className="mt-4 space-y-4">
        {items.map((c, i) => (
          <li key={i} className="text-sm">
            <p className="text-ink-2">{titleCase(c.title)}, page <span className="measured">{c.page}</span>, {titleCase(c.section).replace(/^Section \d+:\s*/, "")}</p>
            <p className="mt-1 max-w-prose whitespace-pre-line text-muted">{c.text}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Verdict({ zone, rating, running, remedy }: { zone: string; rating: string; running: string; remedy: number | null }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p className="measured text-4xl leading-none text-ink">{zone}</p>
      <StatusChip level={zoneLevel(zone)}>{rating}</StatusChip>
      <p className="text-sm text-ink-2">{running}{remedy ? `, fix within ${remedy} days` : ""}</p>
    </div>
  );
}

export default async function IsoPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("iso:use");
  const sp = await searchParams;
  const demo = await demoRequested();
  const p: Params = {
    bearing: pickBearing(sp.bearing, bearingsFor(me)),
    group: one(sp.group) === "1" ? "1" : "2",
    basis: one(sp.basis) === "shaft" ? "shaft" : "bpfo",
    mode: one(sp.mode) === "measured" ? "measured" : "estimate",
    v: one(sp.v),
    ts: one(sp.ts),
  };

  const header = (
    <PageHeader title="ISO 10816-3 check" actions={<Segmented label="Bearing" options={bearingsFor(me)} value={p.bearing} href={(b) => href(p, { bearing: b, ts: undefined })} />}>
      Rates vibration against the ISO 10816-3 zones A to D. The rig had no velocity sensor, so the zone here is estimated from acceleration.
    </PageHeader>
  );

  const controls = (
    <div className="mt-6 flex flex-wrap items-end gap-x-8 gap-y-4">
      <div>
        <p className="mb-1.5 text-sm text-ink-2">Source</p>
        <Segmented label="Source" options={["Estimate from data", "Enter a velocity"]} value={p.mode === "measured" ? "Enter a velocity" : "Estimate from data"} href={(o) => href(p, { mode: o === "Enter a velocity" ? "measured" : "estimate" })} />
      </div>
      <div>
        <p className="mb-1.5 text-sm text-ink-2">Machine group</p>
        <Segmented label="Machine group" options={["Group 2", "Group 1"]} value={`Group ${p.group}`} href={(o) => href(p, { group: o.slice(-1) })} />
      </div>
      {p.mode === "estimate" && (
        <div>
          <p className="mb-1.5 text-sm text-ink-2">Reference frequency</p>
          <Segmented label="Reference frequency" options={["Outer race (BPFO)", "Shaft speed"]} value={p.basis === "shaft" ? "Shaft speed" : "Outer race (BPFO)"} href={(o) => href(p, { basis: o === "Shaft speed" ? "shaft" : "bpfo" })} />
        </div>
      )}
    </div>
  );

  if (p.mode === "measured") {
    const v = Number(p.v);
    const valid = p.v !== undefined && Number.isFinite(v) && v > 0 && v <= 100;
    const res = valid ? await api<IsoCheck>("/iso/check", { method: "POST", body: { bearing_id: p.bearing, velocity_mms: v, machine_group: Number(p.group) } }) : null;
    return (
      <>
        {header}
        {controls}
        <form method="get" action="/app/iso" className="mt-6 flex flex-wrap items-end gap-3">
          {(["bearing", "group", "basis", "mode"] as const).map((k) => <input key={k} type="hidden" name={k} value={p[k]} />)}
          <label className="block">
            <span className="mb-1.5 block text-sm text-ink-2">Velocity RMS, mm/s</span>
            <input name="v" type="number" step="0.01" min="0.01" max="100" required defaultValue={p.v} aria-describedby="v-hint" className="input w-48" />
          </label>
          <button type="submit" className="btn btn-primary">Check zone</button>
          <p id="v-hint" className="basis-full text-xs text-muted">Broadband 10 to 1000 Hz, measured on the bearing housing.</p>
        </form>
        {p.v !== undefined && !valid && <Callout level="advisory" title="Enter a velocity between 0.01 and 100 mm/s">Use the RMS reading from a velocity meter on the bearing housing.</Callout>}
        {res && !res.ok && <div className="mt-8"><ErrorState error={res.error} what="zone check" /></div>}
        {res?.ok && (
          <>
            <div className="panel mt-8 p-6">
              <p className="mb-4 text-sm text-muted">Measured velocity <span className="measured text-ink">{num(v, 2)} mm/s</span>, Group {p.group}</p>
              <Verdict zone={res.data.zone} rating={res.data.rating} running={res.data.running} remedy={res.data.remedy_window_days} />
              <div className="mt-6"><ZoneBand velocity={v} bounds={res.data.boundaries_mms} /></div>
            </div>
            {res.data.zone === "Zone D" && <Callout level="critical" title="Stop the machine">Zone D requires shutdown. Lock out and tag out before anyone touches the bearing.</Callout>}
            <Citations items={res.data.citations} />
          </>
        )}
      </>
    );
  }

  const s = await api<Series>(`/bearings/${p.bearing}/series`, { demo });
  if (!s.ok) return <>{header}{controls}<div className="mt-8"><ErrorState error={s.error} what="telemetry" /></div></>;
  const stamps = s.data.points.map((x) => x.timestamp);
  const lastValid = [...s.data.points].reverse().find((x) => !x.signal_lost)?.timestamp ?? stamps[stamps.length - 1];
  const ts = p.ts && stamps.includes(p.ts) ? p.ts : lastValid;
  const q = `machine_group=${p.group}&basis=${p.basis}`;
  const [e, tl] = await Promise.all([
    api<IsoEstimate>(`/iso/estimate?bearing_id=${p.bearing}&timestamp=${encodeURIComponent(ts)}&${q}`, { demo }),
    api<IsoTimeline>(`/iso/${p.bearing}/timeline?${q}`, { demo }),
  ]);

  return (
    <>
      {header}
      {controls}
      <div className="mt-6"><SnapshotSlider timestamps={stamps} value={ts} label="Snapshot" /></div>
      {!e.ok ? <div className="mt-8"><ErrorState error={e.error} what="ISO estimate" /></div> : (() => {
        const est = e.data.estimate;
        const lost = est.velocity_rms_mms === null;
        return (
          <>
            <div className="panel mt-8 p-6">
              <p className="mb-4 text-sm text-muted">{LABEL}. <span className="measured">{p.bearing}</span> at <span className="measured">{dateTime(e.data.timestamp)}</span> UTC, Group {p.group}.</p>
              {lost ? (
                <p className="text-ink-2">No zone: the signal was lost on this snapshot, so there is no acceleration to convert.</p>
              ) : (
                <>
                  <Verdict zone={e.data.zone} rating={e.data.rating} running={e.data.running} remedy={e.data.remedy_window_days} />
                  <div className="mt-6"><ZoneBand velocity={est.velocity_rms_mms} bounds={e.data.boundaries_mms} /></div>
                </>
              )}
            </div>
            {e.data.zone === "Zone D" && <Callout level="critical" title="Stop the machine">The estimate falls in Zone D. Confirm with a velocity meter, then lock out and tag out.</Callout>}
            <div className="grid gap-x-8 xl:grid-cols-2">
              <Section title="How the estimate was made">
                <Facts rows={[
                  ["Acceleration RMS", est.accel_rms_g === null ? "None" : <span className="measured">{sig(est.accel_rms_g, 4)} g ({num(est.accel_rms_ms2 ?? 0, 2)} m/s²)</span>],
                  ["Reference frequency", <span key="f"><span className="measured">{num(est.reference_frequency_hz, 1)} Hz</span>, {est.reference_basis}</span>],
                  ["Estimated velocity", est.velocity_rms_mms === null ? "None" : <span className="measured">{num(est.velocity_rms_mms, 2)} mm/s</span>],
                  ["Worst case", est.velocity_upper_bound_mms === null ? "None" : <span key="u"><span className="measured">{num(est.velocity_upper_bound_mms, 2)} mm/s</span> if all energy sat at shaft speed</span>],
                  ["Data quality", est.data_quality === "OK" ? "Usable" : sentenceCase(est.data_quality)],
                ]} />
              </Section>
              <Section title={`Zone limits, Group ${p.group}`}>
                <Facts rows={[
                  ["A to B", <span key="a" className="measured">{num(e.data.boundaries_mms[0], 1)} mm/s</span>],
                  ["B to C", <span key="b" className="measured">{num(e.data.boundaries_mms[1], 1)} mm/s</span>],
                  ["C to D", <span key="c" className="measured">{num(e.data.boundaries_mms[2], 1)} mm/s</span>],
                  ["Bearing defect frequencies", <span key="d" className="measured">{Object.entries(e.data.defect_frequencies_hz).map(([k, v]) => `${DEFECT[k] ?? k} ${num(v, 1)} Hz`).join(", ")}</span>],
                ]} />
              </Section>
            </div>
            <details className="mt-6 text-sm text-muted">
              <summary className="cursor-pointer text-ink-2">Why this is only an estimate</summary>
              <ul className="mt-2 max-w-prose list-disc space-y-1 pl-5">{est.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            </details>
            <Citations items={e.data.citations} />
          </>
        );
      })()}

      <Section title="Estimated velocity over the run" note="Zone bands from the limits above">
        {!tl.ok ? <ErrorState error={tl.error} what="velocity timeline" nested /> : (
          <div className="panel p-5">
            <TimeChart
              title={`Estimated velocity, ${p.bearing}`}
              yLabel="Estimated velocity RMS, mm/s"
              points={tl.data.points.map((x) => ({ t: x.timestamp, v: x.velocity_mms, lost: x.signal_lost }))}
              bands={[
                { from: 0, to: tl.data.boundaries_mms[0], label: "A", className: "fill-ok-soft" },
                { from: tl.data.boundaries_mms[0], to: tl.data.boundaries_mms[1], label: "B", className: "fill-ok-soft/50" },
                { from: tl.data.boundaries_mms[1], to: tl.data.boundaries_mms[2], label: "C", className: "fill-advisory-soft" },
                { from: tl.data.boundaries_mms[2], to: 1e9, label: "D", className: "fill-critical-soft" },
              ]}
              yDomain={[0, Math.max(tl.data.boundaries_mms[2] * 1.25, ...tl.data.points.map((x) => x.velocity_mms ?? 0))]}
              focus={ts}
              digits={2}
            />
          </div>
        )}
      </Section>
    </>
  );
}

function sentenceCase(s: string) {
  const t = s.replace(/_/g, " ").toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}
