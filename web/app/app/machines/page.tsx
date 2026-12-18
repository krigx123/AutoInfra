import type { Metadata } from "next";
import { PageHeader, SectionTabs } from "@/components/app/Page";
import { AssetsView } from "@/components/views/AssetsView";
import { FacilityView } from "@/components/views/FacilityView";
import { RigView } from "@/components/views/RigView";
import { pickTab } from "@/lib/sectionPage";
import { urlWith } from "@/lib/routes";

export const metadata: Metadata = { title: "Machines" };
export const dynamic = "force-dynamic";

export default async function MachinesPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const { me, tab, tabs } = await pickTab("machines", sp);
  return (
    <>
      <PageHeader title="Machines">
        What is being monitored. The IMS bearing rig is real recorded data; the industrial plant is a labelled demonstration. Their measurements are never combined.
      </PageHeader>
      <SectionTabs label="Machines" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: urlWith("/app/machines", {}, { tab: t.id }) }))} />
      {tab === "rig" && <RigView sp={sp} canImport={me.permissions.includes("ingest:write")} />}
      {tab === "assets" && <AssetsView />}
      {tab === "plant" && <FacilityView sp={sp} />}
    </>
  );
}
