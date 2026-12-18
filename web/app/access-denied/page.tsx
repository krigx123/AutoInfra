import type { Metadata } from "next";
import Link from "next/link";
import { SiteNav } from "@/components/SiteNav";
import { StatusChip } from "@/components/StatusChip";
import { getMe, ROLE_LABEL } from "@/lib/auth";

export const metadata: Metadata = { title: "Access denied" };
export const dynamic = "force-dynamic";

export default async function AccessDenied({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const me = await getMe();
  const need = typeof sp.need === "string" ? sp.need : null;
  return (
    <>
      <SiteNav />
      <main id="main" className="mx-auto max-w-xl px-6 pt-16 pb-24">
        <div className="flex items-center gap-3"><StatusChip level="unknown">No access</StatusChip><h1 className="text-2xl">Access denied</h1></div>
        <p className="mt-4 text-ink-2">
          {me ? <>You are signed in as <span className="text-ink">{me.full_name}</span> ({ROLE_LABEL[me.role]}). This page is not part of your role.</> : "You are not signed in."}
        </p>
        {need && <p className="mt-2 text-sm text-muted">It needs the permission <code className="measured">{need}</code>. An administrator can change your role.</p>}
        <div className="mt-6 flex gap-3">
          {me ? <Link href="/app/overview" className="btn btn-primary">Back to the dashboard</Link> : <Link href="/login" className="btn btn-primary">Sign in</Link>}
        </div>
      </main>
    </>
  );
}
