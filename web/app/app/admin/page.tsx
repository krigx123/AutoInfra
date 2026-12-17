import type { Metadata } from "next";
import { PageHeader, SectionTabs } from "@/components/app/Page";
import { SettingsView } from "@/components/views/SettingsView";
import { UsersView } from "@/components/views/UsersView";
import { urlWith } from "@/lib/routes";
import { pickTab } from "@/lib/sectionPage";

export const metadata: Metadata = { title: "Administration" };
export const dynamic = "force-dynamic";

export default async function AdminPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const { tab, tabs } = await pickTab("admin", sp);
  return (
    <>
      <PageHeader title="Administration">Who can sign in, what each role may do, and how the system is configured.</PageHeader>
      <SectionTabs label="Administration" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: urlWith("/app/admin", {}, { tab: t.id }) }))} />
      {tab === "users" && <UsersView />}
      {tab === "settings" && <SettingsView />}
    </>
  );
}
