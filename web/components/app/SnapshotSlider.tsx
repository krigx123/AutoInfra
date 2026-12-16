"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { dateTime } from "@/lib/format";

/**
 * Picks a snapshot by position in the run. The value is committed to the URL on release
 * (pointer up, or Enter / arrow keys), so the server renders the chosen snapshot.
 */
export function SnapshotSlider({ timestamps, value, param = "ts", label = "Snapshot" }: { timestamps: string[]; value: string; param?: string; label?: string }) {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const start = Math.max(0, timestamps.indexOf(value));
  const [i, setI] = useState(start);
  function commit(idx: number) {
    const q = new URLSearchParams(params.toString());
    q.set(param, timestamps[idx]);
    router.push(`${path}?${q.toString()}`, { scroll: false });
  }
  return (
    <div className="min-w-64 flex-1">
      <label htmlFor="snapshot" className="flex justify-between text-sm text-muted">
        <span>{label}</span>
        <span className="measured text-ink">{dateTime(timestamps[i])} UTC</span>
      </label>
      <input
        id="snapshot"
        type="range"
        min={0}
        max={timestamps.length - 1}
        value={i}
        onChange={(e) => setI(Number(e.target.value))}
        onPointerUp={() => commit(i)}
        onKeyUp={(e) => { if (["ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Enter"].includes(e.key)) commit(i); }}
        className="mt-2 w-full accent-[var(--color-cool)]"
        aria-valuetext={`${dateTime(timestamps[i])} UTC`}
      />
    </div>
  );
}
