"use client";

import { useState } from "react";
import { CSRF_HEADERS } from "@/lib/csrf";

/** Who is signed in, their role, and sign out. A disclosure button; Escape closes it. */
export function AccountMenu({ name, email, role, assets }: { name: string; email: string; role: string; assets: string[] | null }) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);

  async function signOut() {
    setBusy(true);
    try {
      await fetch("/api/auth/logout", { method: "POST", headers: CSRF_HEADERS });
    } finally {
      window.location.assign("/login");
    }
  }

  return (
    <div className="relative" onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      <button type="button" className="btn" aria-expanded={open} aria-controls="account-menu" aria-label={`Account: ${name}, ${role}`} onClick={() => setOpen((o) => !o)}>
        <span className="max-w-[14ch] truncate">{name}</span>
        <span className="text-muted">· {role}</span>
      </button>
      <div id="account-menu" hidden={!open} className="panel absolute right-0 z-40 mt-2 w-72 p-4 text-sm shadow-lg">
        <p className="text-ink">{name}</p>
        <p className="measured text-xs text-muted">{email}</p>
        <p className="mt-2 text-ink-2">Role: {role}</p>
        {assets && <p className="mt-1 text-ink-2">Assigned: {assets.length ? assets.join(", ") : "none yet"}</p>}
        <button type="button" className="btn mt-4 w-full" onClick={signOut} disabled={busy}>{busy ? "Signing out…" : "Sign out"}</button>
      </div>
    </div>
  );
}
