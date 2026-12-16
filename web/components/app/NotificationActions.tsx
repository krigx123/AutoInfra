"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

type Action = "acknowledge" | "snooze" | "resolve" | "reopen";
type State = { kind: "idle" } | { kind: "sending" } | { kind: "error"; message: string };

/** Acknowledge, snooze, resolve or reopen one notification. The page re-reads the list after each action. */
export function NotificationActions({ id, status, title }: { id: string; status: string; title: string }) {
  const router = useRouter();
  const [state, setState] = useState<State>({ kind: "idle" });
  const [name, setName] = useState("");
  const closed = status === "RESOLVED" || status === "SUPERSEDED";

  async function send(action: Action, extra: Record<string, unknown> = {}) {
    if (action === "acknowledge" && !name.trim()) {
      setState({ kind: "error", message: "Enter your name or ID to acknowledge." });
      return;
    }
    setState({ kind: "sending" });
    try {
      const res = await fetch(`/api/notifications/${id}/action`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ action, user: name.trim() || null, ...extra }),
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
        <>
          <label className="sr-only" htmlFor={`who-${id}`}>Your name or ID</label>
          <input id={`who-${id}`} value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name or ID" className="input h-9 w-40" autoComplete="off" />
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => send("acknowledge")} aria-label={`Acknowledge: ${title}`}>Acknowledge</button>
        </>
      )}
      <button type="button" className="btn" disabled={busy} onClick={() => send("snooze", { snooze_hours: 8 })} aria-label={`Snooze 8 hours: ${title}`}>Snooze 8 h</button>
      <button type="button" className="btn" disabled={busy} onClick={() => send("resolve")} aria-label={`Resolve: ${title}`}>Resolve</button>
      <span aria-live="polite" className="text-sm">
        {busy && <span className="text-muted">Saving</span>}
        {state.kind === "error" && <span role="alert" className="text-critical">{state.message}</span>}
      </span>
    </div>
  );
}
