/** Reconstruction-error distribution as three outlined step lines on a log10 axis, with the threshold marked. */
export function ErrorHistogram({ bins, series, threshold, caption }: {
  bins: number[];
  series: { name: string; counts: number[]; className: string }[];
  threshold?: number;
  caption: string;
}) {
  const W = 640, H = 200, L = 44, R = 12, T = 10, B = 34;
  const x = (v: number) => L + ((v - bins[0]) / (bins[bins.length - 1] - bins[0])) * (W - L - R);
  // each series is normalised to its own total, so classes of very different size can be compared
  const norm = series.map((s) => { const t = s.counts.reduce((a, b) => a + b, 0) || 1; return s.counts.map((c) => c / t); });
  const top = Math.max(1e-9, ...norm.flat());
  const y = (v: number) => H - B - (v / top) * (H - B - T);
  const ticks = [-4, -3, -2, -1, 0, 1, 2, 3, 4].filter((t) => t >= bins[0] && t <= bins[bins.length - 1]);
  const thr = threshold && threshold > 0 ? Math.log10(threshold) : undefined;
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={caption}>
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} className="stroke-rule-2" />
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={H - B} y2={H - B + 4} className="stroke-rule-2" />
            <text x={x(t)} y={H - B + 16} textAnchor="middle" className="fill-muted text-[11px]">{`1e${t}`}</text>
          </g>
        ))}
        <text x={(L + W - R) / 2} y={H - 2} textAnchor="middle" className="fill-muted text-[11px]">reconstruction error (log scale)</text>
        <text x={12} y={(H - B) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(H - B) / 2})`} className="fill-muted text-[11px]">share of rows</text>
        {norm.map((n, si) => {
          let d = `M ${x(bins[0])} ${y(0)}`;
          n.forEach((v, i) => { d += ` L ${x(bins[i])} ${y(v)} L ${x(bins[i + 1])} ${y(v)}`; });
          d += ` L ${x(bins[bins.length - 1])} ${y(0)}`;
          return <path key={series[si].name} d={d} fill="none" strokeWidth={1.75} className={series[si].className} />;
        })}
        {thr !== undefined && thr >= bins[0] && thr <= bins[bins.length - 1] && (
          <g>
            <line x1={x(thr)} x2={x(thr)} y1={T} y2={H - B} strokeDasharray="4 3" className="stroke-critical" />
            <text x={x(thr) + 4} y={T + 10} className="fill-critical text-[11px]">threshold</text>
          </g>
        )}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {series.map((s) => <span key={s.name} className="inline-flex items-center gap-1.5"><svg width="16" height="6" aria-hidden><line x1="0" x2="16" y1="3" y2="3" strokeWidth="2" className={s.className} /></svg>{s.name}</span>)}
        <span>{caption}</span>
      </figcaption>
    </figure>
  );
}
