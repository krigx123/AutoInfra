import type { Metadata } from "next";
import { PageHeader, Segmented, SectionTabs } from "@/components/app/Page";
import { ComparisonSummary, GeneralisationSummary } from "@/components/evaluation/Summaries";
import { DatasetEvaluation } from "@/components/fleet/DatasetEvaluation";
import { BenchmarkView } from "@/components/views/BenchmarkView";
import { DatasetsView } from "@/components/views/DatasetsView";
import { ValidationView } from "@/components/views/ValidationView";
import { one } from "@/lib/api";
import { urlWith } from "@/lib/routes";
import { pickTab } from "@/lib/sectionPage";

export const metadata: Metadata = { title: "Model Evaluation" };
export const dynamic = "force-dynamic";

type SP = Record<string, string | string[] | undefined>;

/** Summary first; the per-dataset detail, run controls and predictions are one click away. */
const VIEWS: Record<string, [string, string][]> = {
  generalisation: [["summary", "Summary"], ["detail", "One dataset in detail"], ["runs", "Run evaluations"]],
  comparison: [["summary", "Summary"], ["detail", "Detailed results"]],
};

export default async function EvaluationPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const { me, tab, tabs } = await pickTab("evaluation", sp);
  const views = VIEWS[tab];
  const view = views?.some(([id]) => id === one(sp.view)) ? (one(sp.view) as string) : "summary";
  const label = (id: string) => views?.find((v) => v[0] === id)?.[1] ?? id;
  return (
    <>
      <PageHeader title="Model Evaluation">
        How well the anomaly detector works, measured offline on public bearing datasets. Kept separate from the live machine readings.
      </PageHeader>
      <SectionTabs label="Model Evaluation" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: urlWith("/app/evaluation", {}, { tab: t.id }) }))} />
      {views && (
        <div className="mt-5">
          <Segmented label="View" options={views.map((v) => v[1])} value={label(view)} href={(l) => urlWith("/app/evaluation", {}, { tab, view: views.find((v) => v[1] === l)?.[0] })} />
        </div>
      )}
      {tab === "generalisation" && (view === "summary" ? <GeneralisationSummary /> : view === "detail" ? <DatasetsView sp={sp} /> : <DatasetEvaluation sp={sp} me={me} />)}
      {tab === "validation" && <ValidationView sp={sp} />}
      {tab === "comparison" && (view === "summary" ? <ComparisonSummary /> : <BenchmarkView sp={sp} />)}
    </>
  );
}
