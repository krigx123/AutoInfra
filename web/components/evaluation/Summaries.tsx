import Link from "next/link";
import { DotChart } from "@/components/charts/DotChart";
import { ErrorState } from "@/components/Notice";
import { api, type Result } from "@/lib/api";
import { AE, DATASETS, MODELS, type Aggregate, type RunRow } from "@/lib/benchmark";
import { num } from "@/lib/format";
import { SCENARIOS, type GenResults } from "@/lib/generalization";

const median = (v: number[]) => {
  const s = [...v].sort((a, b) => a - b);
  return s.length ? (s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : null;
};
const labelNote = (k: string) => (k === "real" ? "real fault labels" : "proxy labels");

function Question({ n, title, answer, link, children }: { n: number; title: string; answer: React.ReactNode; link: { href: string; label: string }; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`q${n}`} className="mt-12 first:mt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id={`q${n}`} className="text-xl"><span className="measured mr-2 text-muted">{n}</span>{title}</h2>
        <Link href={link.href} className="text-sm">{link.label} →</Link>
      </div>
      <p className="mt-2 max-w-3xl text-ink">{answer}</p>
      <div className="mt-4">{children}</div>
    </section>
  );
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : `${Math.round(v * 100)}%`);

/**
 * The Model Evaluation landing page: three questions an evaluator asks, each answered in one
 * sentence from the saved results, with one figure and a link to the tab that holds the detail.
 * Nothing is recomputed beyond picking and averaging what the API returns.
 */
export async function EvaluationSummary() {
  const [gen, runs] = await Promise.all([
    api<GenResults>("/datasets/results", { revalidate: 60 }),
    api<{ runs: RunRow[] }>("/validation/runs"),
  ]);
  const done = runs.ok ? runs.data.runs.filter((x) => x.status === "completed") : [];
  const run = done.find((x) => x.run_id === "benchmark_v1") ?? done[0];
  const agg = run ? await api<Aggregate>(`/validation/runs/${encodeURIComponent(run.run_id)}/aggregate`) : null;
  return (
    <>
      <HomeScore agg={agg} runId={run?.run_id} />
      <Transfer gen={gen} />
      <Comparison agg={agg} runsOk={runs} runId={run?.run_id} />
    </>
  );
}

function HomeScore({ agg, runId }: { agg: Result<Aggregate> | null; runId?: string }) {
  const link = { href: "/app/evaluation?tab=validation", label: "How it was tested" };
  const title = "Does it catch faults on the machine it was trained on?";
  const row = agg?.ok ? agg.data.results.find((x) => x.dataset === "ims_test2" && x.model === AE) : undefined;
  if (!agg || !agg.ok || !row) {
    return <Question n={1} title={title} answer="No saved cross-validation result for the production model yet." link={link}>{agg && !agg.ok ? <ErrorState error={agg.error} what="validation results" /> : null}</Question>;
  }
  const m = row.metrics;
  const fpr = m.fpr?.mean ?? null;
  return (
    <Question n={1} title={title} link={link}
      answer={<>On IMS Test 2 it flags {pct(m.recall?.mean)} of the failing bearing&apos;s end-of-life snapshots, but also {pct(fpr)} of healthy ones{fpr ? <> (about 1 in {Math.max(1, Math.round(1 / fpr))})</> : null}. So it rarely misses a fault, and each alert still needs a technician&apos;s check.</>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <BigStat label="Faults caught" value={pct(m.recall?.mean)} note="share of end-of-life snapshots flagged" tone="ok" />
        <BigStat label="False alarms" value={pct(fpr)} note="share of healthy snapshots flagged" tone="warn" />
        <BigStat label="Separation score" value={num(m.roc_auc?.mean, 2)} note="ROC-AUC: 0.5 is guessing, 1.0 is perfect" />
      </div>
      <p className="mt-2 text-xs text-muted">
        Mean over {row.n_folds} chronological folds of run <span className="measured">{runId}</span>. IMS Test 2 has proxy labels: &ldquo;faulty&rdquo; means the end of a bearing&apos;s life, not a confirmed fault.
      </p>
    </Question>
  );
}

function BigStat({ label, value, note, tone }: { label: string; value: string; note: string; tone?: "ok" | "warn" }) {
  const color = tone === "ok" ? "text-ok" : tone === "warn" ? "text-advisory" : "text-ink";
  return (
    <div className="panel p-5">
      <p className="text-sm text-ink-2">{label}</p>
      <p className={`measured mt-1 text-4xl ${color}`}>{value}</p>
      <p className="mt-1 text-xs text-muted">{note}</p>
    </div>
  );
}

/** Generalisation: how the IMS Test 2 detector carries over to other datasets, in four scenarios. */
function Transfer({ gen }: { gen: Result<GenResults> }) {
  const link = { href: "/app/evaluation?tab=generalisation", label: "Results per dataset" };
  const title = "Does it work on other machines?";
  if (!gen.ok) return <Question n={2} title={title} answer="The generalisation results could not be loaded." link={link}><ErrorState error={gen.error} what="generalisation results" /></Question>;
  const fams = gen.data.summary.families;
  const ids = Object.keys(fams);
  // Retraining is stochastic: use its mean over seeds where the run has it, as the reports do.
  const auc = (id: string, sc: string) => {
    const x = fams[id].scenarios[sc];
    return (sc === "S4_retrained" ? x?.seed_mean?.roc_auc : undefined) ?? x?.metrics.roc_auc ?? null;
  };
  const SEQ = ["fill-seq-1", "fill-seq-2", "fill-seq-3", "fill-seq-4"];
  const med = (sc: string) => median(ids.map((id) => auc(id, sc)).filter((v): v is number => v !== null));
  const [m1, m2, , m4] = SCENARIOS.map(([sc]) => med(sc));
  const weak = ids.filter((id) => Math.max(...SCENARIOS.map(([sc]) => auc(id, sc) ?? 0)) < 0.6);
  const shapes = ["circle", "square", "diamond", "triangle"] as const;
  return (
    <Question n={2} title={title} link={link}
      answer={<>Not straight away. Used unchanged on {ids.length} other bearing recordings, its median separation score is {num(m1, 2)}. Calibrating its input scaling on a short healthy recording of the new machine lifts that to {num(m2, 2)}, and full retraining to {num(m4, 2)}.{weak.length ? <> {weak.map((w) => fams[w].label).join(", ")} stays near guessing whatever is done.</> : null}</>}>
      <figure className="panel px-3 pt-4 pb-4 sm:px-5">
        <DotChart
          title="Separation score (ROC-AUC) of the detector on each dataset in four transfer scenarios"
          xLabel="Separation score, ROC-AUC (0.5 = guessing, 1.0 = perfect)"
          reference={{ at: 0.5, label: "guessing" }}
          rows={ids.map((id) => ({ label: fams[id].label, note: labelNote(fams[id].label_kind) }))}
          series={SCENARIOS.map(([sc, label], i) => ({ id: sc, label, className: SEQ[i], shape: shapes[i], values: ids.map((id) => auc(id, sc)) }))}
        />
        <figcaption className="mt-2 text-xs text-muted">One row per dataset, one mark per scenario; further right is better. Retrained values are the mean over seeds {gen.data.run.seeds.join(", ")}. Proxy-label datasets score end-of-life against early-life snapshots, so they are not directly comparable with real-label ones.</figcaption>
      </figure>
    </Question>
  );
}

/** Model comparison: the AutoInfra autoencoder against six other detectors on identical splits. */
function Comparison({ agg, runsOk, runId }: { agg: Result<Aggregate> | null; runsOk: Result<{ runs: RunRow[] }>; runId?: string }) {
  const link = { href: "/app/evaluation?tab=comparison", label: "Full comparison" };
  const title = "Is it the best model available?";
  if (!runsOk.ok) return <Question n={3} title={title} answer="The benchmark runs could not be loaded." link={link}><ErrorState error={runsOk.error} what="benchmark runs" /></Question>;
  if (!agg) return <Question n={3} title={title} answer="No completed benchmark run yet. Start one from the Model Comparison tab." link={link}>{null}</Question>;
  if (!agg.ok) return <Question n={3} title={title} answer="The benchmark results could not be loaded." link={link}><ErrorState error={agg.error} what="benchmark results" /></Question>;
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
    <Question n={3} title={title} link={link}
      answer={<>No. Against {others.length} other detectors on the same splits, the AutoInfra autoencoder is the best on {aeBest} of {datasets.length} datasets and within 0.02 of the best on {aeClose}. It is very small (77 parameters) and close to the best on most datasets, but no single model wins everywhere.</>}>
      <figure className="panel px-3 pt-4 pb-4 sm:px-5">
        <DotChart
          title="Mean separation score (ROC-AUC) over folds of seven detectors on each dataset"
          xLabel="Separation score, ROC-AUC, mean over folds (0.5 = guessing, 1.0 = perfect)"
          reference={{ at: 0.5, label: "guessing" }}
          rows={datasets.map((d) => ({ label: DATASETS[d], note: labelNote(rows.find((x) => x.dataset === d)?.label_kind ?? "proxy") }))}
          rowEnd={datasets.map((d) => { const b = bestOf(d); return b ? `best: ${MODELS[b[0]]}` : undefined; })}
          series={[
            ...others.map((m) => ({ id: m, label: MODELS[m], group: "Other detectors", className: "fill-muted", shape: "diamond" as const, values: datasets.map((d) => val(d, m)) })),
            { id: AE, label: MODELS[AE], className: "fill-cool", emphasis: true, values: datasets.map((d) => val(d, AE)) },
          ]}
        />
        <figcaption className="mt-2 text-xs text-muted">Blue circles: AutoInfra autoencoder. Grey diamonds: {others.map((o) => MODELS[o]).join(", ")} (hover a mark for its model and value). Models are compared only within a dataset, because each dataset has its own split and labels. Run <span className="measured">{runId}</span>.</figcaption>
      </figure>
    </Question>
  );
}
