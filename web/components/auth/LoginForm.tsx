"use client";

import { useState } from "react";

type State = { kind: "idle" } | { kind: "sending" } | { kind: "error"; message: string };

/** Only same-site paths are followed after sign-in, so ?next= cannot send anyone to another site. */
function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/app/overview";
}

export function LoginForm({ next }: { next: string | null }) {
  const [state, setState] = useState<State>({ kind: "idle" });

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setState({ kind: "sending" });
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email: String(f.get("email") ?? ""), password: String(f.get("password") ?? "") }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = typeof body.detail === "string" ? body.detail : res.status === 503 ? "The database is not reachable." : `The API answered ${res.status}.`;
        setState({ kind: "error", message: msg });
        return;
      }
      // A full page load, so every server component re-reads the session.
      window.location.assign(safeNext(next));
    } catch {
      setState({ kind: "error", message: "The API is not reachable. Start it with python scripts/run_app.py." });
    }
  }

  const busy = state.kind === "sending";
  return (
    <form onSubmit={submit} className="panel grid gap-5 p-6" aria-describedby="login-status">
      <label className="block">
        <span className="mb-1.5 block text-sm text-ink-2">Email</span>
        <input name="email" type="email" required autoComplete="username" className="input w-full" disabled={busy} />
      </label>
      <label className="block">
        <span className="mb-1.5 block text-sm text-ink-2">Password</span>
        <input name="password" type="password" required autoComplete="current-password" className="input w-full" disabled={busy} />
      </label>
      <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      <p id="login-status" aria-live="polite" className="min-h-5 text-sm">
        {state.kind === "error" && <span role="alert" className="text-critical">{state.message}</span>}
      </p>
    </form>
  );
}
