"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export const NAV: { group: string; items: [string, string][] }[] = [
  { group: "Monitor", items: [["Fleet overview", "/app/fleet"], ["Notifications", "/app/notifications"], ["Asset register", "/app/assets"], ["Telemetry trends", "/app/trends"]] },
  { group: "Diagnose", items: [["Anomaly inspector", "/app/inspector"], ["Risk assessment", "/app/risk"], ["Manual search", "/app/manuals"], ["ISO 10816-3 check", "/app/iso"]] },
  { group: "Act", items: [["Incident report", "/app/report"], ["Upload data", "/app/upload"]] },
];

function Links({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  return (
    <>
      {NAV.map((g) => (
        <div key={g.group} className="mb-5">
          <p className="px-3 pb-1.5 text-xs text-muted">{g.group}</p>
          <ul>
            {g.items.map(([label, href]) => {
              const on = path === href;
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={onNavigate}
                    aria-current={on ? "page" : undefined}
                    className={`block rounded-control px-3 py-1.5 text-sm no-underline transition-colors duration-[var(--dur-micro)] ${on ? "bg-cool-soft text-ink" : "text-ink-2 hover:bg-paper-2 hover:text-ink"}`}
                  >
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </>
  );
}

/** Sidebar from 60rem up; a disclosure menu below it (works without scripting via <details>). */
export function AppNav() {
  return (
    <>
      <div className="hidden w-[232px] shrink-0 border-r border-rule bg-paper-3 lg:block">
        <aside className="sticky top-0 flex h-dvh flex-col">
          <Link href="/" className="px-6 py-5 text-lg font-medium tracking-[-0.02em] text-ink no-underline">AutoInfra</Link>
          <nav aria-label="App" className="flex-1 overflow-y-auto px-3 pt-2"><Links /></nav>
        </aside>
      </div>
      <details className="group border-b border-rule bg-paper-3 lg:hidden">
        <summary className="flex cursor-pointer list-none items-center justify-between px-6 py-3 [&::-webkit-details-marker]:hidden">
          <span className="text-lg font-medium tracking-[-0.02em] text-ink">AutoInfra</span>
          <span className="btn">Menu</span>
        </summary>
        <nav aria-label="App" className="grid gap-x-6 px-3 pb-3 sm:grid-cols-3"><Links /></nav>
      </details>
    </>
  );
}
