import type { Metadata } from "next";
import { requirePermission } from "@/lib/auth";
import { Callout, Facts, PageHeader, Section, Segmented, Stats } from "@/components/app/Page";
import { AutoRefresh, StartRunForm } from "@/components/benchmark/RunControls";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, one } from "@/lib/api";
import {
  AE, DATASETS, MODELS, SPLIT_TEXT, TABLE_METRICS, kindOf,
  type Agg, type AggRow, type Aggregate, type FoldRow, type Outcome, type Predictions, type RunDetail, type RunRow, type Scenarios,
} from "@/lib/benchmark";
import { dateTime, int, num, sig } from "@/lib/format";

export const metadata: Metadata = { title: "Model benchmark" };
export const dynamic = "force-dynamic";

const OUTCOMES: Outcome[] = ["FP", "FN", "TP", "TN"];
const OUTCOME_TEXT: Record<Outcome, string> = { FP: "false alarms", FN: "missed anomalies", TP: "detected anomalies", TN: "correctly normal" };
const dec = (v: number | null | undefined, d = 3) => (v === null || v === undefined ? "undefined" : num(v, d));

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

export default async function BenchmarkPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("evaluation:read");
  const sp = await searchParams;
  const header = (
    <PageHeader title="Model benchmark">
      How we know the anomaly scores and predictions are right: leakage-safe cross-validation on seven bearing datasets, every
      test prediction kept, and the AutoInfra autoencoder compared with six established detectors on identical splits.
    </PageHeader>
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
  const runPicker = (
    <div className="mt-6 flex flex-wrap items-center gap-3 text-sm">
      <span className="text-muted">Run</span>
      <Segmented label="Run" options={all.map((r) => r.run_id)} value={runId} href={(v) => `/app/benchmark?run=${encodeURIComponent(v)}`} />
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
  const outcome = (OUTCOMES as string[]).includes(one(sp.outcome) ?? "") ? (one(sp.outcome) as Outcome) : "FP";
  const page = Math.max(0, Number(one(sp.page) ?? 0) || 0);
  const LIMIT = 25;
  const href = (p: Record<string, string>) => `/app/benchmark?${new URLSearchParams({ run: runId, dataset: ds, model, outcome, ...p })}`;
  const q = (p: Record<string, string | number>) => new URLSearchParams(Object.entries(p).map(([k, v]) => [k, String(v)])).toString();

  const [agg, folds, preds, scen] = await Promise.all([
    api<Aggregate>(`/validation/runs/${encodeURIComponent(runId)}/aggregate?${q({ dataset: ds })}`),
    api<{ folds: FoldRow[] }>(`/validation/runs/${encodeURIComponent(runId)}/folds?${q({ dataset: ds, model })}`),
    api<Predictions>(`/validation/runs/${encodeURIComponent(runId)}/predictions?${q({ dataset: ds, model, seed: man.config.seeds[0], outcome, limit: LIMIT, offset: page * LIMIT })}`),
    api<Scenarios>("/validation/scenarios"),
  ]);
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
      <p className="mt-3 text-sm text-muted">
        Run <span className="measured">{runId}</span> ({man.kind.replace("_", " ")}) finished <span className="measured">{man.finished_utc ? dateTime(man.finished_utc) : "n/a"}</span> UTC at commit <span className="measured">{man.git_commit.slice(0, 7)}</span>.
        Seeds <span className="measured">{man.config.seeds.join(", ")}</span>. {man.threshold.description}, chosen on validation data only.
        Production model files unchanged by the run: <span className="measured">{man.protected_artifacts_unchanged ? "yes" : "NO"}</span>.
      </p>

      <div className="mt-6"><Segmented label="Dataset" options={datasets} value={ds} href={(v) => href({ dataset: v, page: "0" })} /></div>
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
                      <a href={href({ model: r.model, page: "0" })} className="text-ink">{MODELS[r.model] ?? r.model}</a>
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

      {sel && (
        <Stats items={[
          { label: "Detected anomalies (TP)", value: int(sel.pooled_confusion.tp), note: `${MODELS[sel.model]}, all folds, seed ${sel.pooled_confusion.seed}` },
          { label: "Missed anomalies (FN)", value: int(sel.pooled_confusion.fn) },
          { label: "False alarms (FP)", value: int(sel.pooled_confusion.fp) },
          { label: "Correctly normal (TN)", value: int(sel.pooled_confusion.tn) },
        ]} />
      )}

      <Section title={`Folds: ${MODELS[model] ?? model}`} note="One row per fold and seed. Undefined values are shown as such, never as 0.">
        {!folds.ok ? <ErrorState error={folds.error} what="fold results" /> : (
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[64rem] text-sm">
              <caption className="sr-only">Fold results</caption>
              <thead className="text-left text-muted">
                <tr className="border-b border-rule">
                  {["Fold", "Seed", "Train / val / scored", "Anomalous / normal", "Threshold", "TP", "FP", "FN", "TN", "Precision", "Recall", "F1", "FPR", "ROC-AUC"].map((h, i) => (
                    <th key={h} scope="col" className={`px-3 py-2.5 font-medium ${i > 1 ? "text-right" : ""}`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {folds.data.folds.map((f) => (
                  <tr key={`${f.fold_id}-${f.seed}`} className="border-b border-rule last:border-b-0">
                    <th scope="row" className="measured px-3 py-2.5 text-left font-normal text-ink">{f.fold_id}</th>
                    <td className="measured px-3 py-2.5">{f.seed}</td>
                    {f.status === "skipped" ? <td colSpan={12} className="px-3 py-2.5 text-muted">Skipped: {f.skip_reason}</td> : (
                      <>
                        <td className="measured px-3 py-2.5 text-right">{int(f.n_train)} / {int(f.n_val)} / {int(f.n_scored)}</td>
                        <td className="measured px-3 py-2.5 text-right">{int(f.n_pos)} / {int(f.n_neg)}</td>
                        <td className="measured px-3 py-2.5 text-right">{sig(f.threshold, 4)}</td>
                        {(["tp", "fp", "fn", "tn"] as const).map((k) => <td key={k} className="measured px-3 py-2.5 text-right">{int(f[k])}</td>)}
                        {(["precision", "recall", "f1", "fpr", "roc_auc"] as const).map((k) => (
                          <td key={k} className="measured px-3 py-2.5 text-right" title={f.undefined_metrics?.[k] ?? undefined}>{dec(f[k])}</td>
                        ))}
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {folds.ok && folds.data.folds.some((f) => Object.keys(f.undefined_metrics ?? {}).length) && (
          <ul className="mt-2 text-xs text-muted">
            {folds.data.folds.filter((f) => Object.keys(f.undefined_metrics ?? {}).length).map((f) => (
              <li key={`u-${f.fold_id}-${f.seed}`}>{f.fold_id} seed {f.seed}: {Object.entries(f.undefined_metrics).map(([k, v]) => `${k} undefined (${v})`).join("; ")}</li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Individual predictions" note={`${MODELS[model] ?? model}, seed ${man.config.seeds[0]}. Every scored test sample is stored.`}>
        <div className="mb-3 flex flex-wrap gap-2">
          {OUTCOMES.map((o) => (
            <a key={o} href={href({ outcome: o, page: "0" })} aria-current={o === outcome ? "true" : undefined}
              className={`btn ${o === outcome ? "btn-primary" : ""}`}>
              {o} · {OUTCOME_TEXT[o]}{sel ? ` (${int(sel.pooled_confusion[o.toLowerCase() as "tp" | "fp" | "fn" | "tn"])})` : ""}
            </a>
          ))}
        </div>
        {!preds.ok ? <ErrorState error={preds.error} what="prediction records" /> : preds.data.items.length === 0 ? (
          <p className="panel p-5 text-sm text-muted">No {OUTCOME_TEXT[outcome]} for this model on this dataset.</p>
        ) : (
          <>
            <div className="panels overflow-x-auto">
              <table className="w-full min-w-[52rem] text-sm">
                <caption className="sr-only">Prediction records</caption>
                <thead className="text-left text-muted">
                  <tr className="border-b border-rule">
                    {["Sample", "Fold", "Truth", "Predicted", "Score", "Threshold", "Score ÷ threshold", "Result"].map((h, i) => (
                      <th key={h} scope="col" className={`px-3 py-2.5 font-medium ${i > 1 && i < 7 ? "text-right" : ""}`}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preds.data.items.map((p) => (
                    <tr key={`${p.fold_id}-${p.sample_id}`} className="border-b border-rule last:border-b-0">
                      <th scope="row" className="measured px-3 py-2 text-left font-normal text-ink">{p.sample_id}{p.fault_type && p.fault_type !== "nan" ? <span className="text-muted"> · {p.fault_type}</span> : null}</th>
                      <td className="measured px-3 py-2">{p.fold_id}</td>
                      <td className="px-3 py-2 text-right">{p.label ? "anomalous" : "normal"}</td>
                      <td className="px-3 py-2 text-right">{p.predicted ? "anomalous" : "normal"}</td>
                      <td className="measured px-3 py-2 text-right">{sig(p.score, 4)}</td>
                      <td className="measured px-3 py-2 text-right">{sig(p.threshold, 4)}</td>
                      <td className="measured px-3 py-2 text-right">{p.threshold > 0 ? num(p.score / p.threshold, 2) : "n/a"}</td>
                      <td className="px-3 py-2"><StatusChip level={p.correct ? "ok" : "critical"}>{p.correct ? "correct" : "wrong"}</StatusChip></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex items-center gap-3 text-sm">
              <span className="text-muted">{int(preds.data.offset + 1)}–{int(preds.data.offset + preds.data.items.length)} of {int(preds.data.total)}</span>
              {page > 0 && <a className="btn" href={href({ page: String(page - 1) })}>Previous</a>}
              {preds.data.offset + preds.data.items.length < preds.data.total && <a className="btn" href={href({ page: String(page + 1) })}>Next</a>}
            </div>
          </>
        )}
      </Section>

      {scen.ok && (() => {
        const fam = scen.data.families.find((f) => f.family === ds);
        if (!fam) return null;
        return (
          <Section title="Generalization scenarios (S1–S4)" note={`Saved generalization run ${scen.data.version}; production model trained on IMS Test 2.`}>
            <div className="panels overflow-x-auto">
              <table className="w-full min-w-[48rem] text-sm">
                <caption className="sr-only">Scenario comparison</caption>
                <thead className="text-left text-muted">
                  <tr className="border-b border-rule">
                    {["Scenario", "What it tests", "F1", "FPR", "ROC-AUC", "PR-AUC"].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i > 1 ? "text-right" : ""}`}>{h}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(fam.scenarios).map(([id, s]) => {
                    const d = scen.data.scenario_definitions[id];
                    return (
                      <tr key={id} className="border-b border-rule last:border-b-0">
                        <th scope="row" className="px-4 py-3 text-left font-normal text-ink">{d?.title ?? id}<span className="block text-xs text-muted">{id}{d && !d.is_transfer ? " · not transfer" : ""}</span></th>
                        <td className="max-w-[28rem] px-4 py-3 text-xs text-ink-2">{d?.tests}</td>
                        {(["f1", "fpr", "roc_auc", "pr_auc"] as const).map((k) => <td key={k} className="measured px-4 py-3 text-right">{meanStd(s.metrics[k], s.n_units)}</td>)}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {fam.note && <p className="mt-2 text-sm text-ink-2">{fam.note}</p>}
          </Section>
        );
      })()}

      <div className="mt-10 grid gap-6 lg:grid-cols-2">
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

      {startForm}
    </>
  );
}
