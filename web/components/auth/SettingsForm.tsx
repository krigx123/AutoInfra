"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { CSRF_HEADERS } from "@/lib/csrf";

export type Setting = { value: unknown; default: unknown; description: string };

/** One application setting: a switch for booleans, a text field for strings. */
export function SettingField({ name, setting }: { name: string; setting: Setting }) {
  const router = useRouter();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(value: unknown) {
    const res = await fetch(`/api/admin/settings/${name}`, { method: "PUT", headers: { "content-type": "application/json", ...CSRF_HEADERS }, body: JSON.stringify({ value }) }).catch(() => null);
    const body = res ? await res.json().catch(() => ({})) : {};
    setMsg(res?.ok ? { ok: true, text: "Saved." } : { ok: false, text: typeof body.detail === "string" ? body.detail : "Not saved." });
    if (res?.ok) router.refresh();
  }

  return (
    <li className="panel p-5">
      <p className="measured text-sm text-ink">{name}</p>
      <p className="mt-1 text-sm text-muted">{setting.description}</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {typeof setting.default === "boolean" ? (
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" defaultChecked={Boolean(setting.value)} onChange={(e) => save(e.target.checked)} className="accent-[var(--color-cool)]" />
            {Boolean(setting.value) ? "On" : "Off"}
          </label>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); save(String(new FormData(e.currentTarget).get("v") ?? "")); }} className="flex gap-2">
            <label className="sr-only" htmlFor={`s-${name}`}>{name}</label>
            <input id={`s-${name}`} name="v" defaultValue={String(setting.value ?? "")} maxLength={200} className="input h-9 w-64" />
            <button className="btn" type="submit">Save</button>
          </form>
        )}
        <span className="text-xs text-muted">Default: <span className="measured">{String(setting.default)}</span></span>
        {msg && <span role={msg.ok ? undefined : "alert"} className={`text-sm ${msg.ok ? "text-ok" : "text-critical"}`}>{msg.text}</span>}
      </div>
    </li>
  );
}
