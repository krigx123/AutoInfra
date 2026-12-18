"use client";

import { CSRF_HEADERS } from "@/lib/csrf";
import { useRouter } from "next/navigation";
import { useState } from "react";

type Action = "acknowledge" | "snooze" | "resolve" | "reopen";
type State = { kind: "idle" } | { kind: "sending" } | { kind: "error"; message: string };

/** Acknowledge, snooze, resolve or reopen one notification. The page re-reads the list after each action. */
export function NotificationActions({ id, status, title, canManage }: { id: string; status: string; title: string; canManage: boolean }) {
  const router = useRouter();
  const [state, setState] = useState<State>({ kind: "idle" });
  const closed = status === "RESOLVED" || status === "SUPERSEDED";

  async function send(action: Action, extra: Record<string, unknown> = {}) {
    setState({ kind: "sending" });
    try {
      const res = await fetch(`/api/notifications/${id}/action`, {
        method: "POST",
        headers: { "content-type": "application/json", ...CSRF_HEADERS },
        body: JSON.stringify({ action, ...extra }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setState({ kind: "error", message: typeof body.detail === "string" ? body.detail : `The API answered ${res.status}.` });
        return;
      }
      setState({ kind: "idle" });
      router.refresh();
    } catch {
      setState({ kind: "error", message: "The API is not reachable." });
    }
  }

  const busy = state.kind === "sending";
  if (closed) {
    if (!canManage) return null;
    return (
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn" disabled={busy} onClick={() => send("reopen")} aria-label={`Reopen: ${title}`}>Reopen</button>
        {state.kind === "error" && <p role="alert" className="text-sm text-critical">{state.message}</p>}
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      {status !== "ACKNOWLEDGED" && (
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => send("acknowledge")} aria-label={`Acknowledge: ${title}`}>Acknowledge</button>
      )}
      {canManage && (status === "ACKNOWLEDGED" || status === "SNOOZED") && (
        // the API's reopen action: back to OPEN, so it counts in the header again
        <button type="button" className="btn" disabled={busy} onClick={() => send("reopen")} aria-label={`${status === "SNOOZED" ? "Unsnooze" : "Undo acknowledge"}: ${title}`}>{status === "SNOOZED" ? "Unsnooze" : "Undo acknowledge"}</button>
      )}
      {canManage && (
        <>
          <button type="button" className="btn" disabled={busy} onClick={() => send("snooze", { snooze_hours: 8 })} aria-label={`Snooze 8 hours: ${title}`}>Snooze 8 h</button>
          <button type="button" className="btn" disabled={busy} onClick={() => send("resolve")} aria-label={`Resolve: ${title}`}>Resolve</button>
        </>
      )}
      <span aria-live="polite" className="text-sm">
        {busy && <span className="text-muted">Saving</span>}
        {state.kind === "error" && <span role="alert" className="text-critical">{state.message}</span>}
      </span>
    </div>
  );
}
