import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LoginForm } from "@/components/auth/LoginForm";
import { SiteNav } from "@/components/SiteNav";
import { getMe } from "@/lib/auth";

export const metadata: Metadata = { title: "Sign in" };
export const dynamic = "force-dynamic";

export default async function Login({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const next = typeof sp.next === "string" ? sp.next : null;
  if (await getMe()) redirect(next && next.startsWith("/") && !next.startsWith("//") ? next : "/app/overview");
  return (
    <>
      <SiteNav />
      <main id="main" className="mx-auto max-w-md px-6 pt-16 pb-24">
        <h1 className="text-2xl">Sign in</h1>
        <p className="mt-1.5 mb-6 text-sm text-muted">Use the account your administrator created for you. There is no self-registration.</p>
        <LoginForm next={next} />
        <p className="mt-4 text-xs text-muted">Forgot your password? Ask an administrator to set a new one.</p>
      </main>
    </>
  );
}
