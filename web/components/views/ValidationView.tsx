import { Callout, Facts, ViewHeader, Section, Segmented, Stats, TechnicalDetails } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { ConfusionMatrix, FoldStrip, RunStatusChip, fmt } from "@/components/validation/Parts";
import { one } from "@/lib/api";
import { requirePermission } from "@/lib/auth";
import { dateTime, int, num } from "@/lib/format";
import {
  METRICS, VALIDATION_ENDPOINTS, isNotConnected, meanStd, validationApi,
  type Outcome, type RunDetail, type ValSource, type ValidationRun,
} from "@/lib/validation";


// The model comparison and dataset generalisation have their own tabs in Model Evaluation.
const TABS = ["Overview", "Cross-validation", "Predictions", "Run history"] as const;
type Tab = (typeof TABS)[number];
const OUTCOMES: Outcome[] = ["TP", "TN", "FP", "FN"];
const OUTCOME_WORD: Record<Outcome, string> = { TP: "True positive", TN: "True negative", FP: "False positive", FN: "False negative" };
const PAGE = 25;

function SourceBanner({ source }: { source: ValSource | undefined }) {
  if (source !== "mock") return null;
  return (
    <Callout level="critical" title="Mock development data: these are not results">
      The validation API is not available, and this server runs with AUTOINFRA_VALIDATION_MOCK=1, so the frontend shows generated placeholder numbers to exercise the layout. Every id starts with MOCK. Nothing here describes a model.
    </Callout>
  );
}

function NotConnected({ what, endpoint }: { what: string; endpoint: string }) {
  return (
    <div role="status" className="panel flex flex-col gap-2 p-6">
      <div className="flex items-center gap-3"><StatusChip level="unknown">Not connected</StatusChip><h3 className="text-lg">No {what} yet</h3></div>
      <p className="max-w-prose text-sm text-muted">The API does not serve <code className="measured">{endpoint}</code> right now. Results appear here once it does; nothing is estimated or filled in meanwhile. Contract: docs/validation/API_CONTRACT.md.</p>
    </div>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <div className="panel p-6 text-sm text-muted">{children}</div>;
}

export async function ValidationView({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  await requirePermission("evaluation:read");
  const tab = (TABS as readonly string[]).includes(one(sp.section) ?? "") ? (one(sp.section) as Tab) : "Overview";
  const header = (
    <ViewHeader title="Validation">
      Pick one model on one dataset to see how it was tested: its scores, what it caught and missed, each cross-validation fold, and every individual prediction.
    </ViewHeader>
  );
  const runsRes = await validationApi.listRuns();
  const runs = runsRes.ok ? runsRes.data.runs : [];
  // what the selector offers: one evaluation (run, dataset, model) of the real API, or a mock run
  const withResults = runsRes.ok && runsRes.data.evaluations ? runsRes.data.evaluations : runs.filter((r) => r.results_available);
  const keyOf = (r: ValidationRun) => r.key ?? r.run_id;
  const runId = withResults.some((r) => keyOf(r) === one(sp.run)) ? (one(sp.run) as string) : keyOf(withResults.find((r) => r.preferred) ?? withResults[0] ?? { run_id: "" } as ValidationRun) || undefined;
  const base: Record<string, string> = { section: tab, ...(runId ? { run: runId } : {}) };
  const href = (p: Record<string, string | undefined>) => {
    const q = new URLSearchParams();
    Object.entries({ ...base, ...p }).forEach(([k, v]) => v !== undefined && v !== "" && q.set(k, v));
    return `/app/evaluation?tab=validation&${q}`;
  };

  return (
    <>
      {header}
      <SourceBanner source={runsRes.ok ? runsRes.data.source : undefined} />
      <div className="mt-6">
        <Segmented label="Validation Centre section" options={[...TABS]} value={tab} href={(v) => href({ section: v, outcome: undefined, sample: undefined, page: undefined })} />
      </div>
      {runs.length > 0 && tab !== "Run history" && (
        <form method="get" action="/app/evaluation" className="mt-4 flex flex-wrap items-end gap-3 text-sm">
          <input type="hidden" name="tab" value="validation" />
          <input type="hidden" name="section" value={tab} />
          <label className="flex flex-col gap-1">
            <span className="text-muted">Evaluation</span>
            <select name="run" defaultValue={runId} className="rounded-control border border-rule-2 bg-paper-2 px-3 py-1.5 text-ink">
              {withResults.map((r) => <option key={keyOf(r)} value={keyOf(r)}>{r.dataset_label ?? r.dataset} · {r.model} · {r.protocol.name}{r.key ? ` · ${r.run_id}` : ""}</option>)}
            </select>
          </label>
          <button type="submit" className="btn">Show</button>
        </form>
      )}
      {!runsRes.ok ? (isNotConnected(runsRes.error) ? <div className="mt-8"><NotConnected what="evaluation runs" endpoint={VALIDATION_ENDPOINTS.runs} /></div> : <div className="mt-8"><ErrorState error={runsRes.error} what="evaluation runs" /></div>) :
       tab === "Run history" ? <RunHistory runs={runs} /> :
       !runId ? <div className="mt-8"><Empty>No evaluation run has results yet. See the run history for runs in progress or failed.</Empty></div> :
       <RunTabs tab={tab} runId={runId} sp={sp} href={href} />}
    </>
  );
}

async function RunTabs({ tab, runId, sp, href }: { tab: Tab; runId: string; sp: Record<string, string | string[] | undefined>; href: (p: Record<string, string | undefined>) => string }) {
  const res = await validationApi.getRun(runId);
  if (!res.ok) return <div className="mt-8">{isNotConnected(res.error) ? <NotConnected what="run results" endpoint={VALIDATION_ENDPOINTS.run(runId)} /> : <ErrorState error={res.error} what="the run" />}</div>;
  const d = res.data;
  return (
    <>
      {res.data.source === "mock" && <SourceBanner source="mock" />}
      {tab === "Overview" && <Overview d={d} href={href} />}
      {tab === "Cross-validation" && <CrossValidation d={d} />}
      {tab === "Predictions" && <Predictions d={d} sp={sp} href={href} />}
    </>
  );
}

function RunFacts({ r, d }: { r: ValidationRun; d: RunDetail }) {
  return (
    <Facts rows={[
      ["Dataset", <>{r.dataset_label ?? r.dataset} <span className="measured text-muted">{r.dataset}</span>{r.label_kind && <> <StatusChip level={r.label_kind === "real" ? "ok" : "advisory"}>{r.label_kind === "real" ? "Real labels" : "Proxy labels"}</StatusChip></>}</>],
      ["Model", r.model],
      ["Evaluation protocol", <>{r.protocol.name}<span className="block text-xs text-muted">{r.protocol.description}</span></>],
      ["Folds", r.protocol.n_folds !== null ? int(r.protocol.n_folds) : "set per dataset"],
      ...(r.seeds?.length ? [["Seeds", <span key="seeds" className="measured">{r.seeds.join(", ")}</span>] as [string, React.ReactNode]] : []),
      ["Samples", r.n_samples !== null ? int(r.n_samples) : "not available"],
      ["Class distribution", `${int(d.class_distribution.positive)} anomalous · ${int(d.class_distribution.negative)} normal`],
      ["Split signature", <span key="s" className="measured">{r.protocol.split_signature}</span>],
      ["Run", <span key="r" className="measured">{r.run_id} · {dateTime(r.created_utc)} UTC</span>],
      ...(d.source_files?.length ? [["Source", <span key="f" className="measured">{d.source_files.join(", ")}</span>] as [string, React.ReactNode]] : []),
    ]} />
  );
}

function Overview({ d, href }: { d: RunDetail; href: (p: Record<string, string | undefined>) => string }) {
  const r = d.run;
  return (
    <>
      <p className="mt-6 flex flex-wrap items-center gap-2 text-sm text-ink-2">
        {r.model} on {r.dataset_label ?? r.dataset}
        {r.label_kind && <StatusChip level={r.label_kind === "real" ? "ok" : "advisory"}>{r.label_kind === "real" ? "Real fault labels" : "Proxy labels"}</StatusChip>}
        <span className="text-muted">· {r.protocol.name}</span>
      </p>
      <Section title="Scores" note={`Mean ± standard deviation over ${r.protocol.n_folds ?? d.folds.length} folds${r.seeds && r.seeds.length > 1 ? " (seeds averaged inside each fold first)" : ""}`}>
        <Stats items={METRICS.map(([k, label]) => ({
          label, value: fmt(d.aggregate[k]?.mean),
          note: d.aggregate[k]?.std !== null && d.aggregate[k]?.std !== undefined ? `± ${num(d.aggregate[k].std as number, 3)}` : "no spread available",
        }))} />
      </Section>
      <Section title="What it caught and missed" note={d.confusion_note ?? "Pooled over all folds"}>
        <ConfusionMatrix c={d.confusion} href={(o) => href({ section: "Predictions", outcome: o, page: undefined, sample: undefined })} />
      </Section>
      <TechnicalDetails title="Run details, split signature and source files">
        <RunFacts r={r} d={d} />
      </TechnicalDetails>
    </>
  );
}

const foldLabel = (f: { fold: number | string; seed?: number }) => (f.seed !== undefined ? `${f.fold} · seed ${f.seed}` : String(f.fold));

function CrossValidation({ d }: { d: RunDetail }) {
  if (!d.folds.length) return <div className="mt-8"><Empty>This run has no fold results.</Empty></div>;
  // a fold run with several seeds has one row per seed; sample counts are summed over distinct folds only
  const distinct = d.folds.filter((f, i) => d.folds.findIndex((g) => g.fold === f.fold) === i);
  const seeded = d.folds.some((f) => f.seed !== undefined);
  return (
    <>
      <Section title="Fold-wise metrics" note={`${d.run.protocol.name}: ${d.run.protocol.description}`}>
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[60rem] text-sm">
            <caption className="sr-only">Metrics per fold with mean and standard deviation</caption>
            <thead className="text-left text-muted">
              <tr className="border-b border-rule">
                {["Fold", "Samples", "Anomalous", "Normal", "Threshold", ...METRICS.map((m) => m[1])].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {d.folds.map((f) => (
                <tr key={foldLabel(f)} className="border-b border-rule">
                  <th scope="row" className="measured px-4 py-2.5 text-left font-normal">{foldLabel(f)}{f.skip_reason && <span className="block text-xs text-muted">Skipped: {f.skip_reason}</span>}</th>
                  <td className="measured px-4 py-2.5 text-right">{int(f.n_samples)}</td>
                  <td className="measured px-4 py-2.5 text-right">{int(f.n_pos)}</td>
                  <td className="measured px-4 py-2.5 text-right">{int(f.n_neg)}</td>
                  <td className="measured px-4 py-2.5 text-right">{fmt(f.threshold, 4)}</td>
                  {METRICS.map(([k]) => <td key={k} className={`measured px-4 py-2.5 text-right ${f.metrics[k] === null ? "text-muted" : ""}`}>{fmt(f.metrics[k])}</td>)}
                </tr>
              ))}
              <tr className="border-b border-rule bg-paper-3">
                <th scope="row" className="px-4 py-2.5 text-left font-medium">Mean ± SD</th>
                <td className="measured px-4 py-2.5 text-right">{int(distinct.reduce((a, f) => a + f.n_samples, 0))}</td>
                <td className="measured px-4 py-2.5 text-right">{int(distinct.reduce((a, f) => a + f.n_pos, 0))}</td>
                <td className="measured px-4 py-2.5 text-right">{int(distinct.reduce((a, f) => a + f.n_neg, 0))}</td>
                <td />
                {METRICS.map(([k]) => {
                  // with seeds, the backend's aggregate (seeds averaged inside each fold first); else computed from the rows
                  const s = seeded ? { mean: d.aggregate[k]?.mean ?? null, std: d.aggregate[k]?.std ?? null } : meanStd(d.folds.map((f) => f.metrics[k]));
                  return <td key={k} className="measured px-4 py-2.5 text-right text-ink">{s.mean === null ? "not available" : `${num(s.mean, 3)}${s.std !== null ? ` ± ${num(s.std, 3)}` : ""}`}</td>;
                })}
              </tr>
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-muted">{seeded
          ? "One row per fold and seed. Sample counts sum each fold once. Mean ± sample standard deviation is the backend's aggregate over folds, with seeds averaged inside each fold first; a metric missing for a fold is left out of its mean and never counted as zero."
          : "Sums and mean ± sample standard deviation are computed here from the fold rows; a metric missing for a fold is left out of its mean and never counted as zero."}</p>
      </Section>
      <Section title="Performance across folds">
        <div className="panel p-5"><FoldStrip folds={d.folds} caption={`${d.run.model} on ${d.run.dataset_label ?? d.run.dataset}, ${seeded ? `${distinct.length} folds × ${d.run.seeds?.length ?? 1} seeds` : `${d.folds.length} folds`}`} /></div>
      </Section>
      <Section title="Class distribution per fold">
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[36rem] text-sm">
            <caption className="sr-only">Anomalous and normal samples per fold</caption>
            <thead className="text-left text-muted"><tr className="border-b border-rule">{["Fold", "Anomalous", "Normal", "Anomalous share"].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
            <tbody>
              {distinct.map((f) => (
                <tr key={String(f.fold)} className="border-b border-rule last:border-b-0">
                  <th scope="row" className="measured px-4 py-2.5 text-left font-normal">{f.fold}</th>
                  <td className="measured px-4 py-2.5 text-right">{int(f.n_pos)}</td>
                  <td className="measured px-4 py-2.5 text-right">{int(f.n_neg)}</td>
                  <td className="measured px-4 py-2.5 text-right">{f.n_samples ? `${num((100 * f.n_pos) / f.n_samples, 1)}%` : "not available"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}

async function Predictions({ d, sp, href }: { d: RunDetail; sp: Record<string, string | string[] | undefined>; href: (p: Record<string, string | undefined>) => string }) {
  const outcome = OUTCOMES.includes(one(sp.outcome) as Outcome) ? (one(sp.outcome) as Outcome) : undefined;
  const foldIds = [...new Set(d.folds.map((f) => String(f.fold)))];
  const foldRaw = one(sp.fold);
  const fold = foldRaw !== undefined && foldIds.includes(foldRaw) ? foldRaw : undefined;
  const seed = d.run.seeds?.[0];   // as on the Model benchmark page: predictions of the first seed
  const page = Math.max(0, Number(one(sp.page) ?? 0) || 0);
  const key = d.run.key ?? d.run.run_id;
  const res = await validationApi.listPredictions(key, { outcome, fold, seed, offset: page * PAGE, limit: PAGE });
  if (!res.ok) return <div className="mt-8">{isNotConnected(res.error) ? <NotConnected what="prediction records" endpoint={VALIDATION_ENDPOINTS.predictions(d.run.run_id)} /> : <ErrorState error={res.error} what="predictions" />}</div>;
  const p = res.data;
  const sample = one(sp.sample);
  const rowOf = (x: { row_id?: string; sample_id: string }) => x.row_id ?? x.sample_id;
  // real rows carry every field; only mock data has a per-sample endpoint
  const found = sample ? p.items.find((x) => rowOf(x) === sample) : undefined;
  const detail = !sample ? null : found && p.source !== "mock" ? { ok: true as const, data: found } : await validationApi.getPrediction(key, sample);
  const keep = { outcome, fold };
  const pages = Math.max(1, Math.ceil(p.total / PAGE));
  return (
    <>
      <Section title="Prediction verification" note={`Each scored sample with its label, the model's call and the threshold it was judged against.${seed !== undefined ? ` ${d.run.model}, seed ${seed}.` : ""}`}>
        <div className="flex flex-wrap items-end gap-4">
          <nav aria-label="Filter by outcome" className="inline-flex flex-wrap rounded-control border border-rule-2 bg-paper-2 p-0.5">
            {[undefined, ...OUTCOMES].map((o) => (
              <a key={o ?? "all"} href={href({ ...keep, outcome: o, page: undefined, sample: undefined })} aria-current={o === outcome ? "true" : undefined}
                className={`whitespace-nowrap rounded-[4px] px-3 py-1.5 text-sm no-underline ${o === outcome ? "bg-cool-soft text-ink" : "text-muted hover:text-ink"}`}>
                {o ? `${OUTCOME_WORD[o]}s` : "All"} <span className="measured">{o ? int(p.counts[o]) : int(OUTCOMES.reduce((a, k) => a + p.counts[k], 0))}</span>
              </a>
            ))}
          </nav>
          <nav aria-label="Filter by fold" className="inline-flex flex-wrap rounded-control border border-rule-2 bg-paper-2 p-0.5">
            {[undefined, ...foldIds].map((f) => (
              <a key={f ?? "all"} href={href({ ...keep, fold: f, page: undefined, sample: undefined })} aria-current={f === fold ? "true" : undefined}
                className={`measured whitespace-nowrap rounded-[4px] px-3 py-1.5 text-sm no-underline ${f === fold ? "bg-cool-soft text-ink" : "text-muted hover:text-ink"}`}>
                {f === undefined ? "All folds" : `Fold ${f}`}
              </a>
            ))}
          </nav>
        </div>
        {p.items.length === 0 ? <div className="mt-4"><Empty>No sample matches this filter.</Empty></div> : (
          <div className="panels mt-4 overflow-x-auto">
            <table className="w-full min-w-[52rem] text-sm">
              <caption className="sr-only">Predictions{outcome ? `: ${OUTCOME_WORD[outcome]}s` : ""}</caption>
              <thead className="text-left text-muted">
                <tr className="border-b border-rule">{["Sample", "Fold", "Ground truth", "Prediction", "Anomaly score", "Threshold", "Result", ""].map((h, i) => <th key={i} scope="col" className={`px-4 py-2.5 font-medium ${i >= 4 && i <= 5 ? "text-right" : ""}`}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {p.items.map((x) => (
                  <tr key={rowOf(x)} className={`border-b border-rule last:border-b-0 ${rowOf(x) === sample ? "bg-paper-3" : ""}`}>
                    <td className="measured px-4 py-2.5">{x.sample_id}</td>
                    <td className="measured px-4 py-2.5">{x.fold}</td>
                    <td className="px-4 py-2.5">{x.ground_truth ? "Anomalous" : "Normal"}</td>
                    <td className="px-4 py-2.5">{x.prediction ? "Anomaly" : "Normal"}</td>
                    <td className="measured px-4 py-2.5 text-right">{num(x.score, 4)}</td>
                    <td className="measured px-4 py-2.5 text-right">{num(x.threshold, 4)}</td>
                    <td className="px-4 py-2.5"><StatusChip level={x.correct ? "ok" : "critical"}>{x.correct ? "Correct" : "Incorrect"} · {x.outcome}</StatusChip></td>
                    <td className="px-4 py-2.5 text-right"><a href={href({ ...keep, page: String(page), sample: rowOf(x) }) + "#detail"}>Details</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="mt-3 flex items-center gap-4 text-sm">
          <span className="text-muted">Page <span className="measured">{page + 1}</span> of <span className="measured">{pages}</span> · <span className="measured">{int(p.total)}</span> samples</span>
          {page > 0 && <a href={href({ ...keep, page: String(page - 1) })}>Previous</a>}
          {page + 1 < pages && <a href={href({ ...keep, page: String(page + 1) })}>Next</a>}
        </div>
      </Section>
      {detail && (
        <Section title={`Sample ${found?.sample_id ?? sample}`} id="detail">
          {detail.ok ? (
            <Facts rows={[
              ["Ground truth", detail.data.ground_truth ? "Anomalous" : "Normal"],
              ["Prediction", detail.data.prediction ? "Anomaly" : "Normal"],
              ["Score vs threshold", <span key="s" className="measured">{num(detail.data.score, 4)} {detail.data.score > detail.data.threshold ? ">" : "≤"} {num(detail.data.threshold, 4)}</span>],
              ["Outcome", `${OUTCOME_WORD[detail.data.outcome]} (${detail.data.correct ? "correct" : "incorrect"})`],
              ["Fold", String(detail.data.fold)],
              ...Object.entries(detail.data.details ?? {}).map(([k, v]) => [k, <span key={k} className="measured">{typeof v === "object" ? JSON.stringify(v) : String(v)}</span>] as [string, React.ReactNode]),
            ]} />
          ) : isNotConnected(detail.error) ? <Empty>The backend does not provide details for this sample.</Empty> : <ErrorState error={detail.error} what="the sample" />}
        </Section>
      )}
    </>
  );
}

function RunHistory({ runs }: { runs: ValidationRun[] }) {
  if (!runs.length) return <div className="mt-8"><Empty>No evaluation runs recorded.</Empty></div>;
  const sorted = [...runs].sort((a, b) => b.created_utc.localeCompare(a.created_utc));
  return (
    <Section title="Evaluation runs" note="Runs are started from the backend; this page only reads them.">
      <div className="panels overflow-x-auto">
        <table className="w-full min-w-[60rem] text-sm">
          <caption className="sr-only">Evaluation run history</caption>
          <thead className="text-left text-muted">
            <tr className="border-b border-rule">{["Created, UTC", "Run", "Dataset", "Model", "Protocol", "Status", "Results", ""].map((h, i) => <th key={i} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.run_id} className="border-b border-rule last:border-b-0">
                <td className="measured px-4 py-2.5 whitespace-nowrap">{dateTime(r.created_utc)}</td>
                <td className="measured px-4 py-2.5">{r.run_id}</td>
                <td className="px-4 py-2.5">{r.dataset_label ?? r.dataset}</td>
                <td className="px-4 py-2.5">{r.model}</td>
                <td className="px-4 py-2.5">{r.protocol.name}{r.protocol.n_folds !== null && <span className="measured text-xs text-muted"> ({r.protocol.n_folds} folds)</span>}</td>
                <td className="px-4 py-2.5"><RunStatusChip status={r.status} />{r.error && <span className="block text-xs text-muted">{r.error}</span>}</td>
                <td className="px-4 py-2.5">{r.results_available ? "Available" : <span className="text-muted">Not available</span>}</td>
                <td className="px-4 py-2.5 text-right">{r.results_available && <a href={`/app/evaluation?tab=validation&section=Overview&run=${encodeURIComponent(r.key ?? r.run_id)}`}>Open</a>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
