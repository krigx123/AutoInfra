// Formatting shared by every page. All times are UTC: the IMS run was recorded in February 2004.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function utc(ts: string | Date): Date {
  return typeof ts === "string" ? new Date(ts) : ts;
}

/** "19 Feb 2004 06:02" */
export function dateTime(ts: string | Date, withYear = true): string {
  const d = utc(ts);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}${withYear ? ` ${d.getUTCFullYear()}` : ""} ${hh}:${mm}`;
}

export function dayLabel(ts: string | Date): string {
  const d = utc(ts);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

export function num(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  return v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function sig(v: number | null | undefined, digits = 3): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString("en-GB");
  return Number(v.toPrecision(digits)).toLocaleString("en-GB", { maximumFractionDigits: 6 });
}

export function int(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  return v.toLocaleString("en-GB");
}

export type Level = "ok" | "advisory" | "high" | "critical" | "unknown";

export function riskLevel(level: string | null | undefined): Level {
  return ({ LOW: "ok", MEDIUM: "advisory", HIGH: "high", CRITICAL: "critical" } as Record<string, Level>)[level ?? ""] ?? "unknown";
}

export function zoneLevel(zone: string | null | undefined): Level {
  return ({ "Zone A": "ok", "Zone B": "ok", "Zone C": "advisory", "Zone D": "critical" } as Record<string, Level>)[zone ?? ""] ?? "unknown";
}

/** "HIGH" -> "High"; a missing level (no telemetry for that component) reads "No data". */
export function sentence(level: string | null | undefined): string {
  if (!level) return "No data";
  return level.charAt(0) + level.slice(1).toLowerCase();
}

const KEEP_UPPER = new Set(["ISO", "NSK", "RPM", "LOTO", "PM", "DAQ", "RMS", "NLGI", "EP", "ZDDP"]);
const SMALL = new Set(["and", "or", "of", "the", "to", "for", "in", "on", "a", "an", "by"]);

/** Turns an all-caps source heading into title case, keeping codes such as ISO 10816-3 or ZA-2115. */
export function titleCase(s: string): string {
  if (s !== s.toUpperCase()) return s;
  return s
    .split(/(\s+)/)
    .map((w, i) => {
      if (/^\s+$/.test(w)) return w;
      const bare = w.replace(/[^A-Za-z]/g, "");
      if (/\d/.test(w) || KEEP_UPPER.has(bare)) return w;
      const lower = w.toLowerCase();
      if (i > 0 && SMALL.has(lower)) return lower;
      return lower.charAt(0).toUpperCase() + lower.slice(1);
    })
    .join("");
}

/** Chunks overlap, so a passage can open mid-word. Drop the broken fragment and mark the cut. */
export function trimFragment(s: string): string {
  const t = s.trimStart();
  if (/^[a-z]/.test(t)) {
    const cut = t.search(/\s/);
    return cut > 0 && cut < 24 ? `…${t.slice(cut).trimStart()}` : t;
  }
  return t;
}
