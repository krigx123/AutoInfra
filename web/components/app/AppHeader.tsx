import Link from "next/link";
import type { Health } from "@/lib/api";
import type { Me } from "@/lib/auth";
import { ROLE_LABEL } from "@/lib/auth";
import { AccountMenu } from "../auth/AccountMenu";
import { StatusChip } from "../StatusChip";

/** Top bar of every app page: what the data is, and whether the API and database answer. */
export function AppHeader({ health, apiUp, lastSnapshot, openAlerts, me }: { health: Health | null; apiUp: boolean; lastSnapshot: string | null; openAlerts: Record<string, number> | null; me: Me }) {
  const db = health?.database.ok;
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-rule px-6 py-3 text-sm lg:px-10">
      <p className="text-muted">
        {lastSnapshot ? <>Latest reading <span className="measured text-ink-2">{lastSnapshot}</span> UTC</> : "No readings yet"}
      </p>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        {openAlerts && <AlertBadge counts={openAlerts} />}
        <StatusChip level={apiUp ? "ok" : "unknown"}>{apiUp ? "API up" : "API down"}</StatusChip>
        <StatusChip level={!apiUp ? "unknown" : db ? "ok" : "critical"}>{!apiUp ? "Database unknown" : db ? "Database up" : "Database down"}</StatusChip>
        <AccountMenu name={me.full_name} email={me.email} role={ROLE_LABEL[me.role]} assets={me.scoped ? me.assigned_assets : null} />
      </div>
    </div>
  );
}

/** Open notifications by priority, linking to the notification centre. Silent when nothing is open. */
function AlertBadge({ counts }: { counts: Record<string, number> }) {
  const p1 = counts.P1 ?? 0, p2 = counts.P2 ?? 0;
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const level = p1 ? "critical" : p2 ? "high" : total ? "advisory" : "ok";
  const text = total === 0 ? "No open alerts" : [p1 && `${p1} P1`, p2 && `${p2} P2`, total - p1 - p2 > 0 && `${total - p1 - p2} lower`].filter(Boolean).join(", ") + " open";
  return (
    <Link href="/app/notifications" className="no-underline" aria-label={`Notifications: ${text}`}>
      <StatusChip level={level}>{text}</StatusChip>
    </Link>
  );
}
