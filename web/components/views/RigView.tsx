import Link from "next/link";
import { bearingsFor, requirePermission } from "@/lib/auth";
import { Callout, Section, TechnicalDetails, ViewHeader } from "@/components/app/Page";
import { ErrorTrace } from "@/components/charts/ErrorTrace";
import { ChartLegend } from "@/components/ChartLegend";
import { RigDiagram } from "@/components/machines/RigDiagram";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { TrendsView } from "@/components/views/TrendsView";
import { zoneText } from "@/components/alerts/AlertParts";
import { api, demoRequested, one, type BearingStatus, type Fleet, type Machine, type Series } from "@/lib/api";
import { dateTime, num, riskLevel, sentence, zoneLevel } from "@/lib/format";

type SP = Record<string, string | string[] | undefined>;

const RANK = { CRITICAL: 3, HIGH: 2, MEDIUM: 1, LOW: 0 } as const;

/** Plain-English health of one bearing, from the fleet assessment. Signal loss is shown separately, never as a health level. */
export function healthWords(b: BearingStatus): string {
  return `${sentence(b.risk_level)} risk`;
}

export function mostAtRisk(bearings: BearingStatus[]): BearingStatus | undefined {
  return [...bearings].sort((a, b) => RANK[b.risk_level] - RANK[a.risk_level] || b.risk_score - a.risk_score)[0];
}

/** Machines → IMS Bearing Rig: the rig as a diagram, one card per bearing, and the selected bearing's health and trend. */
export async function RigView({ sp, canImport }: { sp: SP; canImport: boolean }) {
  const me = await requirePermission("fleet:read");
  const mine = bearingsFor(me);
  const demo = await demoRequested();
  const [fleet, machine] = await Promise.all([api<Fleet>("/fleet?alerts=0", { demo }), api<Machine>("/machine", { demo })]);
  const header = (
    <ViewHeader title="IMS Bearing Rig" actions={canImport ? <a href="/app/upload" className="btn">Import data</a> : undefined}>
      Four bearings on one shaft, recorded until failure in the NASA IMS test. This is real recorded vibration, replayed one 10-minute snapshot at a time.
    </ViewHeader>
  );
  if (!fleet.ok) return <>{header}<div className="mt-8"><ErrorState error={fleet.error} what="telemetry" /></div></>;

  const bearings = fleet.data.bearings.filter((b) => mine.includes(b.bearing_id));
  const wanted = one(sp.bearing);
  const sel = bearings.find((b) => b.bearing_id === wanted) ?? mostAtRisk(bearings);
  const comps = machine.ok ? machine.data.components : [];
  const href = (b: string) => `/app/machines?tab=rig&bearing=${b}#bearing`;
  const canTrend = me.permissions.includes("telemetry:read");
  const series = sel && canTrend ? await api<Series>(`/bearings/${sel.bearing_id}/series`, { demo }) : null;
  const lost = bearings.filter((b) => b.signal_lost_tail > 0);

  return (
    <>
      {header}
      {lost.length > 0 && (
        <Callout title={`Signal lost on the last ${lost[0].signal_lost_tail} snapshots`}>
          The sensors read near zero at the end of the recording: the rig stopped or the sensors dropped out. Health below is judged on the last valid snapshot, <span className="measured">{dateTime(bearings[0].assessed_at)}</span> UTC.
        </Callout>
      )}

      <figure className="panel mt-6 px-3 pt-4 pb-3 sm:px-6">
        <RigDiagram
          rpm={machine.ok ? machine.data.machine.speed_rpm : undefined}
          load={machine.ok ? machine.data.machine.radial_load_lbs : undefined}
          bearings={bearings.map((b) => ({
            id: b.bearing_id, level: riskLevel(b.risk_level), status: healthWords(b),
            sensor: comps.find((c) => c.id === b.bearing_id)?.sensor_id, signalLost: b.signal_lost_tail > 0,
            href: href(b.bearing_id), selected: b.bearing_id === sel?.bearing_id,
          }))}
        />
        <figcaption className="mt-2 text-xs text-muted">Each housing is coloured by its bearing&apos;s risk level and carries one accelerometer. Select a bearing to see its health and trend.</figcaption>
      </figure>

      <Section title="Bearings">
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {bearings.map((b) => {
            const on = b.bearing_id === sel?.bearing_id;
            return (
              <li key={b.bearing_id}>
                <a href={href(b.bearing_id)} aria-current={on ? "true" : undefined} className={`panel block p-4 no-underline transition-colors hover:border-muted ${on ? "border-cool" : ""}`}>
                  <div className="flex items-center justify-between gap-3">
                    <h3 className="measured text-base font-normal text-ink">{b.bearing_id}</h3>
                    <StatusChip level={riskLevel(b.risk_level)}>{healthWords(b)}</StatusChip>
                  </div>
                  <p className="mt-3 text-sm text-ink-2">
                    {b.episode_start ? <>Abnormal since <span className="measured">{dateTime(b.episode_start, false)}</span></> : "No ongoing fault episode"}
                  </p>
                  <p className="mt-1 text-sm text-muted">Signal {b.signal_lost_tail > 0 ? "lost at the end of the run" : "valid"}</p>
                </a>
              </li>
            );
          })}
        </ul>
      </Section>

      {sel && (
        <Section title={`${sel.bearing_id} health`} id="bearing">
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <dl className="panel grid content-start gap-4 p-5">
              <div><dt className="text-sm text-muted">Risk</dt><dd className="mt-1 flex items-center gap-3"><span className="measured text-4xl text-ink">{num(sel.risk_score, 0)}</span><span className="text-sm text-muted">of 100</span><StatusChip level={riskLevel(sel.risk_level)}>{sentence(sel.risk_level)}</StatusChip></dd></div>
              <div><dt className="text-sm text-muted">Model check</dt><dd className="mt-1 text-ink-2">{sel.reconstruction_error > sel.threshold ? <>Readings look <strong className="font-medium text-ink">abnormal</strong>: error is {num(sel.reconstruction_error / sel.threshold, sel.reconstruction_error / sel.threshold >= 10 ? 0 : 1)}× the alarm threshold.</> : <>Readings look <strong className="font-medium text-ink">normal</strong>: error is under the alarm threshold.</>}</dd></div>
              <div><dt className="text-sm text-muted">Vibration severity (ISO 10816-3, estimated)</dt><dd className="mt-1 flex items-center gap-2"><StatusChip level={zoneLevel(sel.iso_zone)}>{zoneText(sel.iso_zone)}</StatusChip><span className="measured text-ink-2">{num(sel.velocity_mms, 1)} mm/s</span></dd></div>
              <div><dt className="text-sm text-muted">Last valid reading</dt><dd className="measured mt-1 text-ink-2">{dateTime(sel.assessed_at)} UTC</dd></div>
              <dd className="flex flex-wrap gap-x-4 gap-y-1 border-t border-rule pt-3 text-sm">
                <Link href={`/app/alerts?bearing=${sel.bearing_id}`}>Diagnose</Link>
                <Link href={`/app/maintenance?tab=reports&bearing=${sel.bearing_id}`}>Incident report</Link>
              </dd>
            </dl>
            {series?.ok ? (
              <figure className="panel px-3 pt-4 pb-3 sm:px-5">
                <ErrorTrace points={series.data.points} threshold={series.data.threshold} title={`${sel.bearing_id}: how abnormal each snapshot looks to the model`} height={300} width={900}
                  marks={sel.episode_start ? [{ at: sel.episode_start, label: "Fault episode starts" }] : []} />
                <figcaption className="px-2 pt-2">
                  <ChartLegend items={["error", "threshold", "above", "clipping", "lost"]} />
                  <p className="mt-1 text-xs text-muted">Points under the dashed threshold line are normal behaviour; points above it are anomalous. The vertical axis is the model&apos;s reconstruction error on a log scale; time runs along the bottom (UTC).</p>
                </figcaption>
              </figure>
            ) : series && !series.ok ? <ErrorState error={series.error} what="telemetry" /> : null}
          </div>
        </Section>
      )}

      {canTrend && sel && (
        <TechnicalDetails title="Detailed telemetry trends (RMS, peak-to-peak, kurtosis)" open={one(sp.view) === "trends"}>
          <TrendsView sp={{ ...sp, bearing: sel.bearing_id }} />
        </TechnicalDetails>
      )}
    </>
  );
}
