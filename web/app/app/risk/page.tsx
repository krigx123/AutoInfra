import type { Metadata } from "next";
import { bearingsFor, requirePermission } from "@/lib/auth";
import { FACTOR_NAMES } from "@/lib/factors";
import { HBars } from "@/components/charts/HBars";
import { TimeChart } from "@/components/charts/TimeChart";
import { Callout, PageHeader, Section, Segmented } from "@/components/app/Page";
import { SnapshotSlider } from "@/components/app/SnapshotSlider";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, demoRequested, one, pickBearing, type Forecast, type Risk, type RiskTrend, type Series } from "@/lib/api";
import { dateTime, num, riskLevel, sentence } from "@/lib/format";

export const metadata: Metadata = { title: "Risk assessment" };
export const dynamic = "force-dynamic";

const LEVELS: [string, number, number, string][] = [["Low", 0, 25, "fill-ok-soft"], ["Medium", 25, 50, "fill-advisory-soft"], ["High", 50, 75, "fill-high-soft"], ["Critical", 75, 100, "fill-critical-soft"]];

function observed(v: unknown): string {
  if (typeof v === "number") return num(v, Math.abs(v) >= 100 ? 0 : 3);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

export default async function RiskPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("risk:read");
  const sp = await searchParams;
  const bearing = pickBearing(sp.bearing, bearingsFor(me));
  const demo = await demoRequested();
  const picker = <Segmented label="Bearing" options={bearingsFor(me)} value={bearing} href={(b) => `/app/risk?bearing=${b}`} />;
  const header = (
    <PageHeader title="Risk assessment" actions={picker}>
      A score from 0 to 100 built from six fixed rules. Each factor shows what it saw and how many points it added.
    </PageHeader>
  );
  const s = await api<Series>(`/bearings/${bearing}/series`, { demo });
  if (!s.ok) return <>{header}<div className="mt-8"><ErrorState error={s.error} what="telemetry" /></div></>;
  const stamps = s.data.points.map((p) => p.timestamp);
  const lastValid = [...s.data.points].reverse().find((p) => !p.signal_lost)?.timestamp ?? stamps[stamps.length - 1];
  const ts = stamps.includes(one(sp.ts) ?? "") ? (one(sp.ts) as string) : lastValid;
  const [r, tr, fc] = await Promise.all([
    api<Risk & { summary?: string; data_quality?: string }>(`/risk/${bearing}?timestamp=${encodeURIComponent(ts)}`, { demo }),
    api<RiskTrend>(`/risk/${bearing}/trend?step=6`, { demo }),
    api<Forecast>(`/forecast/${bearing}?timestamp=${encodeURIComponent(ts)}`, { demo }),
  ]);
  const isLost = s.data.points.find((p) => p.timestamp === ts)?.signal_lost;

  return (
    <>
      {header}
      <div className="mt-6 flex flex-wrap items-end gap-6">
        <SnapshotSlider timestamps={stamps} value={ts} label="Snapshot" />
      </div>
      {isLost && <Callout title="Signal lost on this snapshot">The score below is computed on a dead signal. Move to an earlier snapshot for a meaningful reading.</Callout>}
      {!r.ok ? <div className="mt-8"><ErrorState error={r.error} what="risk score" /></div> : (
        <>
          <div className="panels mt-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <div className="p-6">
              <p className="text-sm text-muted"><span className="measured">{bearing}</span> at <span className="measured">{dateTime(r.data.timestamp)}</span> UTC</p>
              <p className="measured mt-3 text-5xl leading-none tracking-[-0.04em] text-ink">{num(r.data.score, 1)} <span className="text-xl text-muted">/ 100</span></p>
              <div className="mt-4"><StatusChip level={riskLevel(r.data.level)}>{sentence(r.data.level)} risk</StatusChip></div>
              <p className="mt-4 text-sm text-ink-2">
                Most of the score comes from{" "}
                {[...r.data.factors].sort((a, b) => b.contribution - a.contribution).slice(0, 2).map((f) => `${FACTOR_NAMES[f.name] ?? f.name} (${num(f.contribution, 1)} points)`).join(" and ")}.
              </p>
            </div>
            <div className="p-6">
              <h2 className="mb-3 text-base">Points by factor</h2>
              <HBars
                caption="Filled bar: points this factor added. Outline: the most it can add (its weight)."
                rows={r.data.factors.map((f) => ({ label: FACTOR_NAMES[f.name] ?? f.name, value: f.contribution, max: f.weight * 100, lead: f.contribution === Math.max(...r.data.factors.map((x) => x.contribution)) }))}
                digits={1}
                scaleMax={Math.max(...r.data.factors.map((f) => f.weight * 100))}
              />
            </div>
          </div>
          {fc.ok && fc.data.follows && (
            <Callout level="advisory" title={`Likely following ${fc.data.follows.leader}`}>
              {fc.data.follows.reason} Alerts on this bearing are capped at P2 and its diagnosis confidence is lowered. The score above still describes this sensor&apos;s own signal.
            </Callout>
          )}
          {fc.ok && <ForecastPanel f={fc.data} />}
          <Section title="How each factor scored">
            <div className="panels overflow-x-auto">
              <table className="w-full min-w-[48rem] text-sm">
                <caption className="sr-only">Risk factors</caption>
                <thead className="text-left text-muted">
                  <tr className="border-b border-rule">
                    <th scope="col" className="px-5 py-2.5 font-medium">Factor</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Observed</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Sub-score</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Weight</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Points</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {r.data.factors.map((f) => (
                    <tr key={f.name} className="border-b border-rule align-top last:border-b-0">
                      <th scope="row" className="px-5 py-3 text-left font-normal text-ink">{FACTOR_NAMES[f.name] ?? f.name}</th>
                      <td className="measured px-5 py-3 text-right">{observed(f.raw_value)}</td>
                      <td className="measured px-5 py-3 text-right">{num(f.normalized, 2)}</td>
                      <td className="measured px-5 py-3 text-right">{num(f.weight, 2)}</td>
                      <td className="measured px-5 py-3 text-right text-ink">{num(f.contribution, 1)}</td>
                      <td className="max-w-[28rem] px-5 py-3 text-muted">{f.explanation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-muted">Sensor clipping and an estimated ISO zone D each lift the level to at least High. A language model may explain the score; it never sets it.</p>
          </Section>
        </>
      )}
      <Section title="Risk over the run" note="Every sixth snapshot">
        {!tr.ok ? <ErrorState error={tr.error} what="risk trend" /> : (
          <>
            <figure className="panel px-3 pt-4 pb-2 sm:px-5">
              <TimeChart
                points={tr.data.points.map((p) => ({ t: p.timestamp, v: p.score }))}
                yLabel="Risk score"
                title={`${bearing} risk score over the run`}
                yDomain={[0, 100]}
                bands={LEVELS.map(([label, from, to, cls]) => ({ label, from, to, className: cls }))}
                focus={tr.data.points.reduce((a, p) => (Math.abs(+new Date(p.timestamp) - +new Date(ts)) < Math.abs(+new Date(a) - +new Date(ts)) ? p.timestamp : a), tr.data.points[0].timestamp)}
                height={260}
                digits={2}
              />
            </figure>
            <div className="mt-6">
              <h3 className="mb-2 text-sm text-muted">Snapshots at each level</h3>
              {(() => {
                const total = Object.values(tr.data.level_counts).reduce((a, b) => a + b, 0);
                const order: [string, string, "ok" | "advisory" | "high" | "critical"][] = [["LOW", "bg-ok-soft", "ok"], ["MEDIUM", "bg-advisory-soft", "advisory"], ["HIGH", "bg-high-soft", "high"], ["CRITICAL", "bg-critical-soft", "critical"]];
                return (
                  <>
                    <div className="flex h-8 overflow-hidden rounded-control border border-rule" role="img" aria-label={order.map(([k]) => `${sentence(k)} ${tr.data.level_counts[k] ?? 0}`).join(", ")}>
                      {order.map(([k, cls]) => (tr.data.level_counts[k] ? <div key={k} className={`${cls} border-r border-rule last:border-r-0`} style={{ width: `${(tr.data.level_counts[k] / total) * 100}%` }} /> : null))}
                    </div>
                    <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
                      {order.map(([k, , lvl]) => <li key={k} className="flex items-center gap-2"><StatusChip level={lvl}>{sentence(k)}</StatusChip><span className="measured text-ink">{tr.data.level_counts[k] ?? 0}</span></li>)}
                    </ul>
                  </>
                );
              })()}
            </div>
          </>
        )}
      </Section>
    </>
  );
}

function hours(h: number | null | undefined): string {
  if (h == null) return "more than 14 days";
  return h >= 48 ? `${num(h / 24, 1)} days` : `${num(h, 0)} h`;
}

/** Time to the estimated Zone C level, with its range and the backtest result next to it, so nobody reads it as a promise. */
function ForecastPanel({ f }: { f: Forecast }) {
  const b = f.backtest;
  return (
    <Section title="Time to estimated Zone C" note={`Trend of RMS acceleration over the last ${f.window_hours} h, to ${num(f.target_rms_g, 3)} g`}>
      <div className="panels lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="p-6">
          {f.status === "forecast" ? (
            <>
              <p className="text-sm text-muted">Could be as soon as</p>
              <p className="measured mt-1 text-4xl leading-none tracking-[-0.03em] text-ink">{hours(f.range_hours?.[0])}</p>
              <p className="mt-3 text-sm text-ink-2">Central estimate {hours(f.hours_to_zone_c)}, slowest {hours(f.range_hours?.[1])}. {f.reason}</p>
            </>
          ) : f.status === "reached" ? (
            <p className="text-lg text-ink">At or above the Zone C level now.</p>
          ) : (
            <>
              <p className="text-lg text-ink">No forecast</p>
              <p className="mt-2 text-sm text-ink-2">{f.reason}</p>
            </>
          )}
        </div>
        <div className="p-6 text-sm text-ink-2">
          <p>Zone C here is the indicative zone estimated from acceleration, not a measured velocity. It is the point where ISO 10816-3 says to plan a repair.</p>
          {b && (
            <p className="mt-3">
              Backtest on BRG-01, the one bearing that failed: the central estimate said more time was left than there was in {num(b.optimistic_share * 100, 0)}% of {b.forecasts_made} forecasts, by a median {num(b.median_abs_error_h, 0)} h. The &ldquo;as soon as&rdquo; figure was off by a median {num(b.fast_bound_median_abs_error_h, 0)} h and still too late {num(b.fast_bound_optimistic_share * 100, 0)}% of the time. Treat it as a lower bound on urgency, not a date. Source: <code>docs/EVALUATION.md</code>, section 6. <a href={`/api/forecast/${f.bearing_id}`}>Raw result</a>
            </p>
          )}
        </div>
      </div>
    </Section>
  );
}
