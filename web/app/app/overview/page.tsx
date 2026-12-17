import type { Metadata } from "next";
import Link from "next/link";
import { Callout, PageHeader, Section, SummaryCard } from "@/components/app/Page";
import { LEVEL, shortTitle } from "@/components/alerts/AlertParts";
import { artFor, VIEW } from "@/components/industrial/MachineArt";
import { RigDiagram } from "@/components/machines/RigDiagram";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { healthWords, mostAtRisk } from "@/components/views/RigView";
import { api, demoRequested, type Fleet, type NotificationList } from "@/lib/api";
import { bearingsFor, requirePermission } from "@/lib/auth";
import { dateTime, num, riskLevel, sentence } from "@/lib/format";
import { statusLevel, statusWord, type Facility } from "@/lib/industrial";

export const metadata: Metadata = { title: "Overview" };
export const dynamic = "force-dynamic";

/** The first screen: is anything wrong, where, how serious, and what to open next. */
export default async function OverviewPage() {
  const me = await requirePermission("fleet:read");
  const demo = await demoRequested();
  const canAlerts = me.permissions.includes("notifications:read");
  const [fleet, alerts, fac] = await Promise.all([
    api<Fleet>("/fleet?alerts=0", { demo }),
    canAlerts ? api<NotificationList>("/notifications?status=active&limit=20") : Promise.resolve(null),
    api<Facility>("/industrial/facility", { demo }),
  ]);
  const header = (
    <PageHeader title="Overview">
      The condition of every monitored bearing at a glance, the most urgent alert, and where to go next.
    </PageHeader>
  );
  if (!fleet.ok) return <>{header}<div className="mt-8"><ErrorState error={fleet.error} what="telemetry" /></div></>;

  const mine = bearingsFor(me);
  const bearings = fleet.data.bearings.filter((b) => mine.includes(b.bearing_id));
  const attention = bearings.filter((b) => b.risk_level === "HIGH" || b.risk_level === "CRITICAL");
  const worst = mostAtRisk(bearings);
  const lost = bearings.filter((b) => b.signal_lost_tail > 0);
  const open = alerts?.ok ? alerts.data.open_by_priority : null;
  const urgent = open ? (open.P1 ?? 0) + (open.P2 ?? 0) : null;
  const top = alerts?.ok ? alerts.data.items[0] : undefined;
  const assessed = bearings[0]?.assessed_at;
  const status = !worst ? ["unknown", "No data"] as const
    : worst.risk_level === "CRITICAL" ? ["critical", "Action needed"] as const
    : worst.risk_level === "HIGH" ? ["high", "Attention needed"] as const
    : worst.risk_level === "MEDIUM" ? ["advisory", "Watch"] as const
    : ["ok", "Healthy"] as const;

  return (
    <>
      {header}
      <dl className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard label="Fleet status" tone={status[0]} plain value={status[1]} note={worst ? `Worst: ${worst.bearing_id}, ${sentence(worst.risk_level).toLowerCase()} risk` : undefined} href="/app/machines" />
        <SummaryCard label="Bearings needing attention" tone={attention.length ? "high" : "ok"} value={<>{attention.length} <span className="text-base text-muted">of {bearings.length}</span></>} note="High or critical risk" href="/app/machines" />
        {urgent !== null && <SummaryCard label="High-priority alerts" tone={urgent ? "critical" : "ok"} value={urgent} note="Open P1 and P2 alerts" href="/app/alerts" />}
        <SummaryCard label="Latest valid reading" plain value={assessed ? dateTime(assessed) : "n/a"} note={lost.length ? "UTC. Signal lost after this reading" : "UTC, IMS bearing rig"} tone={lost.length ? "unknown" : "neutral"} />
      </dl>

      {lost.length > 0 && (
        <Callout title={`Signal lost on the last ${lost[0].signal_lost_tail} snapshots`}>
          The sensors read near zero at the end of the recording: the rig stopped or the sensors dropped out. Health is judged on the last valid reading.
        </Callout>
      )}

      {top && (
        <Section title="Most important alert">
          <div className="panel flex flex-wrap items-start justify-between gap-4 p-5">
            <div className="min-w-0 max-w-3xl">
              <p className="flex flex-wrap items-center gap-2">
                <StatusChip level={LEVEL[top.priority]}>{top.priority} {top.priority_label}</StatusChip>
                <span className="measured text-ink">{top.component_id}</span>
                {top.overdue && <StatusChip level="critical">Overdue</StatusChip>}
              </p>
              <p className="mt-2 text-lg text-ink">{shortTitle(top.title)}</p>
              <p className="mt-1 text-sm text-ink-2">{top.message}{top.respond_within_hours ? ` Respond within ${top.respond_within_hours} h.` : ""}</p>
            </div>
            <a href={`/app/alerts?alert=${encodeURIComponent(top.notification_id)}&bearing=${top.component_id}`} className="btn btn-primary">Open diagnosis</a>
          </div>
        </Section>
      )}

      <Section title="IMS bearing rig" note="Real recorded run-to-failure data (NASA IMS Test 2)">
        <figure className="panel px-3 pt-4 pb-3 sm:px-6">
          <RigDiagram title="Health of each bearing on the IMS rig"
            bearings={bearings.map((b) => ({ id: b.bearing_id, level: riskLevel(b.risk_level), status: healthWords(b), signalLost: b.signal_lost_tail > 0, href: `/app/machines?tab=rig&bearing=${b.bearing_id}#bearing` }))} />
          <figcaption className="mt-2 text-xs text-muted">Colour shows each bearing&apos;s risk level. Select a bearing for its health and trend.</figcaption>
        </figure>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {bearings.map((b) => (
            <li key={b.bearing_id} className="panel flex items-center justify-between gap-3 px-4 py-3">
              <div>
                <h3 className="measured text-base font-normal"><Link href={`/app/machines?tab=rig&bearing=${b.bearing_id}#bearing`} className="no-underline">{b.bearing_id}</Link></h3>
                <p className="text-xs text-muted">Risk {num(b.risk_score, 0)} of 100</p>
              </div>
              <StatusChip level={riskLevel(b.risk_level)}>{healthWords(b)}</StatusChip>
            </li>
          ))}
        </ul>
      </Section>

      {fac.ok && fac.data.machines.length > 0 && (
        <Section title="Industrial demonstration plant" note={`Demonstration data: ${fac.data.origins.real_public_dataset.sensors} sensors replay public recordings, ${fac.data.origins.synthetic.sensors} are synthetic`}>
          <ul className="grid gap-3 md:grid-cols-3">
            {fac.data.machines.map((m) => (
              <li key={m.machine_id}>
                <a href={`/app/machines?tab=plant&machine=${m.machine_id}#twin`} className="panel flex items-center gap-4 p-4 no-underline hover:border-muted">
                  <div className="w-28 shrink-0" aria-hidden="true"><MachineThumb type={m.type} /></div>
                  <div className="min-w-0">
                    <p className="text-ink">{m.name}</p>
                    <p className="measured text-xs text-muted">{m.machine_id}</p>
                    <p className="mt-2"><StatusChip level={statusLevel(m.status)}>{statusWord(m.status)}</StatusChip></p>
                  </div>
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">A separate demonstration; its readings are never added to the IMS rig figures above.</p>
        </Section>
      )}

      <Section title="How AutoInfra helps">
        <ol className="grid gap-3 md:grid-cols-4">
          {[
            ["Detect", "An autoencoder learns healthy vibration and flags snapshots it cannot rebuild.", "/app/machines"],
            ["Diagnose", "Each alert shows the evidence, a risk score and the ISO 10816-3 severity zone.", "/app/alerts"],
            ["Act", "An incident report cites the maintenance manuals and ends in a technician's sign-off.", "/app/maintenance"],
            ["Verify", "The detector is tested offline on seven public datasets against six other models.", "/app/evaluation"],
          ].map(([t, d, h], i) => (
            <li key={t} className="panel p-4">
              <p className="text-sm text-muted">{i + 1}</p>
              <p className="mt-1 text-ink"><a href={h} className="no-underline hover:underline">{t}</a></p>
              <p className="mt-1 text-sm text-ink-2">{d}</p>
            </li>
          ))}
        </ol>
      </Section>
    </>
  );
}

function MachineThumb({ type }: { type: string }) {
  const art = artFor(type);
  if (!art) return null;
  return <svg viewBox={`0 0 ${VIEW.w} ${VIEW.h}`} className="h-auto w-full"><art.Drawing /></svg>;
}
