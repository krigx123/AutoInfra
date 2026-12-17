import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { PageHeader, SectionTabs } from "@/components/app/Page";
import { EvaluationSummary } from "@/components/evaluation/Summaries";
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

/**
 * One row of tabs. Summary answers the three questions in plain words; each other tab holds the
 * detail behind one of them. Older links (?view=summary|detail, Validation's Benchmarks and
 * Generalization sections) land on the tab that now holds that content.
 */
export default async function EvaluationPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const section = one(sp.section);
  if (one(sp.tab) === "validation" && section === "Benchmarks") redirect(urlWith("/app/evaluation", sp, { tab: "comparison" }, ["section"]));
  if (one(sp.tab) === "validation" && section === "Generalization") redirect(urlWith("/app/evaluation", sp, { tab: "generalisation" }, ["section"]));
  // an old "summary" view of a detail tab now lives on the Summary tab
  if (one(sp.view) === "summary" && (one(sp.tab) === "generalisation" || one(sp.tab) === "comparison")) redirect("/app/evaluation?tab=summary");

  const { me, tab, tabs } = await pickTab("evaluation", sp, "summary");
  const runs = tab === "generalisation" && one(sp.view) === "runs";
  return (
    <>
      <PageHeader title="Model Evaluation">
        How well the fault detector works, tested offline on public bearing datasets. These results are never mixed with the live machine readings.
      </PageHeader>
      <SectionTabs label="Model Evaluation" value={tab} tabs={tabs.map((t) => ({ id: t.id, label: t.label, href: urlWith("/app/evaluation", {}, { tab: t.id }) }))} />
      {tab === "summary" && <EvaluationSummary />}
      {tab === "generalisation" && (
        <>
          <div className="mt-5 flex justify-end">
            {runs
              ? <Link className="btn" href="/app/evaluation?tab=generalisation">Back to results</Link>
              : <Link className="btn" href={urlWith("/app/evaluation", {}, { tab: "generalisation", view: "runs" })}>Run evaluations</Link>}
          </div>
          {runs ? <DatasetEvaluation sp={sp} me={me} /> : <DatasetsView sp={sp} />}
        </>
      )}
      {tab === "comparison" && <BenchmarkView sp={sp} />}
      {tab === "validation" && <ValidationView sp={sp} />}
    </>
  );
}
