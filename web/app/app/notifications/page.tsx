import type { Metadata } from "next";
import { requirePermission } from "@/lib/auth";
import { NotificationActions } from "@/components/app/NotificationActions";
import { PageHeader, Section, Segmented, Stats } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, type NotificationList } from "@/lib/api";
import { dateTime, type Level } from "@/lib/format";

export const metadata: Metadata = { title: "Notifications" };
export const dynamic = "force-dynamic";

const LEVEL: Record<string, Level> = { P1: "critical", P2: "high", P3: "advisory", P4: "unknown" };
const STATUS: Record<string, string> = {
  OPEN: "Open", ACKNOWLEDGED: "Acknowledged", SNOOZED: "Snoozed", RESOLVED: "Resolved", SUPERSEDED: "Escalated",
};
const VIEWS = ["Active", "All"];
const PRIORITIES = ["Any", "P1", "P2", "P3", "P4"];

type Params = Promise<{ view?: string; priority?: string; bearing?: string }>;

export default async function NotificationsPage({ searchParams }: { searchParams: Params }) {
  const me = await requirePermission("notifications:read");
  const sp = await searchParams;
  const view = sp.view === "All" ? "All" : "Active";
  const priority = PRIORITIES.includes(sp.priority ?? "") ? sp.priority! : "Any";
  const q = new URLSearchParams({ status: view === "All" ? "all" : "active", limit: "200" });
  if (priority !== "Any") q.set("priority", priority);
  if (sp.bearing) q.set("bearing_id", sp.bearing);
  const res = await api<NotificationList>(`/notifications?${q}`);
  const href = (k: string, v: string) => {
    const n = new URLSearchParams({ view, priority, ...(sp.bearing ? { bearing: sp.bearing } : {}) });
    n.set(k, v);
    return `/app/notifications?${n}`;
  };

  const header = (
    <PageHeader title="Notifications">
      Alerts raised from the anomaly model, risk score and ISO zone, ranked by how fast someone has to act. One alert per bearing stays open and is updated until it clears or escalates.
    </PageHeader>
  );
  if (!res.ok) return <>{header}<div className="mt-8"><ErrorState error={res.error} what="notifications" /></div></>;
  const d = res.data;

  return (
    <>
      {header}
      <Stats
        items={(["P1", "P2", "P3", "P4"] as const).map((p) => ({
          label: `${p} ${d.priorities[p]?.label ?? ""}`.trim(),
          value: d.open_by_priority[p] ?? 0,
          note: d.priorities[p]?.respond_within_hours ? `respond within ${d.priorities[p].respond_within_hours} h` : "for the record",
        }))}
      />

      <Section title={view === "All" ? "All notifications" : "Needing attention"} note={`${d.items.length} shown`}>
        <div className="mb-4 flex flex-wrap gap-3">
          <Segmented label="Which notifications" options={VIEWS} value={view} href={(v) => href("view", v)} />
          <Segmented label="Priority" options={PRIORITIES} value={priority} href={(v) => href("priority", v)} />
        </div>

        {d.items.length === 0 ? (
          <div className="panel p-6 text-sm text-ink-2">
            {view === "Active" ? "Nothing needs attention. Every alert is resolved, or none has fired yet." : "No notifications yet. They are raised when readings are uploaded or replayed, or rebuilt from history with python -m services.notification_service."}
          </div>
        ) : (
          <ol className="panels">
            {d.items.map((n) => (
              <li key={n.notification_id} className="p-5">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusChip level={LEVEL[n.priority]}>{n.priority} {n.priority_label}</StatusChip>
                    <span className="text-sm text-ink-2">{STATUS[n.status] ?? n.status}</span>
                    {n.overdue && <StatusChip level="critical">Overdue</StatusChip>}
                    {n.backfilled && <span className="text-xs text-muted">Rebuilt from recorded history</span>}
                  </div>
                  <h3 className="mt-2 max-w-[90ch] text-base">
                    <a href={`/app/report?bearing=${n.component_id}`}>{n.component_id}</a>: {n.message}
                  </h3>
                  <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm text-ink-2">
                    {n.reasons.slice(0, 4).map((r) => <li key={r}>{r}</li>)}
                  </ul>
                  <p className="mt-2 text-xs text-muted">
                    Opened <span className="measured">{dateTime(n.first_event_at)}</span>, last seen <span className="measured">{dateTime(n.last_event_at)}</span> UTC, {n.occurrences} {n.occurrences === 1 ? "reading" : "readings"}
                    {n.respond_within_hours ? `. Respond within ${n.respond_within_hours} h` : ""}
                    {n.acknowledged_by ? `. Acknowledged by ${n.acknowledged_by}` : ""}
                    {n.snoozed_until ? `. Snoozed until ${dateTime(n.snoozed_until)}` : ""}
                    {n.delivered.length ? `. Sent to ${n.delivered.join(" and ")}` : ""}
                    {n.note ? `. ${n.note}` : ""}
                  </p>
                </div>
                <div className="mt-4">
                  <NotificationActions id={n.notification_id} status={n.status} title={`${n.priority} ${n.component_id}`} canManage={me.permissions.includes("notifications:manage")} />
                </div>
              </li>
            ))}
          </ol>
        )}
      </Section>

      <Section title="How priority is set">
        <table className="panel w-full text-sm">
          <thead className="text-left text-muted"><tr><th className="px-4 py-2 font-normal">Priority</th><th className="px-4 py-2 font-normal">Raised when</th><th className="px-4 py-2 font-normal">Respond</th></tr></thead>
          <tbody className="text-ink-2">
            <tr className="border-t border-rule"><td className="px-4 py-2"><StatusChip level="critical">P1 Critical</StatusChip></td><td className="px-4 py-2">Risk is critical, the estimated ISO zone is D, or the sensor clipped on a flagged reading</td><td className="measured px-4 py-2">1 h</td></tr>
            <tr className="border-t border-rule"><td className="px-4 py-2"><StatusChip level="high">P2 High</StatusChip></td><td className="px-4 py-2">Risk is high with 3 of the last 12 readings flagged, the estimated zone is C, or the signal is lost</td><td className="measured px-4 py-2">8 h</td></tr>
            <tr className="border-t border-rule"><td className="px-4 py-2"><StatusChip level="advisory">P3 Medium</StatusChip></td><td className="px-4 py-2">3 flagged readings in a row</td><td className="measured px-4 py-2">72 h</td></tr>
            <tr className="border-t border-rule"><td className="px-4 py-2"><StatusChip level="unknown">P4 Info</StatusChip></td><td className="px-4 py-2">A single reading over the threshold</td><td className="px-4 py-2">No deadline</td></tr>
          </tbody>
        </table>
        <p className="mt-2 text-xs text-muted">An alert clears after 6 normal readings in a row. New P1 and P2 alerts are also posted to a webhook when AUTOINFRA_NOTIFY_WEBHOOK is set.</p>
      </Section>
    </>
  );
}
