/** Legend keys drawn with the same marks as the chart; text stays in ink, never in the series colour. */
export function ChartLegend({ items }: { items: ("error" | "threshold" | "above" | "clipping" | "lost" | "mark")[] }) {
  const keys = {
    error: { label: "Error", mark: <line x1="0" x2="18" y1="6" y2="6" className="stroke-cool" strokeWidth="2" /> },
    threshold: { label: "Threshold", mark: <line x1="0" x2="18" y1="6" y2="6" className="stroke-ink" strokeDasharray="5 3" /> },
    above: { label: "Above threshold", mark: <line x1="9" x2="9" y1="1" y2="11" className="stroke-cool" /> },
    clipping: { label: "Clipped at ±5 V", mark: <path d="M9,1L14,6L9,11L4,6Z" className="fill-paper stroke-ink" strokeWidth="1.5" /> },
    lost: { label: "Signal lost", mark: <rect x="1" y="1" width="16" height="10" className="hatch" /> },
    mark: { label: "First held alarm", mark: <line x1="9" x2="9" y1="0" y2="12" className="stroke-ink-2" /> },
  };
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-muted">
      {items.map((k) => (
        <li key={k} className="inline-flex items-center gap-2">
          <svg width="18" height="12" aria-hidden className="shrink-0">{keys[k].mark}</svg>
          {keys[k].label}
        </li>
      ))}
    </ul>
  );
}
