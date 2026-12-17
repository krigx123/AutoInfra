import { Callout, Section } from "@/components/app/Page";
import { DotChart } from "@/components/charts/DotChart";
import { ErrorState } from "@/components/Notice";
import { api } from "@/lib/api";
import { AE, DATASETS, MODELS, type Aggregate, type RunRow } from "@/lib/benchmark";
import { num } from "@/lib/format";
import { SCENARIOS, type GenResults } from "@/lib/generalization";

const median = (v: number[]) => {
  const s = [...v].sort((a, b) => a - b);
  return s.length ? (s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : null;
};
const labelNote = (k: string) => (k === "real" ? "real fault labels" : "proxy labels");

function Explain({ what, conclusion, meaning }: { what: React.ReactNode; conclusion: React.ReactNode; meaning: React.ReactNode }) {
  return (
    <div className="mt-6 grid gap-3 md:grid-cols-3">
      <div className="panel p-4"><p className="text-xs uppercase tracking-wide text-muted">What is tested</p><p className="mt-1.5 text-sm text-ink-2">{what}</p></div>
      <div className="panel border-cool/50 p-4"><p className="text-xs uppercase tracking-wide text-muted">Main conclusion</p><p className="mt-1.5 text-sm text-ink">{conclusion}</p></div>
      <div className="panel p-4"><p className="text-xs uppercase tracking-wide text-muted">What it means</p><p className="mt-1.5 text-sm text-ink-2">{meaning}</p></div>
    </div>
  );
}

const OFFLINE = (
  <Callout level="info" title="Offline evaluation, not live telemetry">
    These results come from public benchmark datasets scored offline. They are never mixed into the machine or alert figures.
  </Callout>
);

/** Generalisation: how the IMS Test 2 detector carries over to other datasets, in four scenarios. */
export async function GeneralisationSummary() {
  const r = await api<GenResults>("/datasets/results", { revalidate: 60 });
  if (!r.ok) return <div className="mt-8"><ErrorState error={r.error} what="generalisation results" /></div>;
  const fams = r.data.summary.families;
  const ids = Object.keys(fams);
  // Retraining is stochastic: use its mean over seeds where the run has it, as the reports do.
  const auc = (id: string, s: string) => {
    const sc = fams[id].scenarios[s];
    return (s === "S4_retrained" ? sc?.seed_mean?.roc_auc : undefined) ?? sc?.metrics.roc_auc ?? null;
  };
  const SEQ = ["fill-seq-1", "fill-seq-2", "fill-seq-3", "fill-seq-4"];
  const med = (s: string) => median(ids.map((id) => auc(id, s)).filter((v): v is number => v !== null));
  const [m1, m2, , m4] = SCENARIOS.map(([s]) => med(s));
  const weak = ids.filter((id) => Math.max(...SCENARIOS.map(([s]) => auc(id, s) ?? 0)) < 0.6);
  const shapes = ["circle", "square", "diamond", "triangle"] as const;
  return (
    <>
      {OFFLINE}
      <Explain
        what={<>The production detector was trained on IMS Test 2 only. Can it spot faults on {ids.length} other bearing recordings, first with no target data, then with progressively more?</>}
        conclusion={<>With no target data the median ROC-AUC is {num(m1, 2)}. Fitting only the input scaling on target data lifts it to {num(m2, 2)}; full retraining gives {num(m4, 2)}.{weak.length ? <> {weak.map((w) => fams[w].label).join(", ")} stays near chance in every scenario.</> : null}</>}
        meaning="The model does not transfer as-is: a new machine needs at least a short healthy recording to calibrate on. With that, most datasets are detected well."
      />
      <Section title="Detection quality by dataset and scenario">
        <figure className="panel px-3 pt-4 pb-4 sm:px-5">
          <DotChart
            title="ROC-AUC of the anomaly detector on each dataset in four transfer scenarios"
            xLabel="ROC-AUC (0.5 = chance, 1.0 = perfect separation)"
            reference={{ at: 0.5, label: "chance" }}
            rows={ids.map((id) => ({ label: fams[id].label, note: labelNote(fams[id].label_kind) }))}
            series={SCENARIOS.map(([s, label], i) => ({ id: s, label, className: SEQ[i], shape: shapes[i], values: ids.map((id) => auc(id, s)) }))}
          />
          <figcaption className="mt-2 text-xs text-muted">Each mark is one scenario on one dataset; marks further right separate faulty from healthy snapshots better. Retrained values are the mean over seeds {r.data.run.seeds.join(", ")}. Proxy-label datasets score end-of-life against early-life snapshots, so they are not directly comparable with real-label ones.</figcaption>
        </figure>
      </Section>
    </>
  );
}

/** Model comparison: the AutoInfra autoencoder against six other detectors on identical splits. */
export async function ComparisonSummary() {
  const runs = await api<{ runs: RunRow[] }>("/validation/runs");
  if (!runs.ok) return <div className="mt-8"><ErrorState error={runs.error} what="benchmark runs" /></div>;
  const done = runs.data.runs.filter((x) => x.status === "completed");
  const run = done.find((x) => x.run_id === "benchmark_v1") ?? done[0];
  if (!run) return <div className="panel mt-8 p-6 text-sm text-muted">No completed benchmark run yet. Start one under Detailed results.</div>;
  const agg = await api<Aggregate>(`/validation/runs/${encodeURIComponent(run.run_id)}/aggregate`);
  if (!agg.ok) return <div className="mt-8"><ErrorState error={agg.error} what="benchmark results" /></div>;
  const rows = agg.data.results;
  const datasets = Object.keys(DATASETS).filter((d) => rows.some((x) => x.dataset === d));
  const models = Object.keys(MODELS).filter((m) => rows.some((x) => x.model === m));
  const val = (d: string, m: string) => rows.find((x) => x.dataset === d && x.model === m)?.metrics.roc_auc?.mean ?? null;
  const bestOf = (d: string) => {
    const v = models.map((m) => [m, val(d, m)] as const).filter((x): x is readonly [string, number] => x[1] !== null).sort((a, b) => b[1] - a[1]);
    return v[0];
  };
  const aeBest = datasets.filter((d) => bestOf(d)?.[0] === AE).length;
  const aeClose = datasets.filter((d) => { const b = bestOf(d); const a = val(d, AE); return b && a !== null && b[1] - a <= 0.02; }).length;
  const others = models.filter((m) => m !== AE);
  return (
    <>
      {OFFLINE}
      <Explain
        what={<>Seven anomaly detectors, including the AutoInfra autoencoder, trained and tested on the same cross-validation splits of {datasets.length} bearing datasets (run <span className="measured">{run.run_id}</span>).</>}
        conclusion={<>The AutoInfra autoencoder is the best model on {aeBest} of {datasets.length} datasets and within 0.02 ROC-AUC of the best on {aeClose}. No single model wins everywhere.</>}
        meaning={<>The production autoencoder is very small (77 parameters). It is within 0.02 of the best on {aeClose} of {datasets.length} datasets but is not the top model; the full comparison is published so that choice can be checked.</>}
      />
      <Section title="Detection quality of each model, by dataset">
        <figure className="panel px-3 pt-4 pb-4 sm:px-5">
          <DotChart
            title="Mean ROC-AUC over folds of seven anomaly detectors on each dataset"
            xLabel="ROC-AUC, mean over folds (0.5 = chance, 1.0 = perfect)"
            reference={{ at: 0.5, label: "chance" }}
            rows={datasets.map((d) => ({ label: DATASETS[d], note: labelNote(rows.find((x) => x.dataset === d)?.label_kind ?? "proxy") }))}
            rowEnd={datasets.map((d) => { const b = bestOf(d); return b ? `best: ${MODELS[b[0]]}` : undefined; })}
            series={[
              ...others.map((m) => ({ id: m, label: MODELS[m], group: `Other detectors (${others.map((o) => MODELS[o]).join(", ")})`, className: "fill-muted", shape: "diamond" as const, values: datasets.map((d) => val(d, m)) })),
              { id: AE, label: MODELS[AE], className: "fill-cool", emphasis: true, values: datasets.map((d) => val(d, AE)) },
            ]}
          />
          <figcaption className="mt-2 text-xs text-muted">Blue circles are the AutoInfra autoencoder; grey diamonds are the six other detectors (hover a mark for its model and value). The best model on each dataset is named on the right. Models are compared only within a dataset, because each dataset has its own split and labels.</figcaption>
        </figure>
      </Section>
    </>
  );
}
