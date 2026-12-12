import { num } from "@/lib/format";

export type BarRow = { label: string; value: number; max?: number; note?: string; lead?: boolean };

/**
 * Horizontal bars from a zero baseline. With `max`, a bar is drawn inside its own track
 * (points earned against the weight available), so the reader sees both at once.
 */
export function HBars({ rows, unit = "", digits = 2, scaleMax, caption }: { rows: BarRow[]; unit?: string; digits?: number; scaleMax?: number; caption: string }) {
  const top = scaleMax ?? Math.max(...rows.map((r) => r.max ?? r.value), 1e-9);
  return (
    <figure>
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">{caption}</caption>
        <colgroup>
          <col className="w-[38%]" />
          <col />
          <col className="w-28" />
        </colgroup>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row" className="py-1.5 pr-4 text-left font-normal text-ink-2">{r.label}</th>
              <td className="py-1.5">
                <div className="relative h-5">
                  {r.max !== undefined && <div className="absolute inset-y-0 left-0 rounded-r-[2px] border border-rule-2" style={{ width: `${(r.max / top) * 100}%` }} />}
                  <div className={`absolute inset-y-0 left-0 rounded-r-[2px] ${r.lead ? "bg-cool" : "bg-muted"}`} style={{ width: `${Math.max(0, (r.value / top) * 100)}%` }} />
                </div>
              </td>
              <td className="measured py-1.5 pl-4 text-right text-ink">
                {num(r.value, digits)}{unit}{r.max !== undefined && <span className="text-muted"> / {num(r.max, 0)}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <figcaption className="mt-2 text-xs text-muted">{caption}</figcaption>
    </figure>
  );
}
