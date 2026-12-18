import { Callout, Facts, Section, Stats } from "@/components/app/Page";
import { ErrorHistogram } from "@/components/charts/ErrorHistogram";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { RunPanel } from "@/components/fleet/RunPanel";
import { api, one } from "@/lib/api";
import type { Me } from "@/lib/auth";
import type { Aggregate, FamilyEntry, FamilyResults, Families, Jobs, ScenarioInfo } from "@/lib/datasetRuns";
import { dateTime, int, num, type Level } from "@/lib/format";
import type { GenScenario } from "@/lib/generalization";

type SP = Record<string, string | string[] | undefined>;

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : `${num(v * 100, 1)}%`);
const dec = (v: number | null | undefined, d = 3) => (v === null || v === undefined ? "n/a" : num(v, d));
const STATE: Record<FamilyEntry["status"]["state"], [Level, string]> = {
  evaluated: ["ok", "Evaluated"], not_evaluated: ["unknown", "Not evaluated"], queued: ["unknown", "Queued"], running: ["advisory", "Running"],
};
const KIND_TEXT: Record<string, string> = {
  S1_zero_shot: "Generalization, no target data",
  S2_target_scaling: "Transfer, target-fitted scaler",
  S3_target_threshold: "Transfer, target-calibrated threshold",
  S4_retrained: "Target-specific retraining",
};

function href(base: Record<string, string | undefined>, p: Record<string, string | undefined>): string {
  const q = Object.fromEntries(Object.entries({ tab: "generalisation", view: "runs", ...base, ...p }).filter(([, v]) => v !== undefined && v !== "")) as Record<string, string>;
  return `/app/evaluation?${new URLSearchParams(q)}`;
}

function hz(v: number | null): string {
  if (v === null) return "not stated by the source";
  return v >= 1000 ? `${num(v / 1000, v % 1000 ? 1 : 0)} kHz` : `${num(v, 0)} Hz`;
}

function LeadTimes({ f, sc }: { f: FamilyEntry; sc: GenScenario }) {
  if (!f.lead_time_applicable) {
    return <p className="text-sm text-ink-2">No lead time: CWRU recordings are short, stationary seeded-fault recordings, not run-to-failure data, so there is no degradation timeline to measure.</p>;
  }
  const failed = sc.lead_times.filter((l) => l.role === "failed");
  const controls = sc.lead_times.filter((l) => l.role === "control");
  if (!failed.length) return <p className="text-sm text-muted">No failed run in this dataset&apos;s test split.</p>;
  return (
    <div className="panels overflow-x-auto">
      <table className="w-full min-w-[36rem] text-sm">
        <caption className="sr-only">First persistent alarm per run</caption>
        <thead className="text-left text-muted"><tr className="border-b border-rule">
          {["Run", "Role", "First persistent alarm (h)", "End of run (h)", "Alarm before end of run (h)"].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i > 1 ? "text-right" : ""}`}>{h}</th>)}
        </tr></thead>
        <tbody>
          {[...failed, ...controls].map((l) => (
            <tr key={`${l.unit}-${l.bearing_id}`} className="border-b border-rule last:border-b-0">
              <th scope="row" className="measured px-4 py-2 text-left font-normal text-ink">{l.bearing_id}</th>
              <td className="px-4 py-2">{l.role === "failed" ? "failed at end (proxy)" : "healthy control"}</td>
              <td className="measured px-4 py-2 text-right">{l.first_persistent_alarm_h === null ? "none" : num(l.first_persistent_alarm_h, 1)}</td>
              <td className="measured px-4 py-2 text-right">{dec(l.end_of_run_h, 1)}</td>
              <td className="measured px-4 py-2 text-right">{l.role === "failed" ? (l.lead_time_h === null ? "not detected" : num(l.lead_time_h, 1)) : (l.false_persistent_alarm ? "false persistent alarm" : "no alarm")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Confusion({ sc, real }: { sc: GenScenario; real: boolean }) {
  const m = sc.metrics;
  const pos = real ? "Fault window" : "Proxy positive";
  const neg = real ? "Normal window" : "Proxy negative";
  return (
    <div className="panels overflow-x-auto">
      <table className="w-full min-w-[28rem] text-sm">
        <caption className="px-4 pt-3 text-left text-xs text-muted">
          {real ? "Against seeded-fault labels." : "Against proxy labels (end-of-run positives, healthy-control or early-life negatives); not verified fault diagnoses."}
        </caption>
        <thead className="text-left text-muted"><tr className="border-b border-rule">
          <th scope="col" className="px-4 py-2.5 font-medium">Label \ model</th>
          <th scope="col" className="px-4 py-2.5 text-right font-medium">Flagged</th>
          <th scope="col" className="px-4 py-2.5 text-right font-medium">Not flagged</th>
          <th scope="col" className="px-4 py-2.5 text-right font-medium">Total</th>
        </tr></thead>
        <tbody>
          <tr className="border-b border-rule"><th scope="row" className="px-4 py-2 text-left font-normal text-ink">{pos}</th><td className="measured px-4 py-2 text-right text-ink">{int(m.tp)} TP</td><td className="measured px-4 py-2 text-right">{int(m.fn)} FN</td><td className="measured px-4 py-2 text-right">{int(m.n_pos)}</td></tr>
          <tr><th scope="row" className="px-4 py-2 text-left font-normal text-ink">{neg}</th><td className="measured px-4 py-2 text-right">{int(m.fp)} FP</td><td className="measured px-4 py-2 text-right text-ink">{int(m.tn)} TN</td><td className="measured px-4 py-2 text-right">{int(m.n_neg)}</td></tr>
        </tbody>
      </table>
    </div>
  );
}

export async function DatasetEvaluation({ sp, me }: { sp: SP; me: Me }) {
  const famsR = await api<Families>("/datasets/families");
  if (!famsR.ok) return <div className="mt-8"><ErrorState error={famsR.error} what="dataset evaluation" /></div>;
  const cat = famsR.data;
  const ids = cat.families.map((f) => f.family);
  const fam = ids.includes(one(sp.dataset) ?? "") ? (one(sp.dataset) as string) : "ims_test2";
  const scenarioIds = cat.scenarios.map((s) => s.id);
  const scenario = scenarioIds.includes(one(sp.scenario) ?? "") ? (one(sp.scenario) as string) : "S1_zero_shot";
  const version = one(sp.version);
  const jobId = one(sp.job);
  const f = cat.families.find((x) => x.family === fam) as FamilyEntry;
  const base = { dataset: fam, scenario, version, job: jobId };
  const labels = Object.fromEntries(cat.families.map((x) => [x.family, x.label]));
  const sInfo = cat.scenarios.find((s) => s.id === scenario) as ScenarioInfo;

  const [resR, aggR, jobsR] = await Promise.all([
    api<FamilyResults>(`/datasets/families/${fam}/results${version ? `?version=${encodeURIComponent(version)}` : ""}`),
    api<Aggregate>(`/datasets/aggregate${jobId ? `?job_id=${encodeURIComponent(jobId)}` : ""}`),
    api<Jobs>("/datasets/jobs?limit=10"),
  ]);
  const latestJob = cat.active_job ?? (jobsR.ok ? jobsR.data.jobs[0] ?? null : null);
  const real = f.label_kind === "real";

  return (
    <>
      <Callout level="info" title="Offline benchmark evaluation, not live telemetry">
        {cat.notice} Labels, metrics and runs on this tab come from the generalization study&apos;s saved results (<span className="measured">outputs/generalization/runs/</span>).
      </Callout>

      <Section title="Run the evaluation" note="Uses the existing generalization pipeline">
        <RunPanel selected={fam} labels={labels} defaultSeeds={cat.default_seeds} blocked={cat.blocked_reasons}
          canRun={me.permissions.includes("model:score")} initialJob={latestJob} />
      </Section>

      <Section title="Dataset" note="Seven dataset families; each is evaluated on its own">
        <nav aria-label="Dataset" className="panels grid-cols-1 sm:grid-cols-2 xl:grid-cols-4">
          {cat.families.map((x) => {
            const [lvl, word] = STATE[x.status.state];
            const on = x.family === fam;
            return (
              <a key={x.family} href={href(base, { dataset: x.family, version: undefined })} aria-current={on ? "true" : undefined}
                className={`block p-4 no-underline ${on ? "!bg-cool-soft" : "hover:!bg-paper-3"}`}>
                <span className="block text-ink">{x.label}</span>
                <span className="measured block text-xs text-muted">{x.family}</span>
                <span className="mt-2 flex flex-wrap gap-1.5">
                  <StatusChip level={lvl}>{word}</StatusChip>
                  <StatusChip level={x.label_kind === "real" ? "ok" : "advisory"}>{x.label_kind === "real" ? "Seeded-fault labels" : "Proxy labels"}</StatusChip>
                  {x.status.last_attempt?.status === "failed" && <StatusChip level="critical">Last run failed</StatusChip>}
                </span>
              </a>
            );
          })}
        </nav>
      </Section>

      <div className="mt-8 grid gap-6 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="ds-about">
          <h2 id="ds-about" className="text-lg">{f.label}</h2>
          <p className="mt-1.5 max-w-[70ch] text-sm text-ink-2">{f.description}</p>
          <div className="mt-3">
            <Facts rows={[
              ["Type", f.data_type],
              ["Source", f.source ?? <span className="text-muted">not stated</span>],
              ["Sampling frequency", <span key="hz" className="measured">{hz(f.sampling_hz)}{f.normal_sampling_assumed_hz ? `; normal baseline read as ${hz(f.normal_sampling_assumed_hz)}` : ""}</span>],
              ["Labels", f.label_note],
              ["Evaluation units", <span key="u" className="measured">{f.evaluation_units}</span>],
              ["Evaluation samples", f.evaluation
                ? <span key="s" className="measured">{int(f.evaluation.rows)} rows, {int(f.evaluation.test_rows)} test; scored {int(f.evaluation.scored_positives)} positive / {int(f.evaluation.scored_negatives)} negative</span>
                : <span key="s" className="text-muted">not evaluated yet ({f.feature_rows !== null ? `${int(f.feature_rows)} feature rows available` : "no feature table"})</span>],
              ["Scenarios", f.scenarios_available.length ? f.scenarios_available.map((s) => cat.scenarios.find((c) => c.id === s)?.label).join(", ") : <span className="text-muted">none yet</span>],
            ]} />
          </div>
        </section>
        <section aria-labelledby="ds-status">
          <h2 id="ds-status" className="text-lg">Model and evaluation status</h2>
          <div className="panel mt-3 space-y-2 p-5 text-sm">
            <p><StatusChip level={STATE[f.status.state][0]}>{STATE[f.status.state][1]}</StatusChip></p>
            {f.evaluation && <p>Latest results: run <span className="measured">{f.evaluation.version}</span>, <span className="measured">{dateTime(f.evaluation.generated_utc)}</span> UTC, seeds <span className="measured">{f.evaluation.seeds.join(", ")}</span>.</p>}
            {f.status.job && <p>In run <span className="measured">{f.status.job.job_id}</span>: units {f.status.job.units_done} of {f.status.job.units_total}.</p>}
            {f.status.last_attempt && f.status.last_attempt.status !== "completed" && (
              <p className="text-ink-2">Last attempt <span className="measured">{f.status.last_attempt.job_id}</span>: {f.status.last_attempt.status}. {f.status.last_attempt.error}</p>
            )}
            <p className="text-muted">Source model: production IMS Test 2 autoencoder (read only). Scenario 4 trains separate models into the run folder; the production model is never replaced.</p>
          </div>
        </section>
      </div>

      <Section title="Scenario" note="Choosing a scenario chooses which saved result to view">
        <nav aria-label="Scenario" className="panels grid-cols-1 md:grid-cols-2 xl:grid-cols-4">
          {cat.scenarios.map((s) => (
            <a key={s.id} href={href(base, { scenario: s.id })} aria-current={s.id === scenario ? "true" : undefined}
              className={`block p-4 no-underline ${s.id === scenario ? "!bg-cool-soft" : "hover:!bg-paper-3"}`}>
              <span className="block text-ink">{s.label}</span>
              <span className="measured block text-xs text-muted">{s.id}</span>
              <span className="mt-2 block"><StatusChip level={s.kind === "within-dataset" ? "high" : s.uses_target_data ? "advisory" : "ok"}>{KIND_TEXT[s.id] ?? s.kind}</StatusChip></span>
              <span className="mt-2 block text-sm text-ink-2">{s.description}</span>
            </a>
          ))}
        </nav>
        <p className="mt-2 text-xs text-muted">Zero-shot measures how the IMS Test 2 model generalizes with no target data. Retrained is a new model fitted on the target dataset: a within-dataset reference, not evidence that the production model transfers.</p>
      </Section>

      {!resR.ok ? (
        <Section title="Results">
          {resR.error.kind === "not_found"
            ? <div className="panel p-6 text-sm text-muted">{resR.error.message} Run it above to produce results; nothing is shown until a run completes.</div>
            : <ErrorState error={resR.error} what="dataset results" />}
        </Section>
      ) : (
        <DatasetResults r={resR.data} f={f} scenario={scenario} sInfo={sInfo} real={real} base={base} scenarios={cat.scenarios} />
      )}

      <Section title="All datasets" id="aggregate" note={aggR.ok && aggR.data.selection.job_id ? `Run ${aggR.data.selection.job_id}` : "Newest completed result per dataset"}>
        {!aggR.ok ? <ErrorState error={aggR.error} what="aggregate results" /> : (
          <>
            <div className="panels overflow-x-auto">
              <table className="w-full min-w-[60rem] text-sm">
                <caption className="sr-only">F1 and ROC-AUC per dataset and scenario</caption>
                <thead className="text-left text-muted"><tr className="border-b border-rule">
                  <th scope="col" className="px-4 py-2.5 font-medium">Dataset</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Labels</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Run</th>
                  {cat.scenarios.map((s) => <th key={s.id} scope="col" className={`px-4 py-2.5 text-right font-medium ${s.id === scenario ? "text-ink" : ""}`}>{s.label}<span className="block text-xs font-normal">F1 / ROC-AUC</span></th>)}
                </tr></thead>
                <tbody>
                  {aggR.data.rows.map((row) => (
                    <tr key={row.family} className={`border-b border-rule last:border-b-0 ${row.family === fam ? "bg-paper-3" : ""}`}>
                      <th scope="row" className="px-4 py-2.5 text-left font-normal"><a href={href(base, { dataset: row.family, version: row.version ?? undefined })} className="text-ink">{row.label}</a></th>
                      <td className="px-4 py-2.5">{row.label_kind === "real" ? "seeded fault" : "proxy"}</td>
                      <td className="measured px-4 py-2.5">{row.version ?? <span className="text-muted">none</span>}</td>
                      {cat.scenarios.map((s) => {
                        const m = row.scenarios[s.id]?.metrics;
                        return <td key={s.id} className="measured px-4 py-2.5 text-right">{m ? `${dec(m.f1, 2)} / ${dec(m.roc_auc, 2)}` : <span className="text-muted">n/a</span>}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-muted">{aggR.data.note} Each row names the run it comes from; rows from different runs are never combined. A failed or missing dataset shows n/a.{jobId && <> <a href={href(base, { job: undefined })}>Show newest per dataset</a>.</>}</p>
          </>
        )}
      </Section>

      <Section title="Run history" note="Newest first">
        {!jobsR.ok ? <ErrorState error={jobsR.error} what="run history" /> : jobsR.data.jobs.length === 0 ? (
          <div className="panel p-6 text-sm text-muted">No run has been started from this page yet. Saved results above come from earlier runs (for example run <span className="measured">v1</span>).</div>
        ) : (
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[52rem] text-sm">
              <caption className="sr-only">Previous evaluation runs</caption>
              <thead className="text-left text-muted"><tr className="border-b border-rule">
                {["Run", "Datasets", "Requested by", "Started, UTC", "Status", "Completed / failed", ""].map((h, i) => <th key={h || i} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {jobsR.data.jobs.map((j) => (
                  <tr key={j.job_id} className="border-b border-rule last:border-b-0">
                    <td className="measured px-4 py-2.5 text-ink">{j.job_id}</td>
                    <td className="px-4 py-2.5">{j.kind === "all" ? "all seven" : j.families.map((x) => labels[x] ?? x).join(", ")}</td>
                    <td className="px-4 py-2.5">{j.requested_by}</td>
                    <td className="measured px-4 py-2.5">{dateTime(j.started_utc ?? j.created_utc)}</td>
                    <td className="px-4 py-2.5">{j.status}</td>
                    <td className="measured px-4 py-2.5">{j.counts.completed} / {j.counts.failed + j.counts.interrupted}</td>
                    <td className="px-4 py-2.5 text-right">{j.counts.completed > 0 && <a href={href(base, { job: j.job_id }) + "#aggregate"}>Compare</a>}</td>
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

function DatasetResults({ r, f, scenario, sInfo, real, base, scenarios }: {
  r: FamilyResults; f: FamilyEntry; scenario: string; sInfo: ScenarioInfo; real: boolean;
  base: Record<string, string | undefined>; scenarios: ScenarioInfo[];
}) {
  const res = r.result;
  const sc = res.scenarios[scenario];
  const run = r.run;
  if (!sc) return <Section title="Results"><div className="panel p-6 text-sm text-muted">Run {run.version} has no {sInfo.label} result for this dataset.</div></Section>;
  const m = sc.metrics;
  const thr = sc.thresholds?.length === 1 ? sc.thresholds[0] : undefined;
  return (
    <>
      <Section title={`Results: ${sInfo.label}`} note={<>Run <span className="measured">{run.version}</span> · <span className="measured">{dateTime(run.generated_utc)}</span> UTC · commit <span className="measured">{run.git_commit.slice(0, 7)}</span></>}>
        {r.versions.length > 1 && (
          <p className="mb-3 text-sm text-muted">Other runs with this dataset: {r.versions.filter((v) => v !== run.version).map((v, i) => <span key={v}>{i ? ", " : ""}<a href={href(base, { version: v })} className="measured">{v}</a></span>)}</p>
        )}
        <Stats items={[
          { label: "Precision", value: dec(m.precision) },
          { label: "Recall", value: dec(m.recall) },
          { label: "F1-score", value: dec(m.f1), note: sc.seed_mean ? `mean ± sd over seeds ${run.seeds.join(", ")}: ${dec(sc.seed_mean.f1)} ± ${dec(sc.seed_std?.f1)}` : undefined },
          { label: "False-positive rate", value: pct(m.fpr) },
        ]} />
        <Stats items={[
          { label: "ROC-AUC", value: dec(m.roc_auc), note: "threshold-free" },
          { label: "PR-AUC", value: dec(m.pr_auc), note: "average precision" },
          { label: real ? "Fault windows scored" : "Proxy positives scored", value: int(m.n_pos) },
          { label: real ? "Normal windows scored" : "Proxy negatives scored", value: int(m.n_neg) },
        ]} />
        <p className="mt-2 text-xs text-muted">
          Pooled over the dataset&apos;s {res.units.length} evaluation unit{res.units.length > 1 ? "s" : ""}; each test row is scored once.{scenario === "S4_retrained" ? ` Retrained figures show seed ${run.seeds[0]}.` : ""} Threshold{thr !== undefined ? ` ${num(thr, 4)}` : "s"}: {scenario === "S1_zero_shot" || scenario === "S2_target_scaling" ? "the production IMS Test 2 threshold" : `the ${run.threshold_quantile}th percentile of validation errors`}.
          {" "}Source: {r.source_files.join(", ")}.
        </p>
      </Section>

      <Callout level={real ? "info" : "advisory"} title={real ? "Seeded-fault labels" : "Proxy labels"}>{f.label_note}</Callout>

      <div className="mt-8 grid gap-6 xl:grid-cols-2">
        <section aria-labelledby="ds-cm">
          <h2 id="ds-cm" className="mb-3 text-lg">Confusion matrix</h2>
          <Confusion sc={sc} real={real} />
        </section>
        <section aria-labelledby="ds-hist">
          <h2 id="ds-hist" className="mb-3 text-lg">Reconstruction-error distribution</h2>
          <div className="panel p-5">
            <ErrorHistogram bins={r.histogram_log10_bins} threshold={thr}
              caption={`${res.label}, ${sInfo.label}${scenario === "S4_retrained" ? ` (seed ${run.seeds[0]})` : ""}. Each line is normalised to its own total.`}
              series={[
                { name: "validation", counts: sc.histogram.val, className: "stroke-muted" },
                { name: real ? "test normal" : "test negatives (proxy)", counts: sc.histogram.test_normal, className: "stroke-cool" },
                { name: real ? "test fault" : "test positives (proxy)", counts: sc.histogram.test_anomalous, className: "stroke-high" },
              ]} />
          </div>
        </section>
      </div>

      <Section title={f.lead_time_applicable ? "Persistent alarms before the end of the run" : "Lead time"} note={f.lead_time_applicable ? `${run.persistence_windows} consecutive snapshots above threshold; hours before the end of the recorded run, not before a verified failure` : undefined}>
        <LeadTimes f={f} sc={sc} />
      </Section>

      {res.recall_by_fault && (
        <Section title="Recall by seeded fault" note="Share of fault windows flagged, per scenario">
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <caption className="sr-only">Recall by fault type and diameter</caption>
              <thead className="text-left text-muted"><tr className="border-b border-rule">{["Fault", "Diameter (in)", "Windows", ...scenarios.map((s) => s.label)].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
              <tbody>
                {res.recall_by_fault.S1_zero_shot.map((row, i) => (
                  <tr key={i} className="border-b border-rule last:border-b-0">
                    <th scope="row" className="px-4 py-2.5 text-left font-normal text-ink">{{ IR: "Inner race", B: "Ball", OR6: "Outer race @6" }[row.fault_type] ?? row.fault_type}</th>
                    <td className="measured px-4 py-2.5 text-right">{num(row.fault_diameter_in, 3)}</td>
                    <td className="measured px-4 py-2.5 text-right">{int(row.n)}</td>
                    {scenarios.map((s) => <td key={s.id} className="measured px-4 py-2.5 text-right">{pct(res.recall_by_fault?.[s.id]?.[i]?.recall)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      <Section title="Every scenario for this dataset">
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[52rem] text-sm">
            <caption className="sr-only">Metrics of {res.label} per scenario</caption>
            <thead className="text-left text-muted"><tr className="border-b border-rule">
              {["Scenario", "Precision", "Recall", "F1", "FPR", "ROC-AUC", "PR-AUC"].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
            </tr></thead>
            <tbody>
              {scenarios.map((s) => {
                const x = res.scenarios[s.id]?.metrics;
                return (
                  <tr key={s.id} className={`border-b border-rule last:border-b-0 ${s.id === scenario ? "bg-paper-3" : ""}`}>
                    <th scope="row" className="px-4 py-2.5 text-left font-normal"><a href={href(base, { scenario: s.id })} className="text-ink">{s.label}</a> <span className="text-xs text-muted">{KIND_TEXT[s.id]}</span></th>
                    {x ? [dec(x.precision), dec(x.recall), dec(x.f1), pct(x.fpr), dec(x.roc_auc), dec(x.pr_auc)].map((v, i) => <td key={i} className="measured px-4 py-2.5 text-right">{v}</td>)
                      : <td colSpan={6} className="px-4 py-2.5 text-right text-muted">not in this run</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Evaluation protocol">
        <ul className="panel divide-y divide-rule text-sm">
          {res.units.map((u) => (
            <li key={u.name} className="p-4">
              <p className="measured text-ink">{u.name}</p>
              <p className="mt-1 text-ink-2">{u.protocol}</p>
              <p className="measured mt-1 text-xs text-muted">{Object.entries(u.splits).map(([k, v]) => `${k} ${v}`).join(" · ")} · scored {u.scored_pos} pos / {u.scored_neg} neg</p>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted">Production artifacts unchanged by this run: <span className="measured">{run.protected_artifacts_unchanged ? "yes" : "NO"}</span>. Source model <span className="measured">{run.source_model.checkpoint}</span>.</p>
      </Section>
    </>
  );
}
