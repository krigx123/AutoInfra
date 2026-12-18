// Server-side session helpers. The API is the authority: these only decide what to render or where to redirect.
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { api } from "./api";

export type Me = {
  user_id: string;
  full_name: string;
  email: string;
  role: "ADMIN" | "ENGINEER" | "TECHNICIAN";
  permissions: string[];
  assigned_assets: string[];
  scoped: boolean;
  session_expires_at: string | null;
};

/** The signed-in user, or null (no session, expired, revoked, or the API is down). */
export async function getMe(): Promise<Me | null> {
  const r = await api<Me>("/auth/me");
  return r.ok ? r.data : null;
}

async function currentPath(): Promise<string> {
  return (await headers()).get("x-autoinfra-path") ?? "/app/fleet";
}

/** The signed-in user; otherwise redirect to the sign-in page, coming back here afterwards. */
export async function requireUser(): Promise<Me> {
  const me = await getMe();
  if (!me) redirect(`/login?next=${encodeURIComponent(await currentPath())}`);
  return me;
}

/** The signed-in user if they hold the permission; otherwise the access-denied page. */
export async function requirePermission(permission: string): Promise<Me> {
  const me = await requireUser();
  if (!me.permissions.includes(permission)) redirect(`/access-denied?need=${encodeURIComponent(permission)}&from=${encodeURIComponent(await currentPath())}`);
  return me;
}

export const ALL_BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"];

/** The bearings this user may open: technicians see only their assigned ones. */
export function bearingsFor(me: Me): string[] {
  return me.scoped ? ALL_BEARINGS.filter((b) => me.assigned_assets.includes(b)) : ALL_BEARINGS;
}

export const ROLE_LABEL: Record<Me["role"], string> = { ADMIN: "Administrator", ENGINEER: "Engineer", TECHNICIAN: "Technician" };
