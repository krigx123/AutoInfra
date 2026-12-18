"use client";

import { useEffect, useState, type ReactNode } from "react";

/** The technician's working checklist. Ticks are kept in this browser only (localStorage, per
 *  report), as a working aid; they are not a record. The signed maintenance log entry below is. */
export function Checklist({ storageKey, items }: { storageKey: string; items: { id: string; body: ReactNode }[] }) {
  const key = `autoinfra:checklist:${storageKey}`;
  const [done, setDone] = useState<Record<string, boolean>>({});

  useEffect(() => {
    try {
      setDone(JSON.parse(window.localStorage.getItem(key) ?? "{}"));
    } catch {
      setDone({});
    }
  }, [key]);

  function toggle(id: string, on: boolean) {
    setDone((prev) => {
      const next = { ...prev, [id]: on };
      try {
        window.localStorage.setItem(key, JSON.stringify(next));
      } catch {
        /* storage full or blocked: the ticks still work for this visit */
      }
      return next;
    });
  }

  const count = items.filter((i) => done[i.id]).length;
  return (
    <>
      <p className="mb-3 text-sm text-muted" aria-live="polite">
        <span className="measured text-ink-2">{count}</span> of <span className="measured">{items.length}</span> checked.
        {" "}Ticks are saved in this browser only; the sign-off below is the record.
      </p>
      <ul className="panel divide-y divide-rule">
        {items.map((it) => (
          <li key={it.id}>
            <label className="flex cursor-pointer gap-3 px-5 py-3 text-sm hover:bg-paper-2">
              <input
                type="checkbox"
                checked={!!done[it.id]}
                onChange={(e) => toggle(it.id, e.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-ok)]"
              />
              <div className={done[it.id] ? "opacity-60" : undefined}>{it.body}</div>
            </label>
          </li>
        ))}
      </ul>
    </>
  );
}
