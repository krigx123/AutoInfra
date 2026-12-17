"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CSRF_HEADERS } from "@/lib/csrf";
import { DATASETS, MODELS } from "@/lib/benchmark";

/** Reloads the server-rendered page every few seconds while a run is queued or running. */
export function AutoRefresh({ seconds = 4 }: { seconds?: number }) {
  const router = useRouter();
  useEffect(() => {
    const t = setInterval(() => router.refresh(), seconds * 1000);
    return () => clearInterval(t);
  }, [router, seconds]);
  return null;
}

type State = { kind: "idle" } | { kind: "sending" } | { kind: "error"; message: string };

/** Start a benchmark run (POST /validation/benchmark/runs). Small selections finish in about a minute. */
export function StartRunForm({ canStart }: { canStart: boolean }) {
  const router = useRouter();
  const [state, setState] = useState<State>({ kind: "idle" });
  const [datasets, setDatasets] = useState<string[]>(["cwru_normal48k"]);
  const [models, setModels] = useState<string[]>(Object.keys(MODELS));
  const [seeds, setSeeds] = useState("42");

  const toggle = (list: string[], set: (v: string[]) => void, v: string) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const seedList = seeds.split(/[\s,]+/).filter(Boolean).map(Number);
    if (!datasets.length || !models.length || !seedList.length || seedList.some((s) => !Number.isInteger(s) || s < 0)) {
      setState({ kind: "error", message: "Pick at least one dataset and one model, and give seeds as whole numbers (e.g. 42, 43)." });
      return;
    }
    setState({ kind: "sending" });
    try {
      const res = await fetch("/api/validation/benchmark/runs", {
        method: "POST",
        headers: { ...CSRF_HEADERS, "content-type": "application/json" },
        body: JSON.stringify({ datasets, models, seeds: seedList }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const d = data.detail;
        setState({ kind: "error", message: typeof d === "string" ? d : Array.isArray(d) ? d.map((x: { msg: string }) => x.msg).join("; ") : `The API answered ${res.status}.` });
        return;
      }
      router.push(`/app/evaluation?tab=comparison&view=detail&run=${encodeURIComponent(data.run_id)}`);
      router.refresh();
      setState({ kind: "idle" });
    } catch {
      setState({ kind: "error", message: "The API is not reachable." });
    }
  }

  if (!canStart) return <p className="text-sm text-muted">Starting a run needs the model:score permission (engineers and administrators).</p>;
  return (
    <form onSubmit={submit} className="panel grid gap-5 p-5 text-sm">
      <fieldset>
        <legend className="mb-2 text-muted">Datasets</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {Object.entries(DATASETS).map(([k, l]) => (
            <label key={k} className="inline-flex items-center gap-2"><input type="checkbox" checked={datasets.includes(k)} onChange={() => toggle(datasets, setDatasets, k)} />{l}</label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-2 text-muted">Models</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {Object.entries(MODELS).map(([k, l]) => (
            <label key={k} className="inline-flex items-center gap-2"><input type="checkbox" checked={models.includes(k)} onChange={() => toggle(models, setModels, k)} />{l}</label>
          ))}
        </div>
      </fieldset>
      <label className="grid max-w-xs gap-1">
        <span className="text-muted">Seeds (stochastic models)</span>
        <input className="rounded-control border border-rule-2 bg-paper px-3 py-1.5" value={seeds} onChange={(e) => setSeeds(e.target.value)} />
      </label>
      <p className="text-xs text-muted">
        CWRU 48 kHz with all models and one seed takes well under a minute. IMS Test 3 is the largest (several minutes).
        The threshold is always the 99th percentile of validation scores; test labels are only used for the final metrics.
      </p>
      <div className="flex items-center gap-4">
        <button type="submit" className="btn btn-primary" disabled={state.kind === "sending"}>{state.kind === "sending" ? "Starting…" : "Start benchmark run"}</button>
        {state.kind === "error" && <p role="alert" className="text-critical">{state.message}</p>}
      </div>
    </form>
  );
}
