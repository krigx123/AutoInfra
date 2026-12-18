import type { Metadata } from "next";
import { NotificationActions } from "@/components/app/NotificationActions";
import { Callout, PageHeader, Section, SectionTabs, Segmented, TechnicalDetails } from "@/components/app/Page";
import { LEVEL, PRIORITIES, PriorityRules, STATUS, VIEWS, shortTitle, zoneText } from "@/components/alerts/AlertParts";
import { ErrorTrace } from "@/components/charts/ErrorTrace";
import { ChartLegend } from "@/components/ChartLegend";
import { RigDiagram } from "@/components/machines/RigDiagram";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { InspectorView } from "@/components/views/InspectorView";
import { IsoView } from "@/components/views/IsoView";
import { RiskView } from "@/components/views/RiskView";
import { healthWords } from "@/components/views/RigView";
import { api, demoRequested, one, pickBearing, type Fleet, type Notification, type NotificationList, type Series } from "@/lib/api";
import { bearingsFor, type Me } from "@/lib/auth";
import { dateTime, num, riskLevel, sentence, zoneLevel } from "@/lib/format";
import { urlWith } from "@/lib/routes";
import { pickTab } from "@/lib/sectionPage";

export const metadata: Metadata = { title: "Alerts & Diagnosis" };
export const dynamic = "force-dynamic";

type SP = Record<string, string | string[] | undefined>;

export default async function AlertsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const { me, tab, tabs } = await pickTab("alerts", sp);
  const canList = me.permissions.includes("notifications:read");
  const view = one(sp.view) === "All" ? "All" : "Active";
  const priority = PRIORITIES.includes(one(sp.priority) ?? "") ? (one(sp.priority) as string) : "Any";
  const q = new URLSearchParams({ status: view === "All" ? "all" : "active", limit: "200" });
  if (priority !== "Any") q.set("priority", priority);
  const list = canList ? await api<NotificationList>(`/notifications?${q}`) : null;
  const items = list?.ok ? list.data.items : [];

  // The selected alert: by id, else the newest alert on the bearing in the URL, else the most urgent one.
  const mine = bearingsFor(me);
  const wantedBearing = one(sp.bearing);
  const alert = items.find((n) => n.notification_id === one(sp.alert))
    ?? (wantedBearing ? items.find((n) => n.component_id === wantedBearing) : undefined)
    ?? (wantedBearing ? undefined : items[0]);
  const bearing = pickBearing(alert?.component_id ?? wantedBearing, mine);
  const ts = one(sp.ts) ?? alert?.last_event_at;
  const keep = { view: view === "Active" ? undefined : view, priority: priority === "Any" ? undefined : priority };
  const at = (p: Record<string, string | undefined>) => urlWith("/app/alerts", {}, { ...keep, tab, alert: alert?.notification_id, bearing, ts: one(sp.ts), ...p });
  // The views pick their own snapshot when none is named: the last valid flagged one, not a signal-lost reading.
  const detailSp: SP = { ...sp, bearing };
  const wide = tab !== "summary";

  return (
    <>
      <PageHeader title="Alerts & Diagnosis">
        Every open alert, most urgent first. Select one to see what was found, how sure the evidence is, and what to do.
      </PageHeader>

      <div className={`mt-8 grid gap-8 ${wide ? "" : "xl:grid-cols-[22rem_minmax(0,1fr)]"}`}>
        {wide ? (
          <nav aria-label="Alerts by priority" className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted">Alert</span>
            {items.map((n) => (
              <a key={n.notification_id} href={urlWith("/app/alerts", {}, { ...keep, tab, alert: n.notification_id, bearing: n.component_id })} aria-current={n.notification_id === alert?.notification_id ? "true" : undefined}
                className={`inline-flex items-center gap-2 rounded-control border px-2.5 py-1.5 no-underline ${n.notification_id === alert?.notification_id ? "border-cool bg-cool-soft text-ink" : "border-rule-2 text-ink-2 hover:text-ink"}`}>
                <StatusChip level={LEVEL[n.priority]}>{n.priority}</StatusChip><span className="measured">{n.component_id}</span>
              </a>
            ))}
            <a href={urlWith("/app/alerts", {}, { ...keep, alert: alert?.notification_id, bearing })} className="ml-1 text-muted">Back to the alert list</a>
          </nav>
        ) : (
        <section aria-labelledby="alert-list">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 id="alert-list" className="text-lg">{view === "All" ? "All alerts" : "Needing attention"}</h2>
            <Segmented label="Which alerts" options={VIEWS} value={view} href={(v) => urlWith("/app/alerts", {}, { view: v === "Active" ? undefined : v, priority: keep.priority })} />
          </div>
          <div className="mb-3"><Segmented label="Priority" options={PRIORITIES} value={priority} href={(v) => urlWith("/app/alerts", {}, { view: keep.view, priority: v === "Any" ? undefined : v })} /></div>
          {!canList ? null : !list?.ok ? (
            <ErrorState error={list!.ok ? { kind: "error", message: "" } : list!.error} what="alerts" />
          ) : items.length === 0 ? (
            <div className="panel p-5 text-sm text-ink-2">{view === "Active" ? "Nothing needs attention right now." : "No alerts have been raised yet."}</div>
          ) : (
            <ol className="panel max-h-[40rem] divide-y divide-rule overflow-y-auto" aria-label="Alerts by priority">
              {items.map((n) => {
                const on = n.notification_id === alert?.notification_id;
                return (
                  <li key={n.notification_id}>
                    <a href={urlWith("/app/alerts", {}, { ...keep, tab, alert: n.notification_id, bearing: n.component_id })} aria-current={on ? "true" : undefined}
                      className={`block px-4 py-3 no-underline ${on ? "bg-cool-soft" : "hover:bg-paper-3"}`}>
                      <span className="flex flex-wrap items-center gap-2">
                        <StatusChip level={LEVEL[n.priority]}>{n.priority} {n.priority_label}</StatusChip>
                        <span className="measured text-sm text-ink">{n.component_id}</span>
                        {n.overdue && <StatusChip level="critical">Overdue</StatusChip>}
                      </span>
                      <span className="mt-1 block text-sm text-ink-2">{shortTitle(n.title)}</span>
                      <span className="mt-0.5 block text-xs text-muted">{STATUS[n.status] ?? n.status} · last seen <span className="measured">{dateTime(n.last_event_at)}</span></span>
                    </a>
                  </li>
                );
              })}
            </ol>
          )}
        </section>
        )}

        <section aria-labelledby="alert-detail" className="min-w-0">
          <h2 id="alert-detail" className="text-xl">
            {alert ? <>{alert.component_id}: {shortTitle(alert.title).toLowerCase()}</> : <>{bearing} diagnosis</>}
          </h2>
          <SectionTabs label="Alert detail" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: at({ tab: t.id }) }))} />
          {tab === "summary" && <AlertSummary me={me} n={alert} bearing={bearing} at={at} />}
          {tab === "evidence" && <Evidence sp={detailSp} bearing={bearing} mark={ts} />}
          {tab === "risk" && <RiskView sp={detailSp} />}
          {tab === "iso" && (
            <>
              {alert && <Recommendation n={alert} />}
              <IsoView sp={detailSp} />
            </>
          )}
        </section>
      </div>

      <TechnicalDetails title="How alert priority is set">
        <PriorityRules />
      </TechnicalDetails>
    </>
  );
}

function Recommendation({ n }: { n: Notification }) {
  return (
    <Callout level="info" title="Recommended action">
      {n.action}{n.respond_within_hours ? ` Respond within ${n.respond_within_hours} ${n.respond_within_hours === 1 ? "hour" : "hours"}.` : ""}{" "}
      <a href={`/app/maintenance?tab=reports&bearing=${n.component_id}`}>Write the incident report</a> for the full maintenance procedure with manual citations.
    </Callout>
  );
}

/** Summary: which component, what was detected, whether the signal can be trusted, how serious, what to do. */
async function AlertSummary({ me, n, bearing, at }: { me: Me; n?: Notification; bearing: string; at: (p: Record<string, string | undefined>) => string }) {
  const demo = await demoRequested();
  const fleet = await api<Fleet>("/fleet?alerts=0", { demo });
  const all = fleet.ok ? fleet.data.bearings.filter((b) => bearingsFor(me).includes(b.bearing_id)) : [];
  const b = all.find((x) => x.bearing_id === bearing);
  const lost = b ? b.signal_lost_tail > 0 : false;
  const clipped = b ? b.clipping_events > 0 : false;
  const rows: [string, React.ReactNode][] = [
    ["Affected component", <><span className="measured text-ink">{bearing}</span>, a Rexnord ZA-2115 spherical roller bearing on the IMS rig</>],
    ["What was detected", n ? n.message : b && b.reconstruction_error > b.threshold ? "Vibration pattern the model has not seen in healthy running." : "No open alert on this bearing."],
    ["Is the signal valid?", lost ? <><StatusChip level="unknown">Signal lost</StatusChip> on the last {b!.signal_lost_tail} snapshots; judged on the last valid one.</> : clipped ? <><StatusChip level="advisory">Valid, with clipping</StatusChip> {b!.clipping_events} snapshots hit the ±5 V sensor limit, so peaks are under-read.</> : <StatusChip level="ok">Valid</StatusChip>],
    ["Severity", <span key="s" className="flex flex-wrap items-center gap-2">
      {n && <StatusChip level={LEVEL[n.priority]}>{n.priority} {n.priority_label}</StatusChip>}
      {n && n.risk_score !== null ? <span className="text-ink-2">risk {num(n.risk_score, 0)} of 100 at the alert</span>
        : b && <StatusChip level={riskLevel(b.risk_level)}>{sentence(b.risk_level)} risk, {num(b.risk_score, 0)} of 100</StatusChip>}
      {b && <StatusChip level={zoneLevel(b.iso_zone)}>ISO {zoneText(b.iso_zone)} (estimated)</StatusChip>}
    </span>],
    ["What to do", n ? <>{n.action}{n.respond_within_hours ? <> <strong className="font-medium text-ink">Respond within {n.respond_within_hours} h.</strong></> : null}</> : "Nothing required."],
  ];
  return (
    <>
      {lost && <Callout title="Signal lost">The sensor reads near zero at the end of the run: the rig stopped or the sensor dropped out. Treat the latest readings as missing, not as healthy.</Callout>}
      {clipped && <Callout level="advisory" title="Sensor clipping">{b!.clipping_events} snapshots of {bearing} hit the data-acquisition limit. Clipped peaks are under-read, so the real vibration was at least this high.</Callout>}
      <dl className="panel mt-6 divide-y divide-rule">
        {rows.map(([k, v]) => (
          <div key={k} className="grid gap-1 px-5 py-3.5 sm:grid-cols-[11rem_minmax(0,1fr)] sm:gap-4">
            <dt className="text-sm text-muted">{k}</dt>
            <dd className="text-sm text-ink-2">{v}</dd>
          </div>
        ))}
      </dl>
      {n && (
        <div className="mt-4">
          <NotificationActions id={n.notification_id} status={n.status} title={`${n.priority} ${n.component_id}`} canManage={me.permissions.includes("notifications:manage")} />
        </div>
      )}
      {all.length > 0 && (
        <figure className="panel mt-6 px-3 pt-4 pb-3 sm:px-6">
          <RigDiagram title="Where the affected bearing sits on the rig"
            bearings={all.map((x) => ({ id: x.bearing_id, level: riskLevel(x.risk_level), status: healthWords(x), signalLost: x.signal_lost_tail > 0, selected: x.bearing_id === bearing, href: at({ bearing: x.bearing_id, alert: undefined, ts: undefined }) }))} />
          <figcaption className="mt-2 text-xs text-muted">The outlined housing is the one this alert is about; colours show each bearing&apos;s risk level.</figcaption>
        </figure>
      )}
      <div className="mt-6 flex flex-wrap gap-3 text-sm">
        {me.permissions.includes("telemetry:read") && <a className="btn" href={at({ tab: "evidence" })}>See the evidence</a>}
        {me.permissions.includes("recommendations:read") && <a className="btn" href={`/app/maintenance?tab=reports&bearing=${bearing}`}>Write incident report</a>}
      </div>
      {n && (
        <TechnicalDetails>
          <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-ink-2">{n.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          <p className="mt-3 text-xs text-muted">
            Opened <span className="measured">{dateTime(n.first_event_at)}</span>, last seen <span className="measured">{dateTime(n.last_event_at)}</span> UTC, {n.occurrences} {n.occurrences === 1 ? "reading" : "readings"}
            {n.risk_score !== null ? `. Risk score at the last reading ${num(n.risk_score, 1)}` : ""}
            {n.acknowledged_by ? `. Acknowledged by ${n.acknowledged_by}` : ""}
            {n.snoozed_until ? `. Snoozed until ${dateTime(n.snoozed_until)}` : ""}
            {n.delivered.length ? `. Sent to ${n.delivered.join(" and ")}` : ""}
            {n.backfilled ? ". Rebuilt from recorded history" : ""}
            {n.note ? `. ${n.note}` : ""}
          </p>
        </TechnicalDetails>
      )}
    </>
  );
}

/** Evidence & Trend: the whole run against the threshold, then the flagged snapshot itself. */
async function Evidence({ sp, bearing, mark }: { sp: SP; bearing: string; mark?: string }) {
  const demo = await demoRequested();
  const s = await api<Series>(`/bearings/${bearing}/series`, { demo });
  return (
    <>
      {s.ok && (
        <Section title="Anomaly trend">
          <figure className="panel px-3 pt-4 pb-3 sm:px-5">
            <ErrorTrace points={s.data.points} threshold={s.data.threshold} title={`${bearing}: model reconstruction error over the run`} height={300} width={900}
              marks={mark ? [{ at: mark, label: one(sp.ts) ? "This snapshot" : "Alert last seen" }] : []} />
            <figcaption className="px-2 pt-2">
              <ChartLegend items={["error", "threshold", "above", "clipping", "lost"]} />
              <p className="mt-1 text-xs text-muted">Below the dashed threshold line is normal behaviour; above it the model flags the snapshot as anomalous. Vertical axis: reconstruction error (log scale, no unit). Horizontal axis: time, UTC.</p>
            </figcaption>
          </figure>
        </Section>
      )}
      <InspectorView sp={sp} />
    </>
  );
}
