import type { Metadata } from "next";
import { PageHeader, SectionTabs } from "@/components/app/Page";
import { ManualsView } from "@/components/views/ManualsView";
import { ReportView } from "@/components/views/ReportView";
import { urlWith } from "@/lib/routes";
import { pickTab } from "@/lib/sectionPage";

export const metadata: Metadata = { title: "Maintenance" };
export const dynamic = "force-dynamic";

export default async function MaintenancePage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const { tab, tabs } = await pickTab("maintenance", sp, sp.q ? "manuals" : undefined);
  return (
    <>
      <PageHeader title="Maintenance">
        Turn a diagnosis into work: an incident report a technician can sign off, and answers from the maintenance manuals with page citations.
      </PageHeader>
      <SectionTabs label="Maintenance" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: urlWith("/app/maintenance", {}, { tab: t.id }) }))} />
      {tab === "reports" && <ReportView sp={sp} />}
      {tab === "manuals" && <ManualsView sp={sp} />}
    </>
  );
}
