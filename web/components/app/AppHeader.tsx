import type { Health } from "@/lib/api";
import { StatusChip } from "../StatusChip";

/** Top bar of every app page: what the data is, and whether the API and database answer. */
export function AppHeader({ health, apiUp, lastSnapshot }: { health: Health | null; apiUp: boolean; lastSnapshot: string | null }) {
  const db = health?.database.ok;
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-rule px-6 py-3 text-sm lg:px-10">
      <p className="text-muted">
        Recorded run, replayed{lastSnapshot && <>. Last snapshot <span className="measured text-ink-2">{lastSnapshot}</span> UTC</>}
      </p>
      <div className="ml-auto flex items-center gap-2">
        <StatusChip level={apiUp ? "ok" : "unknown"}>{apiUp ? "API up" : "API down"}</StatusChip>
        <StatusChip level={!apiUp ? "unknown" : db ? "ok" : "critical"}>{!apiUp ? "Database unknown" : db ? "Database up" : "Database down"}</StatusChip>
      </div>
    </div>
  );
}
