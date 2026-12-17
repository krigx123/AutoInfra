"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { StatusChip } from "@/components/StatusChip";
import { CSRF_HEADERS } from "@/lib/csrf";
import type { Job, JobDatasetStatus, JobStatus } from "@/lib/datasetRuns";
import type { Level } from "@/lib/format";

const LEVEL: Record<JobDatasetStatus | JobStatus, Level> = {
  queued: "unknown", running: "advisory", completed: "ok", partial: "high", failed: "critical", cancelled: "unknown", interrupted: "critical",
};
const WORD: Record<JobDatasetStatus | JobStatus, string> = {
  queued: "Queued", running: "Running", completed: "Completed", partial: "Partly completed", failed: "Failed", cancelled: "Cancelled", interrupted: "Interrupted",
};
const ACTIVE = new Set(["queued", "running"]);

function when(ts: string | null): string {
  return ts ? ts.replace("T", " ").replace("+00:00", " UTC") : "";
}

/**
 * Start a run of the selected dataset or of all seven, and follow its progress. The page itself
 * (server-rendered) shows results; this panel only starts, follows and cancels runs, then refreshes it.
 */
export function RunPanel({ selected, labels, defaultSeeds, blocked, canRun, initialJob }: {
  selected: string;
  labels: Record<string, string>;
  defaultSeeds: number[];
  blocked: string[];
  canRun: boolean;
  initialJob: Job | null;
}) {
  const router = useRouter();
  const [job, setJob] = useState<Job | null>(initialJob);
  const [seeds, setSeeds] = useState(defaultSeeds.join(", "));
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const wasActive = useRef(initialJob ? ACTIVE.has(initialJob.status) : false);
  const active = job !== null && ACTIVE.has(job.status);

  const poll = useCallback(async (id: string) => {
    try {
      const res = await fetch(`/api/datasets/jobs/${encodeURIComponent(id)}`, { cache: "no-store" });
      if (res.ok) setJob((await res.json()) as Job);
    } catch {
      /* keep the last state; the next tick retries */
    }
  }, []);

  useEffect(() => {
    if (!job || !ACTIVE.has(job.status)) {
      if (wasActive.current) { wasActive.current = false; router.refresh(); }   // show the new results
      return;
    }
    wasActive.current = true;
    const t = setTimeout(() => poll(job.job_id), 2000);
    return () => clearTimeout(t);
  }, [job, poll, router]);

  async function start(all: boolean) {
    setError(null);
    const parsed = seeds.split(/[\s,]+/).filter(Boolean).map(Number);
    if (!parsed.length || parsed.some((s) => !Number.isInteger(s) || s < 0)) {
      setError("Seeds must be whole numbers, separated by commas.");
      return;
    }
    setSending(true);
    try {
      const res = await fetch(all ? "/api/datasets/jobs/all" : "/api/datasets/jobs", {
        method: "POST",
        headers: { "content-type": "application/json", ...CSRF_HEADERS },
        body: JSON.stringify(all ? { seeds: parsed } : { families: [selected], seeds: parsed }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const d = body.detail;
        setError(typeof d === "string" ? d : Array.isArray(d) ? d.map((x: { msg?: string }) => x.msg).join("; ") : `The API answered ${res.status}.`);
        if (res.status === 409) {
          const a = await fetch("/api/datasets/jobs/active", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
          if (a?.active_job) setJob(a.active_job as Job);
        }
        return;
      }
      setJob(body as Job);
    } catch {
      setError("The API is not reachable.");
    } finally {
      setSending(false);
    }
  }

  async function cancel() {
    if (!job) return;
    setSending(true);
    try {
      const res = await fetch(`/api/datasets/jobs/${encodeURIComponent(job.job_id)}/cancel`, { method: "POST", headers: CSRF_HEADERS });
      const body = await res.json().catch(() => ({}));
      if (res.ok) setJob(body as Job); else setError(typeof body.detail === "string" ? body.detail : `The API answered ${res.status}.`);
    } finally {
      setSending(false);
    }
  }

  const disabled = !canRun || blocked.length > 0 || active || sending;
  return (
    <div className="panel p-5">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="block text-muted">Seeds for the retrained scenario</span>
          <input value={seeds} onChange={(e) => setSeeds(e.target.value)} disabled={!canRun || active}
            className="measured mt-1 w-56 rounded-control border border-rule-2 bg-paper px-2 py-1.5 text-sm" aria-describedby="seed-help" />
        </label>
        <button type="button" className="btn" disabled={disabled} onClick={() => start(false)}>Run {labels[selected] ?? selected}</button>
        <button type="button" className="btn btn-primary" disabled={disabled} onClick={() => start(true)}>Run all datasets</button>
        {active && <button type="button" className="btn" disabled={sending} onClick={cancel}>Cancel run</button>}
      </div>
      <p id="seed-help" className="mt-2 text-xs text-muted">
        Each dataset runs the existing pipeline (<span className="measured">ml.generalization.run</span>, then <span className="measured">summarize</span>) into a new run folder; saved results are never overwritten. All four scenarios are evaluated together. Retraining takes minutes per dataset on a CPU. Only one run at a time.
      </p>
      {!canRun && <p className="mt-2 text-sm text-muted">Starting a run needs the model:score permission (administrators and engineers).</p>}
      {blocked.length > 0 && (
        <div role="note" className="mt-3 rounded-card border border-unknown/50 bg-unknown-soft px-4 py-3 text-sm">
          <p className="font-medium text-ink">Runs cannot start on this server</p>
          <ul className="mt-1 list-disc pl-5 text-ink-2">{blocked.map((b) => <li key={b}>{b}</li>)}</ul>
          <p className="mt-1 text-ink-2">Saved results remain available below.</p>
        </div>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-critical">{error}</p>}

      {job && (
        <div className="mt-5" aria-live="polite">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <StatusChip level={LEVEL[job.status]}>{WORD[job.status]}</StatusChip>
            <span className="measured text-ink-2">{job.job_id}</span>
            <span className="text-muted">{job.kind === "all" ? "all seven datasets" : `${job.datasets.length} dataset${job.datasets.length > 1 ? "s" : ""}`} · seeds {job.seeds.join(", ")} · by {job.requested_by} · started {when(job.started_utc ?? job.created_utc)}</span>
            <span className="text-muted">{job.counts.completed} completed, {job.counts.running} running, {job.counts.failed + job.counts.interrupted} failed, {job.counts.queued} queued</span>
          </div>
          <progress className="mt-2 h-1.5 w-full" max={1} value={job.progress} aria-label={`Run ${job.job_id} overall progress`} />
          <ul className="mt-3 divide-y divide-rule rounded-card border border-rule">
            {job.datasets.map((d) => (
              <li key={d.family} className="grid gap-1 px-4 py-2.5 text-sm md:grid-cols-[14rem_8rem_1fr_auto] md:items-center">
                <span className="text-ink">{labels[d.family] ?? d.family}</span>
                <span><StatusChip level={LEVEL[d.status]}>{WORD[d.status]}</StatusChip></span>
                <span className="min-w-0">
                  {d.status === "running" && (
                    <>
                      <progress className="h-1.5 w-full" max={1} value={d.progress} aria-label={`${labels[d.family] ?? d.family} progress`} />
                      <span className="measured text-xs text-muted">{d.phase === "summarize" ? "summarizing" : `evaluation units ${d.units_done} of ${d.units_total}`}</span>
                    </>
                  )}
                  {(d.status === "failed" || d.status === "interrupted" || d.status === "cancelled") && d.error && (
                    <span className="block break-words text-xs text-ink-2">{d.error} <span className="measured text-muted">Log: {d.log}</span></span>
                  )}
                  {d.status === "completed" && <span className="measured text-xs text-muted">{d.run_folder}</span>}
                </span>
                <span className="text-right">
                  {d.status === "completed" && <a href={`/app/evaluation?${new URLSearchParams({ tab: "generalisation", view: "runs", dataset: d.family, version: d.version })}`}>View results</a>}
                </span>
              </li>
            ))}
          </ul>
          {!ACTIVE.has(job.status) && job.counts.completed > 0 && (
            <p className="mt-2 text-sm"><a href={`/app/evaluation?${new URLSearchParams({ tab: "generalisation", view: "runs", job: job.job_id })}#aggregate`}>Compare this run&apos;s datasets</a></p>
          )}
        </div>
      )}
    </div>
  );
}
