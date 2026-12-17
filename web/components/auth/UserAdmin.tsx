"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CSRF_HEADERS } from "@/lib/csrf";

export type AdminUser = {
  user_id: string; full_name: string; email: string; role: "ADMIN" | "ENGINEER" | "TECHNICIAN";
  is_active: boolean; assigned_assets: string[]; last_login_at: string | null; created_at: string | null;
};

const ROLES = [["ADMIN", "Administrator"], ["ENGINEER", "Engineer"], ["TECHNICIAN", "Technician"]] as const;
type Msg = { kind: "ok" | "error"; text: string } | null;

async function call(path: string, method: "POST" | "PATCH", body: unknown): Promise<{ ok: boolean; detail: string; data?: unknown }> {
  try {
    const res = await fetch(`/api${path}`, { method, headers: { "content-type": "application/json", ...CSRF_HEADERS }, body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : Array.isArray(data.detail) ? "Check the fields and try again." : `The API answered ${res.status}.`;
    return { ok: res.ok, detail, data };
  } catch {
    return { ok: false, detail: "The API is not reachable." };
  }
}

/**
 * True once React has hydrated. Until then a click on submit would fall back to a
 * native GET and put the typed password in the URL, so the submit buttons stay disabled.
 */
function useHydrated() {
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);
  return ready;
}

function AssetPicker({ name, assets, selected, disabled }: { name: string; assets: string[]; selected: string[]; disabled?: boolean }) {
  return (
    <fieldset disabled={disabled} className="flex flex-wrap gap-x-4 gap-y-1">
      <legend className="sr-only">Assigned bearings</legend>
      {assets.map((a) => (
        <label key={a} className="flex items-center gap-1.5 text-sm text-ink">
          <input type="checkbox" name={name} value={a} defaultChecked={selected.includes(a)} className="accent-[var(--color-cool)]" />
          <span className="measured">{a}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** Create an account. The administrator sets the first password and hands it over out of band. */
export function CreateUserForm({ assets }: { assets: string[] }) {
  const router = useRouter();
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);
  const [role, setRole] = useState("TECHNICIAN");
  const ready = useHydrated();

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    setBusy(true);
    const r = await call("/admin/users", "POST", {
      full_name: String(f.get("full_name") ?? ""), email: String(f.get("email") ?? ""), password: String(f.get("password") ?? ""),
      role, assigned_assets: role === "TECHNICIAN" ? f.getAll("assets").map(String) : [],
    });
    setBusy(false);
    if (!r.ok) return setMsg({ kind: "error", text: r.detail });
    form.reset();
    setMsg({ kind: "ok", text: "Account created. Give the person their password in person or by another secure channel." });
    router.refresh();
  }

  return (
    <form method="post" onSubmit={submit} className="panel grid gap-5 p-6 md:grid-cols-2" aria-label="Create a user">
      <label className="block"><span className="mb-1.5 block text-sm text-ink-2">Full name</span>
        <input name="full_name" required maxLength={150} className="input w-full" autoComplete="off" disabled={busy} /></label>
      <label className="block"><span className="mb-1.5 block text-sm text-ink-2">Email</span>
        <input name="email" type="email" required className="input w-full" autoComplete="off" disabled={busy} /></label>
      <label className="block"><span className="mb-1.5 block text-sm text-ink-2">Initial password</span>
        <input name="password" type="password" required minLength={12} maxLength={128} className="input w-full" autoComplete="new-password" disabled={busy} />
        <span className="mt-1.5 block text-xs text-muted">At least 12 characters with a letter and a digit, not containing the name or email.</span></label>
      <label className="block"><span className="mb-1.5 block text-sm text-ink-2">Role</span>
        <select name="role" value={role} onChange={(e) => setRole(e.target.value)} className="input w-full" disabled={busy}>
          {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select></label>
      {role === "TECHNICIAN" && (
        <div className="md:col-span-2"><p className="mb-1.5 text-sm text-ink-2">Assigned bearings</p><AssetPicker name="assets" assets={assets} selected={[]} disabled={busy} /></div>
      )}
      <div className="flex flex-wrap items-center gap-4 md:col-span-2" aria-live="polite">
        <button type="submit" className="btn btn-primary" disabled={busy || !ready}>{busy ? "Creating…" : "Create user"}</button>
        {msg && <p role={msg.kind === "error" ? "alert" : undefined} className={`text-sm ${msg.kind === "error" ? "text-critical" : "text-ok"}`}>{msg.text}</p>}
      </div>
    </form>
  );
}

/** One account: role, status, assignments and password reset. */
export function UserRow({ user, assets, isSelf }: { user: AdminUser; assets: string[]; isSelf: boolean }) {
  const router = useRouter();
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);
  const ready = useHydrated();

  async function patch(body: Record<string, unknown>, ok: string) {
    setBusy(true);
    const r = await call(`/admin/users/${user.user_id}`, "PATCH", body);
    setBusy(false);
    setMsg(r.ok ? { kind: "ok", text: ok } : { kind: "error", text: r.detail });
    if (r.ok) router.refresh();
  }

  async function reset(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const pw = String(new FormData(form).get("new_password") ?? "");
    setBusy(true);
    const r = await call(`/admin/users/${user.user_id}/password`, "POST", { new_password: pw });
    setBusy(false);
    if (r.ok) form.reset();
    setMsg(r.ok ? { kind: "ok", text: "Password set. Their open sessions were signed out." } : { kind: "error", text: r.detail });
  }

  function saveAssets(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    patch({ assigned_assets: new FormData(e.currentTarget).getAll(`assets-${user.user_id}`).map(String) }, "Assignments saved.");
  }

  return (
    <li className="panel p-5" aria-label={`${user.full_name}, ${user.email}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-ink">{user.full_name}{isSelf && <span className="text-muted"> (you)</span>}</p>
          <p className="measured text-xs text-muted">{user.email}</p>
        </div>
        <p className={`text-sm ${user.is_active ? "text-ok" : "text-muted"}`}>{user.is_active ? "Active" : "Deactivated"}</p>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm text-ink-2">Role
          <select aria-label={`Role of ${user.email}`} defaultValue={user.role} disabled={busy || isSelf} className="input h-9"
                  onChange={(e) => patch({ role: e.target.value }, "Role changed. Their open sessions were signed out.")}>
            {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        {!isSelf && (user.is_active
          ? <button type="button" className="btn" disabled={busy} onClick={() => patch({ is_active: false }, "Deactivated. Their sessions ended.")}>Deactivate</button>
          : <button type="button" className="btn" disabled={busy} onClick={() => patch({ is_active: true }, "Reactivated.")}>Reactivate</button>)}
        <form method="post" onSubmit={reset} className="flex flex-wrap items-center gap-2">
          <label className="sr-only" htmlFor={`pw-${user.user_id}`}>New password for {user.email}</label>
          <input id={`pw-${user.user_id}`} name="new_password" type="password" required minLength={12} maxLength={128} placeholder="New password" className="input h-9 w-44" autoComplete="new-password" disabled={busy} />
          <button type="submit" className="btn" disabled={busy || !ready}>Set password</button>
        </form>
      </div>
      {user.role === "TECHNICIAN" && (
        <form method="post" onSubmit={saveAssets} className="mt-4 flex flex-wrap items-center gap-4">
          <span className="text-sm text-ink-2">Assigned bearings</span>
          <AssetPicker name={`assets-${user.user_id}`} assets={assets} selected={user.assigned_assets} disabled={busy} />
          <button type="submit" className="btn" disabled={busy || !ready}>Save assignments</button>
        </form>
      )}
      <p aria-live="polite" className="mt-3 min-h-5 text-sm">
        {msg && <span role={msg.kind === "error" ? "alert" : undefined} className={msg.kind === "error" ? "text-critical" : "text-ok"}>{msg.text}</span>}
      </p>
    </li>
  );
}
