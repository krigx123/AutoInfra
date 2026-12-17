import { StatusChip } from "@/components/StatusChip";
import { num } from "@/lib/format";
import { METRICS, type Confusion, type Fold, type MetricKey, type RunStatus } from "@/lib/validation";

export const fmt = (v: number | null | undefined, d = 3) => (v === null || v === undefined || !Number.isFinite(v) ? "not available" : num(v, d));

export function RunStatusChip({ status }: { status: RunStatus }) {
  const level = ({ completed: "ok", running: "advisory", queued: "unknown", failed: "critical" } as const)[status];
  return <StatusChip level={level}>{status.charAt(0).toUpperCase() + status.slice(1)}</StatusChip>;
}

/**
 * Fold-wise metrics as a strip plot: one row per metric on a shared 0-1 scale, one dot per fold, and a
 * tick at the mean. Missing values are listed, not drawn at zero. Dots carry native tooltips.
 */
export function FoldStrip({ folds, caption }: { folds: Fold[]; caption: string }) {
  const W = 960, rowH = 34, M = { left: 170, right: 90, top: 24 };
  const H = M.top + METRICS.length * rowH + 10;
  const x = (v: number) => M.left + v * (W - M.left - M.right);
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${caption}. One dot per fold on a 0 to 1 scale; the tick marks the mean.`} className="block h-auto w-full">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={M.top - 6} y2={H - 6} className="stroke-rule" strokeWidth="1" />
            <text x={x(t)} y={M.top - 10} textAnchor="middle" className="measured fill-muted text-[11px]">{num(t, 2)}</text>
          </g>
        ))}
        {METRICS.map(([k, label], i) => {
          const y = M.top + i * rowH + rowH / 2;
          const vals = folds.map((f) => f.metrics[k]);
          const have = vals.filter((v): v is number => v !== null);
          const mean = have.length ? have.reduce((a, b) => a + b, 0) / have.length : null;
          const missing = vals.length - have.length;
          return (
            <g key={k}>
              <text x={M.left - 12} y={y} dy="0.32em" textAnchor="end" className="fill-ink-2 text-[12px]">{label}</text>
              {folds.map((f) => f.metrics[k] === null ? null : (
                <circle key={`${f.fold}-${f.seed ?? ""}`} cx={x(f.metrics[k] as number)} cy={y} r={5} className="fill-cool stroke-paper" strokeWidth="2">
                  <title>{`${label}, fold ${f.fold}${f.seed !== undefined ? ` seed ${f.seed}` : ""}: ${num(f.metrics[k] as number, 3)}`}</title>
                </circle>
              ))}
              {mean !== null && <line x1={x(mean)} x2={x(mean)} y1={y - 10} y2={y + 10} className="stroke-ink" strokeWidth="2"><title>{`${label} mean: ${num(mean, 3)}`}</title></line>}
              <text x={W - M.right + 8} y={y} dy="0.32em" className="measured fill-ink-2 text-[11px]">{mean !== null ? `mean ${num(mean, 3)}` : "not available"}{missing && mean !== null ? ` (${missing} n/a)` : ""}</text>
            </g>
          );
        })}
      </svg>
      <figcaption className="mt-2 text-xs text-muted">{caption}. Dot: one fold. Bar: mean over folds. False-positive rate: lower is better.</figcaption>
    </figure>
  );
}

/** Actual labels down the side, predicted across the top. Each cell names its outcome and links to it. */
export function ConfusionMatrix({ c, href }: { c: Confusion; href?: (o: string) => string }) {
  const total = c.tp + c.fp + c.fn + c.tn;
  const cell = (o: string, v: number, word: string, good: boolean) => (
    <td className={`border border-rule p-4 align-top ${good ? "bg-ok-soft" : "bg-critical-soft"}`}>
      <span className="block text-xs text-muted">{word} ({o})</span>
      <span className="measured block text-3xl text-ink">{v.toLocaleString("en-GB")}</span>
      <span className="measured block text-xs text-muted">{total ? `${num((100 * v) / total, 1)}% of ${total.toLocaleString("en-GB")}` : ""}</span>
      {href && <a href={href(o)} className="mt-1 inline-block text-xs">Show {o} samples</a>}
    </td>
  );
  return (
    <table className="w-full max-w-[40rem] table-fixed border-collapse text-sm">
      <caption className="sr-only">Confusion matrix: actual label by row, model prediction by column</caption>
      <thead>
        <tr>
          <td className="w-36" />
          <th scope="col" className="px-4 pb-2 text-left font-medium text-muted">Predicted: anomaly</th>
          <th scope="col" className="px-4 pb-2 text-left font-medium text-muted">Predicted: normal</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <th scope="row" className="pr-4 text-left font-medium text-muted">Actually anomalous</th>
          {cell("TP", c.tp, "Caught", true)}
          {cell("FN", c.fn, "Missed", false)}
        </tr>
        <tr>
          <th scope="row" className="pr-4 text-left font-medium text-muted">Actually normal</th>
          {cell("FP", c.fp, "False alarm", false)}
          {cell("TN", c.tn, "Correctly quiet", true)}
        </tr>
      </tbody>
    </table>
  );
}

/** One metric across models as bars from zero; models without the value are listed beneath, not drawn. */
export function MetricBars({ rows, metric, label }: { rows: { model: string; value: number | null }[]; metric: MetricKey; label: string }) {
  const have = rows.filter((r) => r.value !== null) as { model: string; value: number }[];
  const missing = rows.filter((r) => r.value === null).map((r) => r.model);
  return (
    <figure>
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">{label} by model</caption>
        <colgroup><col className="w-[38%]" /><col /><col className="w-24" /></colgroup>
        <tbody>
          {have.map((r) => (
            <tr key={r.model}>
              <th scope="row" className="py-1.5 pr-4 text-left font-normal text-ink-2">{r.model}</th>
              <td className="py-1.5"><div className="relative h-5"><div className={`absolute inset-y-0 left-0 rounded-r-[4px] ${r.model === "AutoInfra Autoencoder" ? "bg-cool" : "bg-muted"}`} style={{ width: `${Math.max(0, Math.min(1, r.value)) * 100}%` }} /></div></td>
              <td className="measured py-1.5 pl-4 text-right text-ink">{num(r.value, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <figcaption className="mt-2 text-xs text-muted">
        {label} on a 0-1 scale{metric === "fpr" ? " (lower is better)" : ""}. AutoInfra Autoencoder highlighted.
        {missing.length > 0 && <> Not available, so not drawn: {missing.join(", ")}.</>}
      </figcaption>
    </figure>
  );
}
