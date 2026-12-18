import { requirePermission } from "@/lib/auth";
import Link from "next/link";
import { Suspense } from "react";
import { ViewHeader } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { api, one, type QAAnswer, type Result } from "@/lib/api";
import { num, titleCase, trimFragment } from "@/lib/format";


const EXAMPLES = [
  "Outer ring fatigue flaking and kurtosis",
  "Grease selection and relubrication interval",
  "Radial internal clearance and shaft runout limits",
  "ISO 10816-3 zones and mandatory lockout",
];

function clamp(v: string | undefined, lo: number, hi: number, dflt: number) {
  const n = Number(v);
  return Number.isFinite(n) && v !== "" && v !== undefined ? Math.min(hi, Math.max(lo, n)) : dflt;
}

function AnswerPending() {
  return (
    <div className="panel mb-8 p-6" aria-busy="true">
      <h2 className="text-lg">Answer</h2>
      <p className="mt-3 text-sm text-muted">Writing an answer from the passages below…</p>
    </div>
  );
}

async function AnswerPanel({ answer }: { answer: Promise<Result<QAAnswer>> }) {
  const ans = await answer;
  if (!ans.ok) return null;
  return (
    <div className="panel mb-8 p-6">
      <h2 className="text-lg">Answer</h2>
      <p className="mt-3 max-w-prose leading-relaxed text-ink">{ans.data.answer}</p>
      <p className="mt-3 text-xs text-muted">
        {ans.data.mode === "llm" && <>Written by {ans.data.model} from the passages below only. Every number and citation was checked against them.</>}
        {ans.data.mode === "extractive" && <>The sentences below that best match your question, quoted from the passages. {ans.data.rejected_reason ? <>The language model&apos;s answer was rejected: {ans.data.rejected_reason}.</> : <>Set an LLM provider to get a written answer.</>}</>}
        {ans.data.mode === "insufficient" && <>The passages do not answer this question, so no answer is given.</>}
      </p>
    </div>
  );
}

export async function ManualsView({ sp }: { sp: Record<string, string | string[] | undefined> }) {
  await requirePermission("rag:search");
  const q = (one(sp.q) ?? "").trim();
  const topK = Math.round(clamp(one(sp.top_k), 1, 8, 4));
  const minSim = clamp(one(sp.min), 0, 0.9, 0.25);
  const query = `q=${encodeURIComponent(q)}&top_k=${topK}&min_similarity=${minSim}`;
  // The written answer can take seconds (an LLM call, when one is configured); the passages take
  // milliseconds. Start both now, show the passages at once and stream the answer in when it is ready.
  const answer = q.length >= 2 ? api<QAAnswer>(`/ask?${query}`) : null;
  const res = q.length >= 2 ? await api<import("@/lib/api").Evidence>(`/evidence?${query}`) : null;

  return (
    <>
      <ViewHeader title="Manuals & Procedures">Ask a question in plain words. The answer comes only from the bearing and ISO manuals, with page numbers.</ViewHeader>

      <form method="get" action="/app/maintenance" role="search" className="mt-8 grid gap-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
          <input type="hidden" name="tab" value="manuals" />
        <label className="block">
          <span className="mb-1.5 block text-sm text-ink-2">Question</span>
          <input name="q" defaultValue={q} required minLength={2} className="input w-full" placeholder="How often should a spherical roller bearing be regreased?" />
        </label>
        <button type="submit" className="btn btn-primary">Search manuals</button>
        <details className="text-sm md:col-span-2">
          <summary className="cursor-pointer text-muted">Search options</summary>
          <div className="mt-3 flex flex-wrap gap-4">
        <label className="block">
          <span className="mb-1.5 block text-sm text-ink-2">Passages</span>
          <select name="top_k" defaultValue={String(topK)} className="input w-24">
            {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm text-ink-2">Minimum match</span>
          <select name="min" defaultValue={String(minSim)} className="input w-28">
            {[0, 0.15, 0.25, 0.35, 0.45, 0.55].map((n) => <option key={n} value={n}>{num(n, 2)}</option>)}
          </select>
        </label>
          </div>
        </details>
      </form>

      <div className="mt-4 flex items-center gap-2 overflow-x-auto pb-1 text-sm md:flex-wrap md:overflow-visible">
        <span className="text-muted">Try</span>
        {EXAMPLES.map((e) => (
          <Link key={e} href={`/app/maintenance?tab=manuals&q=${encodeURIComponent(e)}&top_k=${topK}&min=${minSim}`} className="btn h-8 shrink-0 whitespace-nowrap px-3 text-sm font-normal text-ink-2" aria-current={e === q ? "true" : undefined}>{e}</Link>
        ))}
      </div>

      <section aria-live="polite" className="mt-10">
        {!res ? (
          <p className="max-w-prose text-sm text-muted">
            Three manuals are indexed: a Rexnord ZA-2115 bearing manual, an NSK maintenance guide and an ISO 10816-3 summary. They are reference PDFs written for this project, not vendor originals.
          </p>
        ) : !res.ok ? (
          <ErrorState error={res.error} what="manual search" />
        ) : res.data.results.length === 0 ? (
          <div className="panel p-6">
            <h2 className="text-lg">No passage matched well enough</h2>
            <p className="mt-2 max-w-prose text-sm text-ink-2">Nothing scored above {num(minSim, 2)}. Lower the minimum match, or use words a manual would use, such as &ldquo;relubrication&rdquo; instead of &ldquo;oil&rdquo;.</p>
          </div>
        ) : (
          <>
            {answer && (
              <Suspense fallback={<AnswerPending />}>
                <AnswerPanel answer={answer} />
              </Suspense>
            )}
            <p className="mb-3 text-sm text-muted">
              {res.data.results.length} {res.data.results.length === 1 ? "passage" : "passages"}, best match first
              {res.data.latency_ms !== undefined && <> in <span className="measured">{num(res.data.latency_ms, 0)} ms</span></>}
              {res.data.embedding_engine && <>, ranked by {res.data.embedding_engine.replace(/^sentence-transformers:/, "")}</>}
            </p>
            <ol className="panel divide-y divide-rule">
              {res.data.results.map((r, i) => (
                <li key={`${r.document_code}-${r.page_number}-${i}`} className="grid gap-4 p-5 md:grid-cols-[14rem_minmax(0,1fr)]">
                  <div>
                    <p className="text-ink">{titleCase(r.document_title)}</p>
                    <p className="mt-1 text-sm text-muted">Page <span className="measured">{r.page_number}</span>, {titleCase(r.section_title).replace(/^Section \d+:\s*/, "")}</p>
                    <p className="mt-3 text-sm text-muted">Match <span className="measured text-ink-2">{num(r.similarity_score, 2)}</span></p>
                    <div className="mt-1 h-1.5 w-full max-w-40 rounded-full bg-paper-3" aria-hidden="true">
                      <div className="h-full rounded-full bg-cool" style={{ width: `${Math.max(2, Math.min(100, r.similarity_score * 100))}%` }} />
                    </div>
                  </div>
                  <blockquote className="max-w-prose whitespace-pre-line text-sm leading-relaxed text-ink-2">{trimFragment(r.content)}</blockquote>
                </li>
              ))}
            </ol>
            <p className="mt-3 text-xs text-muted">Match is cosine similarity between your question and the passage, from 0 to 1. The manuals are project-written reference PDFs, not vendor originals.</p>
          </>
        )}
      </section>
    </>
  );
}
