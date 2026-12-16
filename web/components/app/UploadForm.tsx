"use client";

import { CSRF_HEADERS } from "@/lib/csrf";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { IngestResult } from "@/lib/api";
import { StatusChip } from "../StatusChip";

type Kind = "raw" | "features";
type State = { kind: "idle" } | { kind: "sending" } | { kind: "done"; result: IngestResult } | { kind: "error"; message: string };

const HELP: Record<Kind, { label: string; accept: string; help: string }> = {
  raw: {
    label: "Raw snapshot file",
    accept: ".txt,.csv,.tsv,.dat,*",
    help: "One IMS-style snapshot: tab- or space-separated, 4 columns (one per bearing) or 8 (two per bearing, the first is used), 1,024 to 200,000 rows of acceleration in g. Name it like 2004.02.19.06.22.39 or enter the time below.",
  },
  features: {
    label: "Feature CSV",
    accept: ".csv",
    help: "Columns timestamp, bearing_id, rms, kurtosis, peak_to_peak (kurtosis as excess kurtosis), up to 10,000 rows. Use this when features are computed upstream, for example by the Spark job.",
  },
};

/** Upload readings, score them with the anomaly model and, unless "check only" is ticked, store them. */
export function UploadForm() {
  const router = useRouter();
  const [kind, setKind] = useState<Kind>("raw");
  const [state, setState] = useState<State>({ kind: "idle" });

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const file = form.get("file");
    if (!(file instanceof File) || file.size === 0) {
      setState({ kind: "error", message: "Choose a file first." });
      return;
    }
    const body = new FormData();
    body.set("file", file);
    body.set("dry_run", form.get("dry_run") ? "true" : "false");
    const ts = String(form.get("timestamp") ?? "").trim();
    if (kind === "raw" && ts) body.set("timestamp", ts);
    setState({ kind: "sending" });
    try {
      const res = await fetch(`/api/ingest/${kind}`, { method: "POST", body, headers: CSRF_HEADERS });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = typeof data.detail === "string" ? data.detail
          : res.status === 503 ? "The database is not reachable, so nothing can be stored. Tick check only, or start PostgreSQL."
          : res.status === 413 ? "The file is over 8 MB." : `The API answered ${res.status}.`;
        setState({ kind: "error", message: detail });
        return;
      }
      setState({ kind: "done", result: data as IngestResult });
      if (!(data as IngestResult).dry_run) router.refresh();
    } catch {
      setState({ kind: "error", message: "The API is not reachable. Start it with python scripts/run_app.py." });
    }
  }

  const busy = state.kind === "sending";
  return (
    <>
      <form onSubmit={submit} className="panel grid gap-5 p-6 md:grid-cols-2">
        <fieldset className="md:col-span-2">
          <legend className="mb-1.5 text-sm text-ink-2">What are you uploading?</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {(Object.keys(HELP) as Kind[]).map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm text-ink">
                <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => { setKind(k); setState({ kind: "idle" }); }} className="accent-[var(--color-cool)]" />
                {HELP[k].label}
              </label>
            ))}
          </div>
          <p className="mt-2 max-w-[80ch] text-sm text-muted">{HELP[kind].help}</p>
        </fieldset>
        <label className="block">
          <span className="mb-1.5 block text-sm text-ink-2">File</span>
          <input type="file" name="file" accept={HELP[kind].accept} required disabled={busy} className="input w-full py-1.5" />
        </label>
        {kind === "raw" && (
          <label className="block">
            <span className="mb-1.5 block text-sm text-ink-2">Snapshot time, UTC (optional if the file name has it)</span>
            <input type="text" name="timestamp" placeholder="2004-02-19T06:32:39" disabled={busy} className="input w-full" autoComplete="off" />
          </label>
        )}
        <label className="flex items-center gap-2 text-sm text-ink md:col-span-2">
          <input type="checkbox" name="dry_run" defaultChecked className="accent-[var(--color-cool)]" />
          Check only: score the readings but do not store them or raise notifications
        </label>
        <div className="flex flex-wrap items-center gap-4 md:col-span-2" aria-live="polite">
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Scoring" : "Score readings"}</button>
          {state.kind === "error" && <p role="alert" className="text-sm text-critical">{state.message}</p>}
          {state.kind === "done" && (
            <p className="text-sm text-ink-2">
              {state.result.dry_run ? "Checked, nothing stored." : `Stored ${state.result.inserted}, skipped ${state.result.skipped_existing} already on record.`} {state.result.flagged} above threshold.
            </p>
          )}
        </div>
      </form>
      {state.kind === "done" && <ResultTable result={state.result} />}
    </>
  );
}

function ResultTable({ result }: { result: IngestResult }) {
  return (
    <div className="mt-6">
      {result.warnings.length > 0 && (
        <div role="note" className="mb-4 rounded-card border border-advisory/60 bg-advisory-soft px-4 py-3 text-sm text-ink-2">
          <p className="font-medium text-ink">Check these before trusting the scores</p>
          <ul className="mt-1 list-disc pl-5">{result.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}
      <div className="panel overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <caption className="sr-only">Scored readings</caption>
          <thead className="text-left text-muted">
            <tr>{["Bearing", "Time (UTC)", "RMS (g)", "Model error", "× threshold", "Status", "Stored"].map((h) => <th key={h} className="px-4 py-2 font-normal">{h}</th>)}</tr>
          </thead>
          <tbody>
            {result.snapshots.slice(0, 200).map((s) => (
              <tr key={`${s.bearing_id}-${s.timestamp}`} className="border-t border-rule">
                <td className="measured px-4 py-2">{s.bearing_id}</td>
                <td className="measured px-4 py-2 text-ink-2">{s.timestamp.replace("T", " ").slice(0, 19)}</td>
                <td className="measured px-4 py-2 text-ink-2">{s.telemetry.rms?.toFixed(4)}</td>
                <td className="measured px-4 py-2 text-ink-2">{s.reconstruction_error.toPrecision(3)}</td>
                <td className="measured px-4 py-2 text-ink-2">{s.ratio.toFixed(2)}</td>
                <td className="px-4 py-2">
                  <StatusChip level={s.anomaly_status === "NORMAL" ? "ok" : s.clipping_flag ? "critical" : "high"}>
                    {s.anomaly_status === "NORMAL" ? "Normal" : "Above threshold"}{s.clipping_flag ? ", clipped" : ""}
                  </StatusChip>
                </td>
                <td className="px-4 py-2 text-ink-2">{result.dry_run ? "Check only" : s.stored ? "Stored" : (s.note ?? "Already on record")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.snapshots.length > 200 && <p className="mt-2 text-xs text-muted">Showing the first 200 of {result.snapshots.length} readings.</p>}
      {result.notifications.length > 0 && (
        <p className="mt-3 text-sm text-ink-2">
          Notifications changed: {result.notifications.map((n) => `${n.title}${n.change ? ` (${n.change})` : ""}`).join("; ")}. <a href="/app/notifications">Open notifications</a>
        </p>
      )}
    </div>
  );
}
