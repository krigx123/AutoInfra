import { ViewHeader, Section } from "@/components/app/Page";
import { SettingField, type Setting } from "@/components/auth/SettingsForm";
import { ErrorState } from "@/components/Notice";
import { api } from "@/lib/api";
import { requirePermission } from "@/lib/auth";


export async function SettingsView() {
  await requirePermission("settings:manage");
  const settings = await api<Record<string, Setting>>("/admin/settings");
  return (
    <>
      <ViewHeader title="Settings">Application-level settings. Only the keys listed here exist; each is validated by the API.</ViewHeader>
      <Section title="Application">
        {settings.ok ? (
          <ul className="grid gap-3">{Object.entries(settings.data).map(([k, v]) => <SettingField key={k} name={k} setting={v} />)}</ul>
        ) : <ErrorState error={settings.error} what="settings" />}
      </Section>
    </>
  );
}
