import Link from "next/link";

const COLUMNS: { title: string; links: [string, string][] }[] = [
  { title: "Monitor", links: [["Overview", "/app/overview"], ["Machines", "/app/machines"], ["Alerts & diagnosis", "/app/alerts"]] },
  { title: "Act", links: [["Incident reports", "/app/maintenance?tab=reports"], ["Manuals & procedures", "/app/maintenance?tab=manuals"]] },
  {
    title: "Project",
    links: [
      ["Source code", "https://github.com/krigx123/AutoInfra"],
      ["API reference", "/api/docs"],
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="border-t border-rule bg-paper-3">
      <div className="mx-auto grid max-w-[80rem] gap-10 px-6 py-14 sm:grid-cols-2 lg:grid-cols-[1.4fr_repeat(4,1fr)]">
        <div className="max-w-xs text-sm text-muted">
          <p className="text-base font-medium text-ink">AutoInfra</p>
          <p className="mt-2">A college engineering project. The data is a recorded run from February 2004, replayed. The manuals are reference PDFs written for this project, not vendor originals.</p>
        </div>
        {COLUMNS.map((c) => (
          <nav key={c.title} aria-label={c.title}>
            <p className="text-sm font-medium text-ink">{c.title}</p>
            <ul className="mt-3 space-y-2 text-sm">
              {c.links.map(([label, href]) => (
                <li key={href}>
                  <Link href={href} className="text-muted no-underline hover:text-ink">{label}</Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
    </footer>
  );
}
