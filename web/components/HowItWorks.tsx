"use client";

import { useEffect, useRef, useState } from "react";

export type Stage = { id: string; name: string; body: string; panel: React.ReactNode };

/**
 * ARIA tabs over the five pipeline stages. Before scripting runs every panel is visible in order,
 * so the section reads without JavaScript; once mounted only the chosen panel shows.
 */
export function HowItWorks({ stages }: { stages: Stage[] }) {
  const [active, setActive] = useState(0);
  const [mounted, setMounted] = useState(false);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  useEffect(() => setMounted(true), []);

  function onKey(e: React.KeyboardEvent, i: number) {
    const last = stages.length - 1;
    const next = e.key === "ArrowRight" ? (i === last ? 0 : i + 1) : e.key === "ArrowLeft" ? (i === 0 ? last : i - 1) : e.key === "Home" ? 0 : e.key === "End" ? last : null;
    if (next === null) return;
    e.preventDefault();
    setActive(next);
    tabs.current[next]?.focus();
  }

  return (
    <div>
      <div role="tablist" aria-label="Pipeline stages" className="panels grid-cols-2 sm:grid-cols-5">
        {stages.map((s, i) => (
          <button
            key={s.id}
            ref={(el) => { tabs.current[i] = el; }}
            role="tab"
            id={`tab-${s.id}`}
            aria-selected={active === i}
            aria-controls={`panel-${s.id}`}
            tabIndex={active === i ? 0 : -1}
            onClick={() => setActive(i)}
            onKeyDown={(e) => onKey(e, i)}
            className={`flex items-baseline gap-2 px-4 py-3 text-left text-sm font-medium transition-colors duration-[var(--dur-micro)] ${active === i ? "!bg-cool-soft text-ink" : "text-muted hover:!bg-paper-3 hover:text-ink"}`}
          >
            <span className="measured text-xs text-muted">{i + 1}</span>
            {s.name}
          </button>
        ))}
      </div>
      {stages.map((s, i) => (
        <div
          key={s.id}
          role="tabpanel"
          id={`panel-${s.id}`}
          aria-labelledby={`tab-${s.id}`}
          hidden={mounted && active !== i}
          className="mt-6 grid gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"
        >
          <div className="max-w-md">
            <h3 className="text-xl">{s.name}</h3>
            <p className="mt-3 text-muted">{s.body}</p>
          </div>
          <div className="min-w-0">{s.panel}</div>
        </div>
      ))}
    </div>
  );
}
