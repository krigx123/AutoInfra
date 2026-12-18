import { requirePermission, requireUser, type Me } from "@/lib/auth";
import { allowedTabs, section, type TabDef } from "@/lib/routes";
import { one } from "@/lib/api";

/**
 * Resolves the tab of a consolidated section for the signed-in user.
 * A tab named in the URL that the user may not open goes to the access-denied page, exactly as
 * the old one-page-per-tool route did; with no tab named, the first tab the user may open is shown.
 */
export async function pickTab(sectionId: string, sp: Record<string, string | string[] | undefined>, fallback?: string): Promise<{ me: Me; tab: string; tabs: TabDef[] }> {
  const s = section(sectionId);
  const me = await requireUser();
  const tabs = allowedTabs(s, me.permissions);
  const asked = s.tabs.find((t) => t.id === one(sp.tab));
  if (asked && !tabs.includes(asked)) await requirePermission(asked.perm);
  if (!tabs.length) await requirePermission(s.tabs[0].perm);
  const def = tabs.find((t) => t.id === fallback) ?? tabs[0];
  return { me, tab: asked && tabs.includes(asked) ? asked.id : def.id, tabs };
}
