/**
 * The six sections of the app, their tabs, and the permission each tab needs.
 * A tab is shown only to a user who holds its permission; a section is shown when any of its tabs is.
 * The permissions are exactly the ones the old one-page-per-tool routes required, so nobody gains access.
 */
export type TabDef = { id: string; label: string; perm: string };
export type SectionDef = { id: string; label: string; path: string; tabs: TabDef[] };

export const SECTIONS: SectionDef[] = [
  { id: "overview", label: "Overview", path: "/app/overview", tabs: [{ id: "overview", label: "Overview", perm: "fleet:read" }] },
  {
    id: "machines", label: "Machines", path: "/app/machines", tabs: [
      { id: "rig", label: "IMS Bearing Rig", perm: "fleet:read" },
      { id: "assets", label: "Asset Register", perm: "fleet:read" },
      { id: "plant", label: "Industrial Demonstration Plant", perm: "fleet:read" },
    ],
  },
  {
    id: "alerts", label: "Alerts & Diagnosis", path: "/app/alerts", tabs: [
      { id: "summary", label: "Summary", perm: "notifications:read" },
      { id: "evidence", label: "Evidence & Trend", perm: "telemetry:read" },
      { id: "risk", label: "Risk Assessment", perm: "risk:read" },
      { id: "iso", label: "ISO & Recommendations", perm: "iso:use" },
    ],
  },
  {
    id: "maintenance", label: "Maintenance", path: "/app/maintenance", tabs: [
      { id: "reports", label: "Incident Reports", perm: "recommendations:read" },
      { id: "manuals", label: "Manuals & Procedures", perm: "rag:search" },
    ],
  },
  {
    id: "evaluation", label: "Model Evaluation", path: "/app/evaluation", tabs: [
      { id: "summary", label: "Summary", perm: "evaluation:read" },
      { id: "generalisation", label: "Generalisation", perm: "evaluation:read" },
      { id: "comparison", label: "Model Comparison", perm: "evaluation:read" },
      { id: "validation", label: "Validation", perm: "evaluation:read" },
    ],
  },
  {
    id: "admin", label: "Administration", path: "/app/admin", tabs: [
      { id: "users", label: "Users", perm: "users:manage" },
      { id: "settings", label: "Settings", perm: "settings:manage" },
    ],
  },
];

export function section(id: string): SectionDef {
  return SECTIONS.find((s) => s.id === id) as SectionDef;
}

export function allowedTabs(s: SectionDef, permissions: string[]): TabDef[] {
  return s.tabs.filter((t) => permissions.includes(t.perm));
}

type SP = Record<string, string | string[] | undefined>;

/** Builds a URL from search params, dropping empty values and keeping repeated ones. */
export function urlWith(path: string, sp: SP, set: Record<string, string | undefined> = {}, drop: string[] = []): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(sp)) {
    if (drop.includes(k) || k in set || v === undefined) continue;
    for (const one of Array.isArray(v) ? v : [v]) if (one !== "") q.append(k, one);
  }
  for (const [k, v] of Object.entries(set)) if (v !== undefined && v !== "") q.set(k, v);
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}

/**
 * Where an old route now lives. Every query parameter is carried over, so a bookmarked
 * bearing, snapshot, machine, sensor, dataset, run or question opens in the same state.
 */
export function legacyTarget(old: string, sp: SP): string {
  const first = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
  switch (old) {
    case "fleet":
      return first(sp.mode) === "datasets"
        ? urlWith("/app/evaluation", sp, { tab: "generalisation", view: "runs" }, ["mode"])
        : urlWith("/app/overview", sp, {}, ["mode"]);
    case "trends": return urlWith("/app/machines", sp, { tab: "rig", view: "trends" });
    case "assets": return urlWith("/app/machines", sp, { tab: "assets" });
    case "facility": return urlWith("/app/machines", sp, { tab: "plant" });
    case "notifications": return urlWith("/app/alerts", sp, { tab: "summary" });
    case "inspector": return urlWith("/app/alerts", sp, { tab: "evidence" });
    case "risk": return urlWith("/app/alerts", sp, { tab: "risk" });
    case "iso": return urlWith("/app/alerts", sp, { tab: "iso" });
    case "report": return urlWith("/app/maintenance", sp, { tab: "reports" });
    case "manuals": return urlWith("/app/maintenance", sp, { tab: "manuals" });
    case "datasets": return urlWith("/app/evaluation", sp, { tab: "generalisation" });
    // the Validation Centre had its own "tab" parameter; inside Model Evaluation it is "section"
    // Its Benchmarks and Generalization sections are now the Model Comparison and Generalisation tabs.
    case "validation": {
      const sec = first(sp.tab);
      if (sec === "Benchmarks") return urlWith("/app/evaluation", sp, { tab: "comparison" });
      if (sec === "Generalization") return urlWith("/app/evaluation", sp, { tab: "generalisation" });
      return urlWith("/app/evaluation", { ...sp, ...(sec ? { section: sec } : {}) }, { tab: "validation" });
    }
    case "benchmark": return urlWith("/app/evaluation", sp, { tab: "comparison" });
    case "users": return urlWith("/app/admin", sp, { tab: "users" });
    case "settings": return urlWith("/app/admin", sp, { tab: "settings" });
    default: return "/app/overview";
  }
}
