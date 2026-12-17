import Link from "next/link";
import { requirePermission } from "@/lib/auth";
import type { Metadata } from "next";
import { Sparkline } from "@/components/charts/Sparkline";
import { Callout, PageHeader, Section, Stats } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { DatasetEvaluation } from "@/components/fleet/DatasetEvaluation";
import { api, demoRequested, one, type Fleet, type Series } from "@/lib/api";
import { dateTime, int, num, riskLevel, sentence, sig, zoneLevel } from "@/lib/format";

export const metadata: Metadata = { title: "Fleet overview" };
export const dynamic = "force-dynamic";

type Mode = "industrial" | "datasets";

/** Industrial fleet (live rig telemetry, the default) and Dataset evaluation (offline benchmarks) never share figures. */
function ModeTabs({ mode }: { mode: Mode }) {
  const tabs: [Mode, string, string][] = [["industrial", "Industrial fleet", "/app/fleet"], ["datasets", "Dataset evaluation", "/app/fleet?mode=datasets"]];
  return (
    <nav aria-label="Fleet mode" className="mt-5 flex gap-1 border-b border-rule">
      {tabs.map(([id, label, to]) => (
        // a plain link (full navigation, like Segmented): the page is server-rendered per mode
        <a key={id} href={to} aria-current={id === mode ? "page" : undefined}
          className={`-mb-px border-b-2 px-3 py-2 text-sm no-underline ${id === mode ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"}`}>
          {label}
        </a>
      ))}
    </nav>
  );
}

export default async function FleetPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("fleet:read");
  const sp = await searchParams;
  const canEvaluate = me.permissions.includes("evaluation:read");
  if (one(sp.mode) === "datasets") {
    const evaluator = await requirePermission("evaluation:read");
    return (
      <>
        <PageHeader title="Fleet overview">
          Dataset evaluation: how the bearing anomaly detector performs on seven public benchmark datasets. Offline results only, kept apart from the industrial fleet.
        </PageHeader>
        <ModeTabs mode="datasets" />
        <DatasetEvaluation sp={sp} me={evaluator} />
      </>
    );
  }
  const tabs = canEvaluate ? <ModeTabs mode="industrial" /> : null;
  const demo = await demoRequested();
  const fleet = await api<Fleet>("/fleet?alerts=12", { demo });
  if (!fleet.ok) {
    return (
      <>
        <PageHeader title="Fleet overview">Every bearing on the rig, at the last snapshot with a valid signal.</PageHeader>
        {tabs}
        <div className="mt-8"><ErrorState error={fleet.error} what="telemetry" /></div>
      </>
    );
  }
  const f = fleet.data;
  const series = await Promise.all(f.bearings.map((b) => api<Series>(`/bearings/${b.bearing_id}/series?step=4`, { demo })));
  const lost = f.bearings.filter((b) => b.signal_lost_tail > 0);
  const at = f.bearings[0]?.assessed_at;

  return (
    <>
      <PageHeader title="Fleet overview">
        Every bearing on the rig, assessed at <span className="measured text-ink-2">{at ? dateTime(at) : "n/a"}</span>, the last snapshot with a valid signal.
      </PageHeader>
      {tabs}

      <Stats
        items={[
          { label: "Bearings at high or critical risk", value: <>{f.kpis.high_or_critical} <span className="text-base text-muted">of {f.kpis.bearings}</span></> },
          { label: "Snapshots above threshold", value: int(f.kpis.above_threshold), note: `of ${int(f.kpis.snapshots)} recorded` },
          { label: "Sensor clipping events", value: int(f.kpis.clipping_events), note: "signal hit the ±5 V limit" },
          { label: "Fault episodes", value: int(f.kpis.fault_episodes), note: "runs of consecutive alarms" },
        ]}
      />

      {lost.length > 0 && (
        <Callout title={`Signal lost on the last ${lost[0].signal_lost_tail} snapshots`}>
          Every channel reads near zero from <span className="measured">{dateTime(f.bearings[0].last_timestamp)}</span> back to the last valid snapshot: the rig stopped or the sensors dropped out. Status is assessed on the last valid snapshot instead.
        </Callout>
      )}

      <Section title="Bearings" note="Risk is a fixed-rule score from 0 to 100.">
        <ul className="panels md:grid-cols-2 2xl:grid-cols-4">
          {f.bearings.map((b, i) => {
            const s = series[i];
            return (
              <li key={b.bearing_id} className="flex flex-col p-5">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="measured text-base font-normal">{b.bearing_id}</h3>
                  <StatusChip level={riskLevel(b.risk_level)}>{sentence(b.risk_level)} risk</StatusChip>
                </div>
                <p className="measured mt-4 text-5xl leading-none tracking-[-0.04em] text-ink">{num(b.risk_score, 1)}</p>
                <dl className="mt-5 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                  <dt className="text-muted">ISO zone, est.</dt>
                  <dd className="flex items-center gap-2"><StatusChip level={zoneLevel(b.iso_zone)}>{b.iso_zone}</StatusChip><span className="measured text-ink-2">{num(b.velocity_mms, 2)} mm/s</span></dd>
                  <dt className="text-muted">Above threshold</dt>
                  <dd className="measured text-ink-2">{int(b.above_threshold)} <span className="text-muted">of {int(b.windows)}</span></dd>
                  <dt className="text-muted">Episode</dt>
                  <dd className="text-ink-2">{b.episode_start ? <>since <span className="measured">{dateTime(b.episode_start, false)}</span></> : "none"}</dd>
                  <dt className="text-muted">Signal</dt>
                  <dd>{b.signal_lost_tail > 0 ? <StatusChip level="unknown">Lost, last {b.signal_lost_tail}</StatusChip> : <span className="text-ink-2">Valid</span>}</dd>
                </dl>
                <div className="mt-5">
                  {s.ok && <Sparkline points={s.data.points} threshold={s.data.threshold} label={`${b.bearing_id} reconstruction error over the run, log scale, with the threshold`} />}
                </div>
                <p className="mt-1 text-xs text-muted">Error over the run, log scale</p>
                <div className="mt-auto flex flex-wrap gap-x-4 gap-y-1 pt-4 text-sm">
                  <Link href={`/app/trends?bearing=${b.bearing_id}`}>Trends</Link>
                  <Link href={`/app/risk?bearing=${b.bearing_id}`}>Risk</Link>
                  <Link href={`/app/report?bearing=${b.bearing_id}`}>Report</Link>
                </div>
              </li>
            );
          })}
        </ul>
      </Section>

      <Section title="Latest alarms" note={`Newest ${f.latest_alarms.length} snapshots above threshold, all bearings`}>
        {f.latest_alarms.length === 0 ? (
          <div className="panel p-6 text-sm text-muted">No snapshot has crossed the threshold.</div>
        ) : (
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <caption className="sr-only">Latest snapshots above threshold</caption>
              <thead className="text-left text-muted">
                <tr className="border-b border-rule">
                  <th scope="col" className="px-5 py-2.5 font-medium">Time, UTC</th>
                  <th scope="col" className="px-5 py-2.5 font-medium">Bearing</th>
                  <th scope="col" className="px-5 py-2.5 text-right font-medium">Error</th>
                  <th scope="col" className="px-5 py-2.5 text-right font-medium">× threshold</th>
                  <th scope="col" className="px-5 py-2.5 font-medium">Notes</th>
                  <th scope="col" className="px-5 py-2.5"><span className="sr-only">Open</span></th>
                </tr>
              </thead>
              <tbody>
                {f.latest_alarms.map((a) => (
                  <tr key={a.bearing_id + a.timestamp} className={`border-b border-rule last:border-b-0 ${a.signal_lost ? "text-muted [&_.text-ink]:text-muted" : ""}`}>
                    <td className="measured px-5 py-2.5 text-ink">{dateTime(a.timestamp)}</td>
                    <td className="measured px-5 py-2.5">{a.bearing_id}</td>
                    <td className="measured px-5 py-2.5 text-right text-ink">{sig(a.reconstruction_error)}</td>
                    <td className="measured px-5 py-2.5 text-right">{a.ratio !== null ? int(Math.round(a.ratio)) : "n/a"}</td>
                    <td className="px-5 py-2.5">
                      <span className="flex flex-wrap gap-1.5">
                        {a.signal_lost && <StatusChip level="unknown">Signal lost</StatusChip>}
                        {a.clipping && <StatusChip level="critical">Clipped</StatusChip>}
                      </span>
                    </td>
                    <td className="px-5 py-2.5 text-right"><Link href={`/app/inspector?bearing=${a.bearing_id}&ts=${encodeURIComponent(a.timestamp)}`}>Inspect</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </>
  );
}
