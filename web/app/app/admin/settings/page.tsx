import type { Metadata } from "next";
import { PageHeader, Section } from "@/components/app/Page";
import { SettingField, type Setting } from "@/components/auth/SettingsForm";
import { ErrorState } from "@/components/Notice";
import { api } from "@/lib/api";
import { requirePermission } from "@/lib/auth";

export const metadata: Metadata = { title: "Settings" };
export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  await requirePermission("settings:manage");
  const settings = await api<Record<string, Setting>>("/admin/settings");
  return (
    <>
      <PageHeader title="Settings">Application-level settings. Only the keys listed here exist; each is validated by the API.</PageHeader>
      <Section title="Application">
        {settings.ok ? (
          <ul className="grid gap-3">{Object.entries(settings.data).map(([k, v]) => <SettingField key={k} name={k} setting={v} />)}</ul>
        ) : <ErrorState error={settings.error} what="settings" />}
      </Section>
    </>
  );
}
