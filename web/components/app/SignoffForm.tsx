"use client";

import { CSRF_HEADERS } from "@/lib/csrf";
import { useState } from "react";

const OUTCOMES = [
  { label: "Fault confirmed", type: "CONFIRMED_FAULT", confirmed: true },
  { label: "No fault found", type: "FALSE_POSITIVE_CLEARED", confirmed: false },
  { label: "Not yet inspected", type: "PENDING_INSPECTION", confirmed: false },
];

type State = { kind: "idle" } | { kind: "sending" } | { kind: "done"; id: string } | { kind: "error"; message: string };

export function SignoffForm({ bearing, timestamp, disabledReason, signer }: { bearing: string; timestamp: string; disabledReason?: string; signer: string }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const disabled = Boolean(disabledReason) || state.kind === "sending" || state.kind === "done";

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const outcome = OUTCOMES.find((o) => o.type === f.get("outcome")) ?? OUTCOMES[2];
    setState({ kind: "sending" });
    try {
      const res = await fetch("/api/signoff", {
        method: "POST",
        headers: { "content-type": "application/json", ...CSRF_HEADERS },
        body: JSON.stringify({
          machine_id: "IMS-RIG-01",
          component_id: bearing,
          technician_id: String(f.get("technician") ?? "").trim() || null,
          action_taken: String(f.get("action") ?? "").trim(),
          confirmed_fault: outcome.confirmed,
          event_timestamp: timestamp,
          maintenance_type: outcome.type,
        }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = typeof body.detail === "string" ? body.detail : res.status === 503 ? "The database is not reachable. Start PostgreSQL and try again." : `The API answered ${res.status}.`;
        setState({ kind: "error", message: detail });
        return;
      }
      setState({ kind: "done", id: body.maintenance_id });
    } catch {
      setState({ kind: "error", message: "The API is not reachable. Start it with python scripts/run_app.py." });
    }
  }

  return (
    <form onSubmit={submit} className="panel grid gap-5 p-6 md:grid-cols-2">
      {disabledReason && <p role="note" className="text-sm text-ink-2 md:col-span-2">{disabledReason}</p>}
      <label className="block">
        <span className="mb-1.5 block text-sm text-ink-2">Badge or employee ID (optional)</span>
        <input name="technician" maxLength={60} disabled={disabled} className="input w-full" autoComplete="off" />
        <span className="mt-1.5 block text-xs text-muted">Signing as <span className="text-ink-2">{signer}</span>; the record names your account.</span>
      </label>
      <fieldset disabled={disabled}>
        <legend className="mb-1.5 text-sm text-ink-2">Outcome</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {OUTCOMES.map((o, i) => (
            <label key={o.type} className="flex items-center gap-2 text-sm text-ink">
              <input type="radio" name="outcome" value={o.type} defaultChecked={i === 2} className="accent-[var(--color-cool)]" />
              {o.label}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="block md:col-span-2">
        <span className="mb-1.5 block text-sm text-ink-2">What you did</span>
        <textarea name="action" required minLength={3} rows={3} disabled={disabled} className="input min-h-24 w-full py-2" placeholder="Opened the housing, found flaking on the outer race, replaced the bearing." />
      </label>
      <div className="flex flex-wrap items-center gap-4 md:col-span-2" aria-live="polite">
        <button type="submit" className="btn btn-primary" disabled={disabled}>{state.kind === "sending" ? "Signing off…" : "Sign off"}</button>
        {state.kind === "done" && <p className="text-sm text-ok">Signed off. Record <span className="measured">{state.id}</span> saved to the maintenance log.</p>}
        {state.kind === "error" && <p className="text-sm text-critical">{state.message}</p>}
      </div>
    </form>
  );
}
