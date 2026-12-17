import { requirePermission } from "@/lib/auth";
import Link from "next/link";
import { Callout, Facts, ViewHeader, Section, Segmented, TechnicalDetails } from "@/components/app/Page";
import { evalKey } from "@/lib/validation";
import { AutoRefresh, StartRunForm } from "@/components/benchmark/RunControls";
import { ErrorState } from "@/components/Notice";
import { api, one } from "@/lib/api";
import {
  AE, DATASETS, MODELS, SPLIT_TEXT, TABLE_METRICS, kindOf,
  type Agg, type AggRow, type Aggregate, type RunDetail, type RunRow,
} from "@/lib/benchmark";
import { dateTime, num } from "@/lib/format";



function meanStd(a: Agg | undefined, nFolds: number) {
  if (!a || a.mean === null) return <span className="text-muted">undefined</span>;
  return (
    <>
      {num(a.mean, 3)}
      {a.std !== null && <span className="text-muted"> ± {num(a.std, 3)}</span>}
      {a.n_defined < nFolds && <span className="block text-xs text-muted">{a.n_defined} of {nFolds} folds</span>}
    </>
  );
}

/** The best mean among the models for one metric (lower is better for FPR). */
function best(rows: AggRow[], key: (typeof TABLE_METRICS)[number][0], higher: boolean): number | null {
  const v = rows.map((r) => r.metrics[key]?.mean).filter((x): x is number => x !== null && x !== undefined);
  return v.length ? (higher ? Math.max(...v) : Math.min(...v)) : null;
}

export async function BenchmarkView({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  const me = await requirePermission("evaluation:read");
  const header = (
    <ViewHeader title="Model comparison">
      The AutoInfra autoencoder and six established detectors, trained and tested on exactly the same splits of each dataset. Pick a dataset to compare them.
    </ViewHeader>
  );
  const runs = await api<{ runs: RunRow[] }>("/validation/runs");
  if (!runs.ok) return <>{header}<div className="mt-8"><ErrorState error={runs.error} what="validation runs" /></div></>;
  const all = runs.data.runs;
  const completed = all.filter((r) => r.status === "completed");
  const runId = one(sp.run) ?? (completed.find((r) => r.run_id === "benchmark_v1") ?? completed[0] ?? all[0])?.run_id;
  const canStart = me.permissions.includes("model:score");
  const startForm = (
    <Section title="Run your own benchmark" note="Results appear in the run list; nothing existing is overwritten.">
      <StartRunForm canStart={canStart} />
    </Section>
  );
  if (!runId) {
    return <>{header}<Callout level="info" title="No validation run yet">Start one below, or run <code>python -m ml.validation.engine --kind benchmark --run-id benchmark_v1 --workers 4</code>.</Callout>{startForm}</>;
  }
  const runPicker = all.length < 2 ? null : (
    <div className="mt-6 flex flex-wrap items-center gap-3 text-sm">
      <span className="text-muted">Run</span>
      <Segmented label="Run" options={all.map((r) => r.run_id)} value={runId} href={(v) => `/app/evaluation?tab=comparison&run=${encodeURIComponent(v)}`} />
    </div>
  );

  const detail = await api<RunDetail>(`/validation/runs/${encodeURIComponent(runId)}`);
  if (!detail.ok) return <>{header}{runPicker}<div className="mt-8"><ErrorState error={detail.error} what={`run ${runId}`} /></div>{startForm}</>;
  const st = detail.data.status;
  if (st.status !== "completed") {
    const p = st.progress;
    return (
      <>
        {header}{runPicker}
        {(st.status === "queued" || st.status === "running") && !st.note && <AutoRefresh />}
        <Callout level={st.status === "failed" ? "critical" : "info"} title={`Run ${runId} is ${st.status}`}>
          {p && p.total ? <>Progress: <span className="measured">{p.done} of {p.total}</span> fold × model × seed results{st.current ? <>, now on <span className="measured">{st.current}</span></> : null}. This page refreshes by itself.</> : null}
          {st.error && <p className="mt-1">Error: {st.error}</p>}
          {st.note && <p className="mt-1">{st.note}</p>}
        </Callout>
        {startForm}
      </>
    );
  }

  const man = detail.data.manifest!;
  const datasets = man.config.datasets;
  const ds = datasets.includes(one(sp.dataset) ?? "") ? (one(sp.dataset) as string) : datasets[0];
  const models = man.config.models;
  const model = models.includes(one(sp.model) ?? "") ? (one(sp.model) as string) : models.includes(AE) ? AE : models[0];
  const href = (p: Record<string, string>) => `/app/evaluation?tab=comparison&${new URLSearchParams({ run: runId, dataset: ds, model, ...p })}`;
  const q = (p: Record<string, string | number>) => new URLSearchParams(Object.entries(p).map(([k, v]) => [k, String(v)])).toString();

  const agg = await api<Aggregate>(`/validation/runs/${encodeURIComponent(runId)}/aggregate?${q({ dataset: ds })}`);
  const rows = agg.ok ? [...agg.data.results].sort((a, b) => Object.keys(MODELS).indexOf(a.model) - Object.keys(MODELS).indexOf(b.model)) : [];
  const ae = rows.find((r) => r.model === AE);
  const sel = rows.find((r) => r.model === model);
  const bestAuc = best(rows, "roc_auc", true);
  const rankOf = (key: (typeof TABLE_METRICS)[number][0]) => {
    if (!ae || ae.metrics[key].mean === null) return null;
    return 1 + rows.filter((r) => (r.metrics[key].mean ?? -Infinity) > (ae.metrics[key].mean as number)).length;
  };
  const labelKind = rows[0]?.label_kind;

  return (
    <>
      {header}
      {runPicker}

      <div className="mt-6"><Segmented label="Dataset" options={datasets} value={ds} href={(v) => href({ dataset: v })} /></div>
      <Callout level={labelKind === "real" ? "info" : "advisory"} title={`${DATASETS[ds] ?? ds}: ${labelKind === "real" ? "real fault labels" : "proxy labels"}`}>
        <p>{SPLIT_TEXT[kindOf(ds)]}</p>
        {labelKind !== "real" && <p className="mt-1">Anomalous = end-of-life snapshots of a failed bearing; normal = healthy bearings or early life. Scores are anomaly-detection results on that stated proxy, not failure prediction.</p>}
      </Callout>
      {bestAuc !== null && bestAuc < 0.75 && (
        <Callout level="critical" title="No model separates the classes well on this dataset">
          Best mean ROC-AUC is {num(bestAuc, 3)}. Rankings here carry no practical meaning.
        </Callout>
      )}

      <Section title="Models compared" note="Mean ± standard deviation over folds (seeds averaged inside each fold). Bold = best mean (ties at the shown precision included).">
        {!agg.ok ? <ErrorState error={agg.error} what="aggregate results" /> : (
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[60rem] text-sm">
              <caption className="sr-only">Benchmark results on {DATASETS[ds] ?? ds}</caption>
              <thead className="text-left text-muted">
                <tr className="border-b border-rule">
                  <th scope="col" className="px-4 py-2.5 font-medium">Model</th>
                  {TABLE_METRICS.map(([, l]) => <th key={l} scope="col" className="px-4 py-2.5 text-right font-medium">{l}</th>)}
                  <th scope="col" className="px-4 py-2.5 text-right font-medium">Train (s)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.model} className={`border-b border-rule last:border-b-0 ${r.model === model ? "bg-paper-3" : ""}`}>
                    <th scope="row" className="px-4 py-3 text-left font-normal">
                      <a href={href({ model: r.model })} className="text-ink">{MODELS[r.model] ?? r.model}</a>
                      {r.model === AE && <span className="block text-xs text-muted">AutoInfra (production architecture, retrained per fold)</span>}
                    </th>
                    {TABLE_METRICS.map(([k, , hi]) => {
                      const b = best(rows, k, hi);
                      const isBest = b !== null && r.metrics[k].mean !== null && Math.abs((r.metrics[k].mean as number) - b) < 5e-4;
                      return <td key={k} className={`measured px-4 py-3 text-right ${isBest ? "font-semibold text-ink" : ""}`}>{meanStd(r.metrics[k], r.n_folds)}</td>;
                    })}
                    <td className="measured px-4 py-3 text-right">{num(r.train_time_s.mean, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {ae && (
          <p className="mt-2 text-sm text-ink-2">
            AutoInfra rank among {rows.length} models (1 = best mean): ROC-AUC {rankOf("roc_auc") ?? "n/a"}, PR-AUC {rankOf("pr_auc") ?? "n/a"}, F1 {rankOf("f1") ?? "n/a"}.
            {" "}{rows[0]?.n_folds ?? 0} folds; with this few folds a difference in means is not a proven superiority.
          </p>
        )}
        {sel && sel.caveats.length > 0 && <p className="mt-1 text-xs text-muted">Caveats for {MODELS[sel.model]}: {sel.caveats.join("; ")}.</p>}
      </Section>

      <div className="panel mt-6 flex flex-wrap items-center justify-between gap-3 p-5 text-sm">
        <p className="text-ink-2">Each cross-validation fold and every individual prediction of {MODELS[model] ?? model} on {DATASETS[ds] ?? ds}.</p>
        <Link className="btn" href={`/app/evaluation?tab=validation&section=Cross-validation&run=${encodeURIComponent(evalKey(runId, ds, model))}`}>Open in Validation</Link>
      </div>

      <TechnicalDetails title="Run details, method and source files">
      <p className="text-sm text-muted">
        Run <span className="measured">{runId}</span> ({man.kind.replace("_", " ")}) finished <span className="measured">{man.finished_utc ? dateTime(man.finished_utc) : "n/a"}</span> UTC at commit <span className="measured">{man.git_commit.slice(0, 7)}</span>.
        Seeds <span className="measured">{man.config.seeds.join(", ")}</span>. {man.threshold.description}, chosen on validation data only.
        Production model files unchanged by the run: <span className="measured">{man.protected_artifacts_unchanged ? "yes" : "NO"}</span>.
      </p>
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="leak">
          <h2 id="leak" className="mb-3 text-lg">Why the numbers can be trusted</h2>
          <Facts rows={[
            ["Splits", "Fixed per fold before any model is trained; every model uses the same folds (checked by a hash per fold)."],
            ["Scaling", "Fitted on training data only."],
            ["Threshold", "Chosen from validation scores only."],
            ["Test labels", "Used once, after thresholding, to score the result."],
            ["Reproducible", "Same seed, same result; the production-protocol fold reproduces the saved generalization run exactly."],
          ]} />
        </section>
        <section aria-labelledby="files">
          <h2 id="files" className="mb-3 text-lg">Source files</h2>
          <ul className="panel divide-y divide-rule text-sm">
            {["manifest.json", "aggregate.json", "fold_metrics.csv", `predictions/${ds}.csv.gz`, "splits.json"].map((f) => (
              <li key={f} className="measured p-3 text-ink-2">outputs/validation/runs/{runId}/{f}</li>
            ))}
            <li className="p-3 text-ink-2">Method: docs/validation/README.md</li>
          </ul>
        </section>
      </div>

      </TechnicalDetails>

      {startForm}
    </>
  );
}
