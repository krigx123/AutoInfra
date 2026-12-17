"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { SECTIONS } from "@/lib/routes";

/** One line-icon per section, drawn on a 20-unit grid in the current text colour. */
const ICON: Record<string, React.ReactNode> = {
  overview: <><rect x="3" y="3" width="6" height="6" rx="1" /><rect x="11" y="3" width="6" height="6" rx="1" /><rect x="3" y="11" width="6" height="6" rx="1" /><rect x="11" y="11" width="6" height="6" rx="1" /></>,
  machines: <><circle cx="10" cy="10" r="3" /><path d="M10 2v3M10 15v3M2 10h3M15 10h3M4.3 4.3l2.1 2.1M13.6 13.6l2.1 2.1M4.3 15.7l2.1-2.1M13.6 6.4l2.1-2.1" /></>,
  alerts: <><path d="M10 3 2.5 16.5h15L10 3Z" /><path d="M10 8v4M10 14.2v.3" /></>,
  maintenance: <><path d="M12.5 3.5a3.5 3.5 0 0 0-3.3 4.7L3.5 13.9l2.6 2.6 5.7-5.7a3.5 3.5 0 0 0 4.7-3.3l-2 2-2.3-.4-.4-2.3 2-2a3.5 3.5 0 0 0-1.3-.3Z" /></>,
  evaluation: <><path d="M3 17h14" /><rect x="4.5" y="10" width="2.5" height="7" /><rect x="8.75" y="6" width="2.5" height="11" /><rect x="13" y="3" width="2.5" height="14" /></>,
  admin: <><circle cx="10" cy="7" r="3" /><path d="M4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5" /></>,
};

/** The sections this role can open: a section shows when the user may open at least one of its tabs. */
export function visibleSections(permissions: string[]) {
  return SECTIONS.filter((s) => s.tabs.some((t) => permissions.includes(t.perm)));
}

function Links({ permissions, compact = false }: { permissions: string[]; compact?: boolean }) {
  const path = usePathname();
  return (
    <ul className={compact ? "grid grid-cols-2 gap-1 sm:grid-cols-3" : "space-y-1"}>
      {visibleSections(permissions).map((s) => {
        const on = path === s.path || path.startsWith(`${s.path}/`) || (s.id === "machines" && path === "/app/upload");
        return (
          <li key={s.id}>
            <Link
              href={s.path}
              aria-current={on ? "page" : undefined}
              onClick={(e) => e.currentTarget.closest("details")?.removeAttribute("open")}
              className={`flex items-center gap-3 rounded-control px-3 py-2 text-sm no-underline transition-colors duration-[var(--dur-micro)] ${on ? "bg-cool-soft text-ink" : "text-ink-2 hover:bg-paper-2 hover:text-ink"}`}
            >
              <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">{ICON[s.id]}</svg>
              {s.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Compact sidebar from 60rem up; a disclosure menu below it (works without scripting via <details>). */
export function AppNav({ permissions }: { permissions: string[] }) {
  return (
    <>
      <div className="hidden w-[212px] shrink-0 border-r border-rule bg-paper-3 lg:block">
        <aside className="sticky top-0 flex h-dvh flex-col">
          <Link href="/" className="px-6 py-5 text-lg font-medium tracking-[-0.02em] text-ink no-underline">AutoInfra</Link>
          <nav aria-label="App" className="flex-1 overflow-y-auto px-3 pt-2"><Links permissions={permissions} /></nav>
          <p className="px-6 py-4 text-xs text-muted">Predictive maintenance for rotating machinery</p>
        </aside>
      </div>
      <details className="group border-b border-rule bg-paper-3 lg:hidden">
        <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 sm:px-6 [&::-webkit-details-marker]:hidden">
          <span className="text-lg font-medium tracking-[-0.02em] text-ink">AutoInfra</span>
          <span className="btn">Menu</span>
        </summary>
        <nav aria-label="App" className="px-3 pb-3"><Links permissions={permissions} compact /></nav>
      </details>
    </>
  );
}
