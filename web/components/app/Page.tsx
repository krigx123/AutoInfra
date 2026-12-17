/** Page title block. One h1 per page; the description says what the page is for. */
export function PageHeader({ title, children, actions }: { title: string; children?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl">{title}</h1>
        {children && <p className="mt-1.5 max-w-[68ch] text-sm text-muted">{children}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Section({ title, note, children, id }: { title: string; note?: React.ReactNode; children: React.ReactNode; id?: string }) {
  // aria-labelledby takes a space-separated list of ids, so a multi-word title cannot be its own id.
  const hid = id ?? `s-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`;
  return (
    <section aria-labelledby={hid} className="mt-10">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={hid} className="text-lg">{title}</h2>
        {note && <p className="text-sm text-muted">{note}</p>}
      </div>
      {children}
    </section>
  );
}

/** A row of figures cut from one surface. A stat is a figure and its label; no icons, no trend arrows. */
export function Stats({ items }: { items: { label: string; value: React.ReactNode; note?: React.ReactNode }[] }) {
  return (
    <dl className={`panels mt-6 grid-cols-2 ${items.length >= 4 ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
      {items.map((s) => (
        <div key={s.label} className="px-5 py-4">
          <dt className="text-sm text-muted">{s.label}</dt>
          <dd className="measured mt-1 text-2xl text-ink">{s.value}</dd>
          {s.note && <dd className="mt-1 text-xs text-muted">{s.note}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** Facts as a two-column definition list inside one panel. */
export function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="panel grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-6 gap-y-2.5 p-5 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** An inline note for signal loss, clipping and similar conditions. Always says what it means. */
export function Callout({ level = "unknown", title, children }: { level?: "unknown" | "advisory" | "critical" | "info"; title: string; children: React.ReactNode }) {
  const tone = { unknown: "border-unknown/50 bg-unknown-soft", advisory: "border-advisory/60 bg-advisory-soft", critical: "border-critical/60 bg-critical-soft", info: "border-cool/50 bg-cool-soft" }[level];
  return (
    <div role="note" className={`mt-6 rounded-card border px-4 py-3 text-sm ${tone}`}>
      <p className="font-medium text-ink">{title}</p>
      <div className="mt-0.5 text-ink-2">{children}</div>
    </div>
  );
}

/** Segmented control as links, so the choice lives in the URL. */
export function Segmented({ label, options, value, href }: { label: string; options: string[]; value: string; href: (v: string) => string }) {
  return (
    <nav aria-label={label} className="inline-flex max-w-full flex-wrap rounded-control border border-rule-2 bg-paper-2 p-0.5">
      {options.map((o) => (
        <a
          key={o}
          href={href(o)}
          aria-current={o === value ? "true" : undefined}
          className={`measured whitespace-nowrap rounded-[4px] px-3 py-1.5 text-sm no-underline transition-colors duration-[var(--dur-micro)] ${o === value ? "bg-cool-soft text-ink" : "text-muted hover:text-ink"}`}
        >
          {o}
        </a>
      ))}
    </nav>
  );
}
