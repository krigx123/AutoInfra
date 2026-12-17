import { bearingsFor, requirePermission } from "@/lib/auth";
import { Callout, Facts, ViewHeader, Section, Segmented, TechnicalDetails } from "@/components/app/Page";
import { ReportDownloads } from "@/components/app/ReportDownloads";
import { SignoffForm } from "@/components/app/SignoffForm";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, demoRequested, one, pickBearing, type Citation, type FullReport, type Series } from "@/lib/api";
import { FACTOR_NAMES } from "@/lib/factors";
import { dateTime, num, riskLevel, sentence, titleCase, trimFragment } from "@/lib/format";


const BREAKDOWN: Record<string, string> = {
  model_evidence: "Model evidence",
  physical_signature: "Physical signature",
  persistence: "Persistence",
  literature_support: "Manual support",
};

/** Backend text uses ISO timestamps and internal keys; show them the way the rest of the app does. */
function tidy(text: string): string {
  return text
    .replace(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:\+00:00|Z)/g, (m) => `${dateTime(m)} UTC`)
    .replace(/'(error_ratio|persistence|trend|iso_zone|clipping|history)'/g, (_, k: string) => FACTOR_NAMES[k] ?? k)
    .replace(/\b[A-Z]{2,}(?:_[A-Z]+)+\b/g, (m) => m.replace(/_/g, " ").toLowerCase());
}

/** Manual excerpts start with the PDF's running header; drop it. */
function stripHeader(text: string): string {
  return text.replace(/^[\s\S]*?DOCUMENT CODE:\s*\S+\s*(?:SECTION \d+:\s*(?:[A-Z0-9&\/-]+\s+)+)?/, "");
}

/** Turns internal references into something a reader can follow. */
function source(ref: string): string {
  const eng = ref.match(/^risk_engine:risk-v(.+)$/);
  if (eng) return `Risk engine, rules v${eng[1]}`;
  if (ref === "services.iso_estimator") return "ISO estimate from acceleration";
  const ev = ref.match(/^anomaly_events:([^@:]+)@(.+)$/);
  if (ev) return `Stored reading, ${ev[1]} at ${dateTime(ev[2])} UTC`;
  const win = ref.match(/^anomaly_events:([^:]+):last_(\d+)_windows$/);
  if (win) return `Last ${win[2]} readings of ${win[1]}`;
  const ep = ref.match(/^episode:(.+)$/);
  if (ep) return `Fault episode ${ep[1]}`;
  const doc = ref.match(/^(.*?)\s*\(Doc:\s*([^,]+),\s*Page\s*(\d+)\)$/);
  if (doc) return `${titleCase(doc[1])}, page ${doc[3]}`;
  const oem = ref.match(/^([A-Z0-9-]+)\s+p\.(\d+)/);
  if (oem) return `${oem[1]}, page ${oem[2]}`;
  return ref.replace(/\s*\[chunk [^\]]+\]/, "");
}

function Cite({ children }: { children: string }) {
  return <p className="mt-1 text-xs text-muted">Source: {source(children)}</p>;
}

function citeLabel(c: Citation): string {
  if (c.source_type === "document" && c.document_code) return `${c.document_code}, page ${c.page_number}${c.section_title ? `, ${titleCase(c.section_title).replace(/^Section \d+:\s*/, "")}` : ""}`;
  return source(c.reference);
}

export async function ReportView({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  const me = await requirePermission("recommendations:read");
  const bearing = pickBearing(sp.bearing, bearingsFor(me));
  const demo = await demoRequested();
  const header = (
    <ViewHeader title="Incident Reports" actions={<Segmented label="Bearing" options={bearingsFor(me)} value={bearing} href={(b) => `/app/maintenance?tab=reports&bearing=${b}`} />}>
      Pick a flagged snapshot and write the report. It runs in six steps, from the problem to a technician&apos;s sign-off, and every claim names its source.
    </ViewHeader>
  );

  const s = await api<Series>(`/bearings/${bearing}/series`, { demo });
  if (!s.ok) return <>{header}<div className="mt-8"><ErrorState error={s.error} what="telemetry" /></div></>;
  const flagged = s.data.points.filter((p) => p.anomaly || p.signal_lost).reverse();
  if (!flagged.length) {
    return (
      <>
        {header}
        <div className="panel mt-8 p-6">
          <h2 className="text-lg">Nothing to report on {bearing}</h2>
          <p className="mt-2 text-sm text-ink-2">No snapshot went above the threshold, so there is no incident to write up.</p>
        </div>
      </>
    );
  }
  const lastValid = flagged.find((p) => !p.signal_lost) ?? flagged[0];
  const ts = flagged.some((p) => p.timestamp === one(sp.ts)) ? (one(sp.ts) as string) : lastValid.timestamp;
  const point = flagged.find((p) => p.timestamp === ts)!;
  const generate = one(sp.generate) === "1";

  const picker = (
    <form method="get" action="/app/maintenance" className="mt-6 flex flex-wrap items-end gap-3">
          <input type="hidden" name="tab" value="reports" />
      <input type="hidden" name="bearing" value={bearing} />
      <input type="hidden" name="generate" value="1" />
      <label className="block">
        <span className="mb-1.5 block text-sm text-ink-2">Flagged snapshot ({flagged.length}, newest first)</span>
        <select name="ts" defaultValue={ts} className="input measured w-80 max-w-full">
          {flagged.map((p) => (
            <option key={p.timestamp} value={p.timestamp}>
              {dateTime(p.timestamp)}  {p.signal_lost ? "signal lost" : `${num(p.error / s.data.threshold, 1)}×`}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" className="btn btn-primary">{generate ? "Write again" : "Write report"}</button>
    </form>
  );

  if (!generate) {
    return (
      <>
        {header}
        {picker}
        <p className="mt-8 max-w-prose text-sm text-muted">The report runs six steps: diagnosis, history, maintenance manuals, ISO check, risk score, then the write-up. It uses fixed rules, so the same snapshot always gives the same report.</p>
      </>
    );
  }

  const demoData = s.data.source === "demo_csv";
  const body = demoData
    ? { event: { component_id: bearing, timestamp: ts, reconstruction_error: point.error, anomaly_threshold: s.data.threshold, anomaly_status: point.anomaly ? "POTENTIAL_ANOMALY" : "NORMAL", clipping_flag: point.clipping, telemetry: { rms: point.rms ?? 0, peak_to_peak: point.peak_to_peak ?? 0, kurtosis: point.kurtosis ?? 0 } }, include_markdown: true }
    : { component_id: bearing, timestamp: ts, include_markdown: true, save: true };
  const r = await api<FullReport>("/diagnose", { method: "POST", body, demo });

  if (!r.ok) return <>{header}{picker}<div className="mt-8"><ErrorState error={r.error} what="incident report" /></div></>;
  const rep = r.data;
  const d = rep.diagnosis;
  const rca = rep.root_cause_analysis;
  const risk = rep.risk_assessment;
  const docs = rep.citations.filter((c) => c.source_type === "document");
  const base = `incident-${bearing}-${ts.slice(0, 16).replace(/[:T]/g, "")}`;

  return (
    <>
      {header}
      {picker}
      {point.signal_lost && <Callout title="Signal lost on this snapshot">The sensor returned almost no signal. The report below says so, but pick an earlier snapshot for a meaningful diagnosis.</Callout>}

      <article className="mt-10" aria-labelledby="rep-title">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-rule pb-6">
          <div>
            <h2 id="rep-title" className="text-2xl">{bearing} at <span className="measured">{dateTime(ts)}</span> UTC</h2>
            <p className="mt-1 text-sm text-muted">Written in {num(rep.workflow_trace.reduce((a, n) => a + n.ms, 0), 0)} ms by {rep.workflow_trace.length} steps{demoData ? ", from demo data" : ""}.</p>
          </div>
          <ReportDownloads base={base} markdown={rep.markdown} json={JSON.stringify(rep, null, 2)} />
        </div>

        <Section title="1. Problem identified">
          <p className="max-w-prose text-ink-2">{tidy(rep.incident_summary)}</p>
          {rca.problem_statement && (
            <div className="mt-3">
              <p className="max-w-prose text-sm text-ink-2">{tidy(rca.problem_statement.statement)}</p>
              <Cite>{rca.problem_statement.citation}</Cite>
            </div>
          )}
        </Section>

        {d && (
          <Section title="2. Diagnosis">
            <div className="panel p-6">
              <p className="text-xl text-ink">{d.fault_hypothesis}</p>
              <p className="mt-3 text-sm text-muted">Confidence <span className="measured text-ink">{num(d.confidence, 2)}</span> of 1</p>
              <div className="mt-1.5 h-2 max-w-sm rounded-full bg-paper-3" role="img" aria-label={`Confidence ${num(d.confidence, 2)} of 1`}>
                <div className="h-full rounded-full bg-cool" style={{ width: `${d.confidence * 100}%` }} />
              </div>
              <p className="mt-5 max-w-prose text-sm text-ink-2">{tidy(d.rationale)}</p>
              {d.alternative_hypotheses.length > 0 && <p className="mt-3 text-sm text-muted">Also possible: {d.alternative_hypotheses.join("; ")}.</p>}
              {risk && (
                <p className="mt-4 flex flex-wrap items-center gap-2 text-sm text-ink-2">
                  Risk <span className="measured">{num(risk.score, 1)} / 100</span> <StatusChip level={riskLevel(risk.level)}>{sentence(risk.level)}</StatusChip>
                  <span className="text-muted">· data quality {risk.data_quality.toUpperCase() === "OK" ? "usable" : sentence(risk.data_quality.replace(/_/g, " ")).toLowerCase()}</span>
                </p>
              )}
            </div>
          </Section>
        )}

        <Section title="3. Supporting evidence" note={`${rep.citations.length} sources cited, ${docs.length} from manuals`}>
          {d && (
            <ul className="panel divide-y divide-rule">
              {d.evidence.map((c, i) => (
                <li key={i} className="px-5 py-3 text-sm">
                  <p className="text-ink">{tidy(c.claim)}</p>
                  <p className="mt-1 text-xs text-muted">Source: {citeLabel(c)}</p>
                </li>
              ))}
            </ul>
          )}
          <section aria-labelledby="rep-sources" className="mt-6">
            <h3 id="rep-sources" className="mb-2 text-base">Sources</h3>
            <div className="panel overflow-x-auto">
              <table className="w-full min-w-[36rem] text-sm">
                <thead><tr className="border-b border-rule text-left text-muted"><th scope="col" className="px-5 py-2.5 font-normal">Source</th><th scope="col" className="px-5 py-2.5 font-normal">What it supports</th><th scope="col" className="px-5 py-2.5 text-right font-normal">Match</th></tr></thead>
                <tbody>
                  {rep.citations.map((c, i) => (
                    <tr key={i} className="border-b border-rule last:border-0 align-top">
                      <td className="px-5 py-2.5 text-ink">{citeLabel(c)}</td>
                      <td className="max-w-[32rem] px-5 py-2.5 text-ink-2">{tidy(c.claim)}</td>
                      <td className="measured px-5 py-2.5 text-right text-muted">{c.similarity_score === null ? "" : num(c.similarity_score, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <TechnicalDetails title="Root cause analysis, timeline and confidence breakdown">
            <div className="mt-4 space-y-6">
              <h3 className="text-base">Root cause analysis</h3>
              {d && (
                <dl className="max-w-md space-y-2 text-sm">
                  {Object.entries(d.confidence_breakdown).map(([k, v]) => (
                    <div key={k} className="grid grid-cols-[minmax(0,1fr)_8rem_3rem] items-center gap-3">
                      <dt className="text-ink-2">{BREAKDOWN[k] ?? sentence(k.replace(/_/g, " "))}</dt>
                      <dd className="h-1.5 rounded-full bg-paper-3"><div className="h-full rounded-full bg-muted" style={{ width: `${v * 100}%` }} /></dd>
                      <dd className="measured text-right text-ink">{num(v, 2)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {risk && <Facts rows={[["Biggest risk factors", [...risk.factors].sort((x, y) => y.contribution - x.contribution).slice(0, 3).map((f) => `${FACTOR_NAMES[f.name] ?? f.name} ${num(f.contribution, 1)}`).join(", ")]]} />}
              {rca.timeline && rca.timeline.length > 0 && (
                <div>
                  <h4 className="mb-2 text-sm text-ink">Timeline</h4>
                  <div className="panel overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead><tr className="border-b border-rule text-left text-muted"><th scope="col" className="px-5 py-2.5 font-normal">When (UTC)</th><th scope="col" className="px-5 py-2.5 font-normal">What happened</th><th scope="col" className="px-5 py-2.5 font-normal">Source</th></tr></thead>
                      <tbody>
                        {rca.timeline.map((t) => (
                          <tr key={t.timestamp + t.event} className="border-b border-rule last:border-0">
                            <td className="measured whitespace-nowrap px-5 py-2.5 text-ink">{dateTime(t.timestamp)}</td>
                            <td className="px-5 py-2.5 text-ink-2">{tidy(t.event)}</td>
                            <td className="px-5 py-2.5 text-xs text-muted">{source(t.reference)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {rca.probable_root_cause && rca.probable_root_cause.length > 0 && (
                <div>
                  <h4 className="text-sm text-ink">Probable root cause</h4>
                  <ul className="mt-1 space-y-3">{rca.probable_root_cause.map((c) => <li key={c.statement} className="max-w-prose text-ink-2">{tidy(c.statement)}<Cite>{c.citation}</Cite></li>)}</ul>
                </div>
              )}
              {rca.contributing_factors && rca.contributing_factors.length > 0 && (
                <div>
                  <h4 className="text-sm text-ink">Contributing factors</h4>
                  <ul className="mt-1 space-y-3">{rca.contributing_factors.map((c) => <li key={c.factor} className="max-w-prose text-sm text-ink-2">{tidy(c.factor)}<Cite>{c.citation}</Cite></li>)}</ul>
                </div>
              )}
              {rep.missing_evidence.length > 0 && JSON.stringify(rep.missing_evidence) !== JSON.stringify(rca.verification_required ?? []) && (
                <div>
                  <h4 className="text-sm text-ink">What this report could not see</h4>
                  <ul className="mt-1 max-w-prose list-disc space-y-1 pl-5 text-sm text-ink-2">{rep.missing_evidence.map((m) => <li key={m}>{m}</li>)}</ul>
                </div>
              )}
            </div>
          </TechnicalDetails>
        </Section>

        <Section title="4. Recommended actions" note="From the maintenance manuals, with page citations">
          {rep.maintenance_directives.length === 0 ? <p className="text-sm text-muted">No manual passage matched this fault well enough to cite.</p> : (
            <ol className="panel list-decimal divide-y divide-rule pl-10">
              {rep.maintenance_directives.map((m, i) => (
                <li key={i} className="py-3 pr-5 text-sm">
                  <p className="text-ink-2">{trimFragment(stripHeader(m.instruction))}</p>
                  <Cite>{m.citation}</Cite>
                </li>
              ))}
            </ol>
          )}
        </Section>

        <Section title="5. Technician checklist">
          <ul className="panel divide-y divide-rule">
            {rep.compliance_checklist.map((c, i) => (
              <li key={i} className="flex gap-3 px-5 py-3 text-sm">
                <span aria-hidden="true" className="mt-0.5 inline-block h-4 w-4 shrink-0 rounded-[3px] border border-muted" />
                <div>
                  <p className="text-ink">{c.item}</p>
                  <p className="mt-1 text-ink-2">{tidy(c.status)}</p>
                  <p className="mt-1 text-ink-2">{c.directive}</p>
                  {c.citation && <Cite>{c.citation}</Cite>}
                </div>
              </li>
            ))}
            {(rca.verification_required ?? []).map((v) => (
              <li key={v} className="flex gap-3 px-5 py-3 text-sm">
                <span aria-hidden="true" className="mt-0.5 inline-block h-4 w-4 shrink-0 rounded-[3px] border border-muted" />
                <p className="text-ink-2">Check before closing: {v}</p>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="6. Human sign-off">
          {rep.report_id && <p className="mb-4 text-sm text-muted">This report is stored in the database as <span className="measured">{rep.report_id}</span>, exactly as shown here.</p>}
          <SignoffForm signer={me.full_name} bearing={bearing} timestamp={ts} disabledReason={demoData ? "Sign-off is off while demo data is in use: it writes to the maintenance log in PostgreSQL." : undefined} />
        </Section>
      </article>
    </>
  );
}
