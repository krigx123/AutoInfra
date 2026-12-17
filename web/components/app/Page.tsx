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

/** Heading of one tab inside a consolidated section: the section owns the h1, each view starts at h2. */
export function ViewHeader({ title, children, actions }: { title: string; children?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mt-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h2 className="text-xl">{title}</h2>
        {children && <p className="mt-1 max-w-[68ch] text-sm text-muted">{children}</p>}
      </div>
      {actions}
    </div>
  );
}

/** Tabs of a consolidated section, as links so the chosen tab lives in the URL. */
export function SectionTabs({ label, tabs, value }: { label: string; tabs: { id: string; label: string; href: string }[]; value: string }) {
  return (
    // The base line is an inset shadow, not a border the tabs overlap with -1px: that overlap made the row
    // 1px taller than its box, and browsers with classic scrollbars (Windows) then drew a vertical scrollbar
    // over the underline. It still scrolls sideways on narrow screens, without a visible bar.
    <nav aria-label={label} className="mt-5 flex gap-1 overflow-x-auto overflow-y-hidden shadow-[inset_0_-1px_0_var(--color-rule)] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
      {tabs.map((t) => (
        <a key={t.id} href={t.href} aria-current={t.id === value ? "page" : undefined}
          className={`shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm no-underline ${t.id === value ? "border-cool text-ink" : "border-transparent text-muted hover:text-ink"}`}>
          {t.label}
        </a>
      ))}
    </nav>
  );
}

/** Progressive disclosure: numbers, thresholds, methodology and provenance live behind this. */
export function TechnicalDetails({ title = "Technical details", children, open = false }: { title?: string; children: React.ReactNode; open?: boolean }) {
  return (
    <details className="group mt-8 rounded-card border border-rule bg-paper-2" open={open}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3 text-sm text-ink-2 hover:text-ink">
        <span>{title}</span>
        <span aria-hidden="true" className="text-muted transition-transform group-open:rotate-90">›</span>
      </summary>
      <div className="border-t border-rule px-5 pb-6">{children}</div>
    </details>
  );
}

/** One summary card: a figure, what it is, and one plain sentence. */
export function SummaryCard({ label, value, note, tone = "neutral", href, plain = false }: { label: string; value: React.ReactNode; note?: React.ReactNode; tone?: "neutral" | "ok" | "advisory" | "high" | "critical" | "unknown"; href?: string; plain?: boolean }) {
  const dot = { neutral: "", ok: "bg-ok", advisory: "bg-advisory", high: "bg-high", critical: "bg-critical", unknown: "bg-unknown" }[tone];
  const body = (
    <>
      <dt className="flex items-center gap-2 text-sm text-muted">{tone !== "neutral" && <span aria-hidden="true" className={`inline-block h-2.5 w-2.5 rounded-full ${dot}`} />}{label}</dt>
      <dd className={`mt-1.5 leading-tight text-ink ${plain ? "text-2xl" : "measured text-3xl"}`}>{value}</dd>
      {note && <dd className="mt-1 text-xs text-muted">{note}</dd>}
    </>
  );
  return <div className="panel px-5 py-4">{href ? <a href={href} className="block no-underline">{body}</a> : body}</div>;
}
