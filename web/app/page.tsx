import Link from "next/link";
import { ErrorTrace } from "@/components/charts/ErrorTrace";
import { Sparkline } from "@/components/charts/Sparkline";
import { ChartLegend } from "@/components/ChartLegend";
import { HowItWorks, type Stage } from "@/components/HowItWorks";
import { DemoBanner, ErrorState } from "@/components/Notice";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteNav } from "@/components/SiteNav";
import { StatusChip } from "@/components/StatusChip";
import {
  api, demoRequested,
  type Evidence, type Fleet, type LeadTime, type Machine, type Report, type Risk, type Series, type Snapshot,
} from "@/lib/api";
import { dateTime, int, num, riskLevel, sentence, sig, zoneLevel } from "@/lib/format";

export const dynamic = "force-dynamic";

const FACTOR_NAMES: Record<string, string> = {
  error_ratio: "Error against threshold",
  persistence: "Alarms in the last 12 snapshots",
  trend: "Error trend",
  iso_zone: "ISO zone (estimated)",
  clipping: "Sensor clipping",
  history: "Earlier fault episodes",
};

// ISO 10816-3 running guidance by zone (services/iso_estimator.classify_velocity)
const NEXT_STEP: Record<string, string> = {
  "Zone A": "Keep monitoring",
  "Zone B": "Keep monitoring",
  "Zone C": "Plan corrective action within 14 days",
  "Zone D": "Stop and inspect",
};

export default async function Landing() {
  const demo = await demoRequested();
  const [fleet, series, lead, machine] = await Promise.all([
    api<Fleet>("/fleet", { demo }),
    api<Series>("/bearings/BRG-01/series", { demo }),
    api<LeadTime>("/evaluation/lead-time", { revalidate: 3600 }),
    api<Machine>("/machine", { demo }),
  ]);
  const brg1 = fleet.ok ? fleet.data.bearings.find((b) => b.bearing_id === "BRG-01") : undefined;
  const at = brg1?.assessed_at;
  const [snap, risk, evidence, report] = at
    ? await Promise.all([
        api<Snapshot>(`/bearings/BRG-01/snapshots/${encodeURIComponent(at)}`, { demo }),
        api<Risk>(`/risk/BRG-01?timestamp=${encodeURIComponent(at)}`, { demo }),
        api<Evidence>(`/evidence?q=${encodeURIComponent("outer race spalling inspection")}&top_k=2`, { revalidate: 3600 }),
        api<Report>("/diagnose", { method: "POST", body: { component_id: "BRG-01", timestamp: at }, revalidate: 3600 }),
      ])
    : [null, null, null, null];
  const all = fleet.ok
    ? await Promise.all(fleet.data.bearings.map((b) => api<Series>(`/bearings/${b.bearing_id}/series?step=4`, { demo })))
    : [];
  const isDemo = (fleet.ok && fleet.data.source === "demo_csv") || (series.ok && series.data.source === "demo_csv");

  const stages: Stage[] = [
    {
      id: "sensors", name: "Sensors",
      body: "One accelerometer per bearing. Every 10 minutes the rig records one second of vibration.",
      panel: machine.ok ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Accelerometer channels</caption>
          <thead className="text-left text-muted">
            <tr className="border-b border-rule"><th className="py-2 font-medium">Bearing</th><th className="py-2 font-medium">Sensor</th><th className="py-2 font-medium">Channel</th></tr>
          </thead>
          <tbody>
            {machine.data.components.map((c) => (
              <tr key={c.id} className="border-b border-rule">
                <td className="measured py-2 text-ink">{c.id}</td><td className="measured py-2">{c.sensor_id}</td><td className="measured py-2">{c.channel}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td colSpan={3} className="pt-3 text-muted"><span className="measured text-ink-2">{int(machine.data.sensor_spec.samples_per_snapshot)}</span> samples at <span className="measured text-ink-2">{int(machine.data.sensor_spec.sampling_rate_hz)} Hz</span> per snapshot</td></tr>
          </tfoot>
        </table>
      ) : <ErrorState error={machine.error} what="sensor list" />,
    },
    {
      id: "model", name: "Anomaly model",
      body: "An autoencoder learned what healthy vibration looks like. When it can no longer rebuild a snapshot, its error climbs past the threshold.",
      panel: snap?.ok ? (
        <dl className="panels grid-cols-3">
          {[
            ["Error", sig(snap.data.reconstruction_error)],
            ["Threshold", sig(snap.data.threshold, 4)],
            ["Error ÷ threshold", `${int(Math.round(snap.data.ratio))}×`],
          ].map(([k, v]) => (
            <div key={k} className="p-4"><dt className="text-sm text-muted">{k}</dt><dd className="measured mt-1 text-2xl text-ink">{v}</dd></div>
          ))}
          <div className="col-span-3 p-4 text-sm text-muted">BRG-01 at <span className="measured text-ink-2">{dateTime(snap.data.timestamp)}</span>, the last snapshot before the signal was lost.</div>
        </dl>
      ) : snap ? <ErrorState error={snap.error} what="snapshot" /> : null,
    },
    {
      id: "risk", name: "Risk",
      body: "Six fixed rules turn the evidence into a score from 0 to 100. A language model may explain the score; it never sets it.",
      panel: risk?.ok ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Risk points by factor for BRG-01</caption>
          <thead className="text-left text-muted">
            <tr className="border-b border-rule"><th className="py-2 font-medium">Factor</th><th className="py-2 text-right font-medium">Points</th><th className="py-2 text-right font-medium">Of</th></tr>
          </thead>
          <tbody>
            {risk.data.factors.map((f) => (
              <tr key={f.name} className="border-b border-rule">
                <td className="py-2">{FACTOR_NAMES[f.name] ?? f.name}</td>
                <td className="measured py-2 text-right text-ink">{num(f.contribution, 1)}</td>
                <td className="measured py-2 text-right text-muted">{num(f.weight * 100, 0)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td className="pt-3 font-medium text-ink">Score</td><td className="measured pt-3 text-right text-ink">{num(risk.data.score, 1)}</td><td className="pt-3 text-right"><StatusChip level={riskLevel(risk.data.level)}>{sentence(risk.data.level)}</StatusChip></td></tr>
          </tfoot>
        </table>
      ) : risk ? <ErrorState error={risk.error} what="risk score" /> : null,
    },
    {
      id: "manuals", name: "Manual search",
      body: "It looks up the maintenance manuals for passages that match the fault, and keeps the document and page for every one.",
      panel: evidence?.ok ? (
        <ol className="space-y-3">
          {evidence.data.results.map((r) => (
            <li key={`${r.document_code}-${r.page_number}`} className="panel p-4">
              <p className="text-sm text-ink">{r.document_title.toLowerCase().replace(/(^|\s)\S/g, (s) => s.toUpperCase())}</p>
              <p className="measured mt-0.5 text-xs text-muted">{r.document_code}, page {r.page_number}, similarity {num(r.similarity_score, 2)}</p>
              <p className="mt-2 line-clamp-3 text-sm text-muted">{r.content.replace(/\s+/g, " ").trim()}</p>
            </li>
          ))}
        </ol>
      ) : evidence ? <ErrorState error={evidence.error} what="manual passages" /> : null,
    },
    {
      id: "report", name: "Report",
      body: "Everything ends in an incident report with a root-cause timeline. Each line points to the data or page it came from, and a technician signs it off.",
      panel: report?.ok ? (
        <ol className="border-l border-rule-2 pl-5">
          {report.data.root_cause_analysis.timeline.map((t) => (
            <li key={t.timestamp + t.event} className="relative pb-4 last:pb-0">
              <span aria-hidden className="absolute top-2 -left-[23px] size-[7px] rounded-full bg-rule-2" />
              <p className="measured text-xs text-muted">{dateTime(t.timestamp)}</p>
              <p className="text-sm text-ink">{t.event}</p>
            </li>
          ))}
        </ol>
      ) : report ? <ErrorState error={report.error} what="report" /> : null,
    },
  ];

  return (
    <>
      {isDemo && <DemoBanner />}
      <SiteNav />
      <main id="main">
        {/* hero: the claim, the sentence, the action */}
        <section className="mx-auto max-w-[80rem] px-6 pt-20 pb-24 lg:pt-24">
          <h1 className="max-w-[19ch] text-[length:var(--text-display)]">
            {lead.ok ? `Flagged ${num(lead.data.lead_time_to_end_h, 1)} hours before the run ended.` : "Bearing condition monitoring, from vibration to repair."}
          </h1>
          <p className="mt-6 max-w-[46ch] text-lg text-ink-2">Condition monitoring for maintenance teams, from raw vibration to signed-off repair.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {/* A full page load, not a client-side transition: the browser shows its own progress and always gets an HTML document. */}
            <a href="/app/overview" className="btn btn-primary btn-lg">Open dashboard</a>
            <a href="#how" className="btn btn-lg">See how it works</a>
          </div>
        </section>

        {/* the signature: BRG-01 over the whole run, with the evidence for the headline */}
        <section aria-labelledby="live" className="mx-auto max-w-[80rem] px-6 pb-32">
          <div className="panels">
            <div className="flex flex-wrap items-baseline justify-between gap-3 px-5 py-4">
              <h2 id="live" className="text-lg">BRG-01, the whole run</h2>
              <p className="text-sm text-muted">
                Recorded run, replayed{series.ok && <>: <span className="measured text-ink-2">{dateTime(series.data.points[0].timestamp)}</span> to <span className="measured text-ink-2">{dateTime(series.data.points[series.data.points.length - 1].timestamp)}</span> UTC</>}
              </p>
            </div>
            <div className="px-3 pt-4 pb-2 sm:px-5">
              {series.ok ? (
                <figure>
                  <ErrorTrace
                    points={series.data.points}
                    threshold={series.data.threshold}
                    title="BRG-01 reconstruction error, 12 to 19 February 2004"
                    marks={lead.ok ? [{ at: lead.data.first_persistent_alarm, label: "First held alarm" }] : []}
                  />
                  <figcaption className="px-2 pt-3 pb-2"><ChartLegend items={["error", "threshold", "above", "clipping", "lost", "mark"]} /></figcaption>
                </figure>
              ) : <ErrorState error={series.error} what="telemetry" nested />}
            </div>
            {lead.ok && (
              <div id="claim" className="grid gap-px bg-rule sm:grid-cols-2 lg:grid-cols-4">
                <h3 className="sr-only">Where the headline comes from</h3>
                {[
                  ["Bearing", <>{lead.data.bearing_id}, outer race failed</>],
                  ["Threshold", <><span className="measured">{sig(lead.data.threshold, 4)}</span>, validation 99th percentile</>],
                  [`First held alarm (${lead.data.persistence_windows} in a row)`, <span key="a" className="measured">{dateTime(lead.data.first_persistent_alarm)}</span>],
                  ["Lead time", <><span className="measured">{num(lead.data.lead_time_to_end_h, 2)} h</span> before the run ended</>],
                ].map(([k, v]) => (
                  <div key={String(k)} className="bg-paper-2 px-5 py-4">
                    <p className="text-sm text-muted">{k}</p>
                    <p className="mt-1 text-sm text-ink">{v}</p>
                  </div>
                ))}
                <p className="bg-paper-2 px-5 py-3 text-xs text-muted sm:col-span-2 lg:col-span-4">
                  Source: <code>docs/EVALUATION.md</code>, section 1. <a href="/api/evaluation/lead-time" className="text-ink-2">Raw result</a>
                </p>
              </div>
            )}
          </div>
        </section>

        <section aria-labelledby="fleet-title" className="mx-auto max-w-[80rem] px-6 pb-32">
          <h2 id="fleet-title" className="text-[length:var(--text-section)]">All four bearings</h2>
          <p className="mt-3 max-w-[56ch] text-muted">At <span className="measured text-ink-2">{brg1 ? dateTime(brg1.assessed_at) : "n/a"}</span>, the last snapshot with a valid signal.</p>
          {fleet.ok ? (
            <div className="panels mt-8 overflow-x-auto">
              <table className="w-full min-w-[44rem] text-sm">
                <caption className="sr-only">Fleet status at the last snapshot with a valid signal</caption>
                <thead className="text-left text-muted">
                  <tr className="border-b border-rule">
                    <th scope="col" className="sticky left-0 bg-paper-2 px-5 py-2.5 font-medium">Bearing</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">Risk</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">ISO zone, estimated from acceleration</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Above threshold</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">Signal</th>
                  </tr>
                </thead>
                <tbody>
                  {fleet.data.bearings.map((b) => (
                    <tr key={b.bearing_id} className="border-b border-rule last:border-b-0">
                      <th scope="row" className="measured sticky left-0 bg-paper-2 px-5 py-3 text-left font-normal text-ink">{b.bearing_id}</th>
                      <td className="px-5 py-3"><span className="inline-flex items-center gap-3"><span className="measured w-10 text-right text-ink">{num(b.risk_score, 1)}</span><StatusChip level={riskLevel(b.risk_level)}>{sentence(b.risk_level)}</StatusChip></span></td>
                      <td className="px-5 py-3"><span className="inline-flex items-center gap-3"><StatusChip level={zoneLevel(b.iso_zone)}>{b.iso_zone}</StatusChip><span className="measured text-ink-2">{num(b.velocity_mms, 2)} mm/s</span></span></td>
                      <td className="measured px-5 py-3 text-right"><span className="text-ink">{int(b.above_threshold)}</span> <span className="text-muted">of {int(b.windows)}</span></td>
                      <td className="px-5 py-3">{b.signal_lost_tail > 0 ? <StatusChip level="unknown">Lost, last {b.signal_lost_tail}</StatusChip> : <span className="text-muted">Valid</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <div className="mt-8"><ErrorState error={fleet.error} what="fleet status" /></div>}
        </section>

        <section id="how" aria-labelledby="how-title" className="border-y border-rule bg-paper-3">
          <div className="mx-auto max-w-[80rem] px-6 py-32">
            <h2 id="how-title" className="text-[length:var(--text-section)]">How it works</h2>
            <p className="mt-3 max-w-[52ch] text-muted">Each stage, with its real output for BRG-01.</p>
            <div className="mt-10"><HowItWorks stages={stages} /></div>
          </div>
        </section>

        {/* before and after: what the sensor wrote, and what AutoInfra makes of it */}
        {snap?.ok && brg1 && (
          <section aria-labelledby="ba-title" className="mx-auto max-w-[80rem] px-6 py-32">
            <h2 id="ba-title" className="text-[length:var(--text-section)]">One snapshot, before and after</h2>
            <div className="panels mt-10 md:grid-cols-2">
              <div className="p-6">
                <h3 className="text-base text-muted">What the sensor wrote</h3>
                <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
                  <dt className="text-muted">Time</dt><dd className="measured text-ink">{dateTime(snap.data.timestamp)}</dd>
                  <dt className="text-muted">RMS</dt><dd className="measured text-ink">{num(snap.data.reading.rms_g, 4)} g</dd>
                  <dt className="text-muted">Kurtosis</dt><dd className="measured text-ink">{num(snap.data.reading.kurtosis_pearson, 3)}</dd>
                  <dt className="text-muted">Peak to peak</dt><dd className="measured text-ink">{num(snap.data.reading.peak_to_peak_g, 3)} g</dd>
                  <dt className="text-muted">Voltage range</dt><dd className="measured text-ink">{num(snap.data.reading.min_v, 3)} to {num(snap.data.reading.max_v, 3)} V</dd>
                </dl>
              </div>
              <div className="p-6">
                <h3 className="text-base text-muted">What AutoInfra makes of it</h3>
                <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
                  <dt className="text-muted">Verdict</dt><dd className="text-ink">Above threshold, {int(Math.round(snap.data.ratio))}× over</dd>
                  <dt className="text-muted">Likely fault</dt><dd className="text-ink">{report?.ok ? report.data.diagnosis.fault_hypothesis : "n/a"}</dd>
                  <dt className="text-muted">Risk</dt><dd><span className="measured mr-2 text-ink">{num(brg1.risk_score, 1)}</span><StatusChip level={riskLevel(brg1.risk_level)}>{sentence(brg1.risk_level)}</StatusChip></dd>
                  <dt className="text-muted">ISO zone</dt><dd><StatusChip level={zoneLevel(brg1.iso_zone)}>{brg1.iso_zone}</StatusChip> <span className="text-muted">estimated from acceleration</span></dd>
                  <dt className="text-muted">Next step</dt><dd className="text-ink">{NEXT_STEP[brg1.iso_zone] ?? "Keep monitoring"}; a technician signs off the report</dd>
                </dl>
              </div>
            </div>
          </section>
        )}

        <section aria-labelledby="needs-title" className="border-t border-rule">
          <div className="mx-auto grid max-w-[80rem] gap-10 px-6 py-32 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <div>
              <h2 id="needs-title" className="text-[length:var(--text-section)]">Run it on your machine</h2>
              <p className="mt-3 max-w-[44ch] text-muted">Windows or Linux. One command starts the API and this site.</p>
            </div>
            <div className="panels">
              <ul className="grid gap-px bg-rule sm:grid-cols-2">
                {[["Python", "3.12 or newer"], ["PostgreSQL", "16"], ["Node.js", "20 or newer"], ["Data", "NASA IMS bearing run 2, preprocessed"]].map(([k, v]) => (
                  <li key={k} className="bg-paper-2 px-5 py-4"><p className="text-sm text-muted">{k}</p><p className="text-ink">{v}</p></li>
                ))}
              </ul>
              <div className="px-5 py-4"><code className="text-ink">python scripts/run_app.py</code></div>
            </div>
          </div>
        </section>

        <section aria-labelledby="close-title" className="border-t border-rule">
          <div className="mx-auto max-w-[80rem] px-6 py-32">
            <div className="flex flex-wrap items-end justify-between gap-6">
              <div>
                <h2 id="close-title" className="text-[length:var(--text-section)]">See every bearing</h2>
                <p className="mt-3 max-w-[52ch] text-muted">Trends, risk, manual search and the incident report are one click away.</p>
              </div>
            {/* A full page load, not a client-side transition: the browser shows its own progress and always gets an HTML document. */}
            <a href="/app/overview" className="btn btn-primary btn-lg">Open dashboard</a>
            </div>
            <ul className="panels mt-10 sm:grid-cols-2 lg:grid-cols-4">
              {fleet.ok && fleet.data.bearings.map((b, i) => {
                const s = all[i];
                return (
                  <li key={b.bearing_id} className="p-5">
                    <div className="flex items-center justify-between gap-3">
                      <Link href={`/app/machines?tab=rig&bearing=${b.bearing_id}`} className="measured text-ink no-underline hover:underline">{b.bearing_id}</Link>
                      <StatusChip level={riskLevel(b.risk_level)}>{sentence(b.risk_level)}</StatusChip>
                    </div>
                    <div className="mt-4">
                      {s?.ok ? <Sparkline points={s.data.points} threshold={s.data.threshold} label={`${b.bearing_id} reconstruction error over the run, log scale, with the threshold`} /> : null}
                    </div>
                  </li>
                );
              })}
            </ul>
            <p className="mt-3 text-xs text-muted">Reconstruction error over the run on a log scale; the dashed line is the alarm threshold.</p>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
