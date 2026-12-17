import { Section } from "@/components/app/Page";
import { StatusChip } from "@/components/StatusChip";
import type { Level } from "@/lib/format";


export const LEVEL: Record<string, Level> = { P1: "critical", P2: "high", P3: "advisory", P4: "unknown" };
export const STATUS: Record<string, string> = {
  OPEN: "Open", ACKNOWLEDGED: "Acknowledged", SNOOZED: "Snoozed", RESOLVED: "Resolved", SUPERSEDED: "Escalated",
};
/** Alert titles repeat the priority and bearing ("P1 Critical: BRG-01, critical risk"); where those are shown beside it, keep the rest. */
export function shortTitle(title: string): string {
  const rest = title.replace(/^P\d\s+\w+:\s*[A-Z0-9-]+,\s*/, "");
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

/** "Zone C" or "C" from the API, always shown as "Zone C". */
export const zoneText = (z: string) => (z.toLowerCase().startsWith("zone") ? z : `Zone ${z}`);

export const VIEWS = ["Active", "All"];
export const PRIORITIES = ["Any", "P1", "P2", "P3", "P4"];


/** The rules that set an alert's priority (services/notification_service). */
export function PriorityRules() {
  return (
    <>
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
