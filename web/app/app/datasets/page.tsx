import type { Metadata } from "next";
import { requirePermission } from "@/lib/auth";
import { Callout, Facts, PageHeader, Section, Segmented, Stats } from "@/components/app/Page";
import { ErrorHistogram } from "@/components/charts/ErrorHistogram";
import { ErrorState } from "@/components/Notice";
import { api, one } from "@/lib/api";
import { SCENARIOS, type GenDatasets, type GenFamily, type GenResults, type GenScenario } from "@/lib/generalization";
import { dateTime, int, num } from "@/lib/format";

export const metadata: Metadata = { title: "Dataset generalization" };
export const dynamic = "force-dynamic";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : `${num(v * 100, 1)}%`);
const dec = (v: number | null | undefined, d = 3) => (v === null || v === undefined ? "n/a" : num(v, d));

function leadSummary(sc: GenScenario): string {
  const failed = sc.lead_times.filter((l) => l.role === "failed");
  if (!failed.length) return "not applicable";
  const hit = failed.filter((l) => l.lead_time_h !== null);
  const controls = sc.lead_times.filter((l) => l.role === "control");
  const falseAlarms = controls.filter((l) => l.false_persistent_alarm).length;
  const times = hit.map((l) => `${l.bearing_id} ${num(l.lead_time_h as number, 1)} h`).join(", ");
  return `${hit.length} of ${failed.length} failed runs alarmed${times ? ` (${times})` : ""}` + (controls.length ? `; ${falseAlarms} of ${controls.length} healthy controls with a false persistent alarm` : "");
}

function Facts2({ meta }: { meta?: Record<string, unknown> }) {
  if (!meta) return null;
  const show = (v: unknown) => (v === null || v === undefined ? <span className="text-muted">not stated by the source</span> : typeof v === "object" ? <span className="measured">{JSON.stringify(v)}</span> : <span className="measured">{String(v)}</span>);
  const keys: [string, string][] = [["source", "Source"], ["bearing_type", "Bearing"], ["sensor", "Sensor"], ["fs_hz", "Sampling rate (Hz)"], ["normal_fs_note", "Normal-baseline rate"], ["rpm", "Speed (rpm)"], ["load", "Load"], ["load_unit", "Load unit"], ["conditions", "Operating conditions"], ["unit", "Sample unit"], ["labels", "Ground truth"], ["failures", "Failures"], ["readme_files", "Files per readme"], ["files_found", "Files found"]];
  return <Facts rows={keys.filter(([k]) => k in meta).map(([k, l]) => [l, show(meta[k])])} />;
}

export default async function DatasetsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  await requirePermission("evaluation:read");
  const sp = await searchParams;
  const version = one(sp.version);
  const [r, d] = await Promise.all([
    api<GenResults>(`/datasets/results${version ? `?version=${encodeURIComponent(version)}` : ""}`, { revalidate: 60 }),
    api<GenDatasets>("/datasets", { revalidate: 60 }),
  ]);
  const header = (
    <PageHeader title="Dataset generalization">
      How the IMS Test 2 anomaly detector carries over to other bearing datasets. Each dataset is evaluated on its own; results are never pooled across datasets or into fleet figures.
    </PageHeader>
  );
  if (!r.ok) return <>{header}<div className="mt-8"><ErrorState error={r.error} what="generalization results" /></div></>;

  const fams = r.data.summary.families;
  const ids = Object.keys(fams);
  const fam = ids.includes(one(sp.dataset) ?? "") ? (one(sp.dataset) as string) : ids[0];
  const f: GenFamily = fams[fam];
  const scIds = SCENARIOS.map((s) => s[0]);
  const scenario = scIds.includes(one(sp.scenario) ?? "") ? (one(sp.scenario) as string) : "S4_retrained";
  const sc = f.scenarios[scenario];
  const run = r.data.run;
  const meta = d.ok ? d.data.datasets.find((x) => x.family === (fam === "ims_test3_readme" ? "ims_test3" : fam))?.metadata : undefined;
  const href = (p: Record<string, string>) => `/app/datasets?${new URLSearchParams({ ...(version ? { version } : {}), dataset: fam, scenario, ...p })}`;
  const thr = sc.thresholds?.length === 1 ? sc.thresholds[0] : undefined;

  return (
    <>
      {header}
      <div className="mt-6 flex flex-wrap items-end gap-4">
        <Segmented label="Dataset" options={ids} value={fam} href={(v) => href({ dataset: v })} />
      </div>
      <p className="mt-3 text-sm text-muted">
        Run <span className="measured">{run.version}</span> generated <span className="measured">{dateTime(run.generated_utc)}</span> UTC at commit <span className="measured">{run.git_commit.slice(0, 7)}</span>. Source model <span className="measured">{run.source_model.checkpoint}</span> (threshold <span className="measured">{num(run.source_model.threshold, 4)}</span>). Production artifacts unchanged by the run: <span className="measured">{run.protected_artifacts_unchanged ? "yes" : "NO"}</span>.
      </p>

      <Callout level={f.label_kind === "real" ? "info" : "advisory"} title={f.label_kind === "real" ? `${f.label}: real fault labels` : `${f.label}: proxy labels`}>
        {f.label_kind === "real"
          ? "Every window comes from a recording with a known seeded fault or from a normal recording. There is no degradation over time, so there is no lead time."
          : "The source gives only which bearing failed at the end of the run. Scored positives are the last snapshots of a failed run and negatives are healthy controls or early life, so these figures are anomaly-detection scores on a stated proxy, not failure prediction."}
      </Callout>

      <Section title="Transfer scenarios" note="Pooled over every evaluation unit of this dataset; each test row is scored once.">
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[56rem] text-sm">
            <caption className="sr-only">Metrics of {f.label} per scenario</caption>
            <thead className="text-left text-muted">
              <tr className="border-b border-rule">
                {["Scenario", "Precision", "Recall", "F1", "False-positive rate", "ROC-AUC", "PR-AUC", "Retrained F1 over seeds"].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {SCENARIOS.map(([id, label, desc]) => {
                const m = f.scenarios[id].metrics;
                const s = f.scenarios[id];
                return (
                  <tr key={id} className={`border-b border-rule last:border-b-0 ${id === scenario ? "bg-paper-3" : ""}`}>
                    <th scope="row" className="px-4 py-3 text-left font-normal">
                      <a href={href({ scenario: id })} className="text-ink">{label}</a>
                      <span className="block text-xs text-muted">{desc}</span>
                    </th>
                    <td className="measured px-4 py-3 text-right">{dec(m.precision)}</td>
                    <td className="measured px-4 py-3 text-right">{dec(m.recall)}</td>
                    <td className="measured px-4 py-3 text-right text-ink">{dec(m.f1)}</td>
                    <td className="measured px-4 py-3 text-right">{pct(m.fpr)}</td>
                    <td className="measured px-4 py-3 text-right">{dec(m.roc_auc)}</td>
                    <td className="measured px-4 py-3 text-right">{dec(m.pr_auc)}</td>
                    <td className="measured px-4 py-3 text-right">{s.seed_mean ? `${dec(s.seed_mean.f1)} ± ${dec(s.seed_std?.f1)}` : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-muted">
          Retrained rows show seed {run.seeds[0]}; the last column is the mean ± standard deviation over seeds {run.seeds.join(", ")}. Threshold = {run.threshold_quantile}th percentile of validation errors. Alarms persist when {run.persistence_windows} consecutive snapshots exceed the threshold.
        </p>
      </Section>

      <Stats items={[
        { label: "Scored positives", value: int(sc.metrics.n_pos), note: f.label_kind === "real" ? "fault windows" : "proxy-labelled anomalous" },
        { label: "Scored negatives", value: int(sc.metrics.n_neg), note: f.label_kind === "real" ? "normal windows" : "healthy controls / early life" },
        { label: "Detected (TP)", value: int(sc.metrics.tp), note: SCENARIOS.find((s) => s[0] === scenario)?.[1] },
        { label: "False alarms (FP)", value: int(sc.metrics.fp) },
      ]} />

      <Section title="Reconstruction-error distribution" note={SCENARIOS.find((s) => s[0] === scenario)?.[1]}>
        <div className="panel p-5">
          <ErrorHistogram
            bins={r.data.summary.histogram_log10_bins}
            threshold={thr}
            caption={`${f.label}, ${SCENARIOS.find((s) => s[0] === scenario)?.[1]}${scenario === "S4_retrained" ? ` (seed ${run.seeds[0]})` : ""}. Each line is normalised to its own total.`}
            series={[
              { name: "validation", counts: sc.histogram.val, className: "stroke-muted" },
              { name: f.label_kind === "real" ? "test normal" : "test negatives", counts: sc.histogram.test_normal, className: "stroke-cool" },
              { name: f.label_kind === "real" ? "test fault" : "test positives (proxy)", counts: sc.histogram.test_anomalous, className: "stroke-high" },
            ]}
          />
        </div>
        <p className="mt-2 text-sm text-ink-2">Detection lead time: {leadSummary(sc)}.</p>
      </Section>

      {f.recall_by_fault && (
        <Section title="Recall by fault" note="CWRU only: share of fault windows flagged.">
          <div className="panels overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <caption className="sr-only">Recall by fault type and diameter</caption>
              <thead className="text-left text-muted"><tr className="border-b border-rule">{["Fault", "Diameter (in)", "Windows", ...SCENARIOS.map((s) => s[1])].map((h, i) => <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
              <tbody>
                {f.recall_by_fault.S1_zero_shot.map((row, i) => (
                  <tr key={i} className="border-b border-rule last:border-b-0">
                    <th scope="row" className="px-4 py-2.5 text-left font-normal text-ink">{{ IR: "Inner race", B: "Ball", OR6: "Outer race @6" }[row.fault_type] ?? row.fault_type}</th>
                    <td className="measured px-4 py-2.5 text-right">{num(row.fault_diameter_in, 3)}</td>
                    <td className="measured px-4 py-2.5 text-right">{int(row.n)}</td>
                    {SCENARIOS.map(([id]) => <td key={id} className="measured px-4 py-2.5 text-right">{pct(f.recall_by_fault?.[id]?.[i]?.recall)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      <Section title="Cross-dataset comparison" note="F1 and ROC-AUC per dataset and scenario. Proxy and real labels are not directly comparable.">
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[56rem] text-sm">
            <caption className="sr-only">F1 and ROC-AUC per dataset and scenario</caption>
            <thead className="text-left text-muted">
              <tr className="border-b border-rule">
                <th scope="col" className="px-4 py-2.5 font-medium">Dataset</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Labels</th>
                {SCENARIOS.map((s) => <th key={s[0]} scope="col" className="px-4 py-2.5 text-right font-medium">{s[1]}<span className="block text-xs font-normal">F1 / ROC-AUC</span></th>)}
              </tr>
            </thead>
            <tbody>
              {ids.map((id) => (
                <tr key={id} className={`border-b border-rule last:border-b-0 ${id === fam ? "bg-paper-3" : ""}`}>
                  <th scope="row" className="px-4 py-2.5 text-left font-normal"><a href={href({ dataset: id })} className="text-ink">{fams[id].label}</a></th>
                  <td className="px-4 py-2.5">{fams[id].label_kind}</td>
                  {SCENARIOS.map(([s]) => <td key={s} className="measured px-4 py-2.5 text-right">{dec(fams[id].scenarios[s].metrics.f1, 2)} / {dec(fams[id].scenarios[s].metrics.roc_auc, 2)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <div className="mt-10 grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="ds-facts">
          <h2 id="ds-facts" className="mb-3 text-lg">Dataset facts</h2>
          {meta ? <Facts2 meta={meta} /> : <p className="text-sm text-muted">No provenance file for this dataset.</p>}
        </section>
        <section aria-labelledby="ds-protocol">
          <h2 id="ds-protocol" className="mb-3 text-lg">Evaluation protocol</h2>
          <ul className="panel divide-y divide-rule text-sm">
            {f.units.map((u) => (
              <li key={u.name} className="p-4">
                <p className="measured text-ink">{u.name}</p>
                <p className="mt-1 text-ink-2">{u.protocol}</p>
                <p className="measured mt-1 text-xs text-muted">{Object.entries(u.splits).map(([k, v]) => `${k} ${v}`).join(" · ")} · scored {u.scored_pos} pos / {u.scored_neg} neg</p>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <p className="mt-6 text-xs text-muted">Sources: {r.data.source_files.join(", ")}; dataset documentation docs/datasets/README.md.</p>
    </>
  );
}
