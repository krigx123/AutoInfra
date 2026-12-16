import Link from "next/link";
import { bearingsFor, requirePermission } from "@/lib/auth";
import type { Metadata } from "next";
import { HBars } from "@/components/charts/HBars";
import { Callout, Facts, PageHeader, Section, Segmented, Stats } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { StatusChip } from "@/components/StatusChip";
import { api, demoRequested, one, pickBearing, type Series, type Snapshot } from "@/lib/api";
import { dateTime, int, num, sig } from "@/lib/format";

export const metadata: Metadata = { title: "Anomaly inspector" };
export const dynamic = "force-dynamic";

const SHOW = { above: "Above threshold", all: "All", normal: "Below threshold" } as const;
type Show = keyof typeof SHOW;

export default async function InspectorPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("telemetry:read");
  const sp = await searchParams;
  const bearing = pickBearing(sp.bearing, bearingsFor(me));
  const show: Show = (one(sp.show) as Show) in SHOW ? (one(sp.show) as Show) : "above";
  const demo = await demoRequested();
  const href = (q: Record<string, string>) => `/app/inspector?${new URLSearchParams({ bearing, show, ...q }).toString()}`;
  const header = (
    <PageHeader title="Anomaly inspector" actions={<Segmented label="Bearing" options={bearingsFor(me)} value={bearing} href={(b) => `/app/inspector?bearing=${b}&show=${show}`} />}>
      Open one snapshot to see what drove the alarm and whether the reading can be trusted.
    </PageHeader>
  );
  const s = await api<Series>(`/bearings/${bearing}/series`, { demo });
  if (!s.ok) return <>{header}<div className="mt-8"><ErrorState error={s.error} what="telemetry" /></div></>;

  const list = [...s.data.points].reverse().filter((p) => (show === "all" ? true : show === "above" ? p.anomaly : !p.anomaly));
  const wanted = one(sp.ts);
  const chosen = list.find((p) => p.timestamp === wanted) ?? list.find((p) => !p.signal_lost) ?? list[0];
  const snap = chosen ? await api<Snapshot>(`/bearings/${bearing}/snapshots/${encodeURIComponent(chosen.timestamp)}`, { demo }) : null;

  return (
    <>
      {header}
      <div className="mt-8 grid gap-8 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <section aria-labelledby="snaps">
          <h2 id="snaps" className="sr-only">Snapshots</h2>
          <nav aria-label="Filter" className="mb-3 flex flex-wrap gap-1.5 text-sm">
            {(Object.keys(SHOW) as Show[]).map((k) => (
              <Link key={k} href={href({ show: k })} aria-current={k === show ? "true" : undefined} className={`rounded-chip border px-2 py-1 no-underline ${k === show ? "border-cool/60 bg-cool-soft text-ink" : "border-rule-2 text-muted hover:text-ink"}`}>{SHOW[k]}</Link>
            ))}
          </nav>
          <p className="mb-2 text-xs text-muted">{int(list.length)} snapshots, newest first</p>
          {list.length === 0 ? (
            <div className="panel p-4 text-sm text-muted">No snapshots match this filter.</div>
          ) : (
            <ol className="panel max-h-[34rem] overflow-y-auto py-1" aria-label="Snapshots">
              {list.map((p) => {
                const on = chosen?.timestamp === p.timestamp;
                return (
                  <li key={p.timestamp}>
                    <Link
                      href={href({ ts: p.timestamp })}
                      aria-current={on ? "true" : undefined}
                      scroll={false}
                      className={`flex items-center justify-between gap-2 px-3 py-1.5 text-sm no-underline ${on ? "bg-cool-soft text-ink" : "text-ink-2 hover:bg-paper-3"}`}
                    >
                      <span className="measured">{dateTime(p.timestamp, false)}</span>
                      <span className="measured text-xs text-muted">{p.signal_lost ? "lost" : `${num(p.error / s.data.threshold, 1)}×`}</span>
                    </Link>
                  </li>
                );
              })}
            </ol>
          )}
        </section>

        <div className="min-w-0">
          {!snap ? null : !snap.ok ? <ErrorState error={snap.error} what="snapshot" /> : (
            <>
              <h2 className="text-lg"><span className="measured">{bearing}</span> at <span className="measured">{dateTime(snap.data.timestamp)}</span> UTC</h2>
              {snap.data.clipping && (
                <Callout level="critical" title="Sensor clipped on this snapshot">
                  The accelerometer hit the ±5 V limit, so peak and kurtosis are cut off. The real vibration was larger than recorded.
                </Callout>
              )}
              {snap.data.signal_lost && (
                <Callout title="Signal lost">
                  RMS is under 0.01 g: the rig stopped or the sensor dropped out. The model error here reflects a dead signal, not bearing vibration.
                </Callout>
              )}
              <Stats items={[
                { label: "Reconstruction error", value: sig(snap.data.reconstruction_error) },
                { label: "Threshold", value: sig(snap.data.threshold, 4), note: "99th percentile of validation error" },
                { label: "Error ÷ threshold", value: `${num(snap.data.ratio, 1)}×` },
                { label: "Model verdict", value: <StatusChip level={snap.data.signal_lost ? "unknown" : snap.data.anomaly ? "high" : "ok"}>{snap.data.signal_lost ? "No valid signal" : snap.data.anomaly ? "Above threshold" : "Normal"}</StatusChip> },
              ]} />
              <div className="grid gap-x-8 xl:grid-cols-2">
                <Section title="What the model missed">
                  <div className="panel p-5">
                    <HBars
                      caption="Squared reconstruction error per input feature. The longest bar is what the model could not rebuild."
                      rows={(() => {
                        const fe = snap.data.feature_errors;
                        const rows = [
                          { label: "Kurtosis (impacts)", value: fe.kurtosis ?? 0 },
                          { label: "RMS (energy)", value: fe.rms ?? 0 },
                          { label: "Peak to peak (swing)", value: fe.peak_to_peak ?? 0 },
                        ].sort((a, b) => b.value - a.value);
                        return rows.map((r, i) => ({ ...r, lead: i === 0 }));
                      })()}
                      digits={3}
                    />
                  </div>
                </Section>
                <Section title="Physical reading">
                  <Facts rows={[
                    ["RMS acceleration", <span key="a" className="measured">{num(snap.data.reading.rms_g, 4)} g</span>],
                    ["Excess kurtosis", <><span className="measured">{num(snap.data.reading.kurtosis_excess, 3)}</span> <span className="text-muted">(Pearson <span className="measured">{num(snap.data.reading.kurtosis_pearson, 3)}</span>)</span></>],
                    ["Peak to peak", <span key="p" className="measured">{num(snap.data.reading.peak_to_peak_g, 3)} g</span>],
                    ["Voltage range", <span key="v" className="measured">{num(snap.data.reading.min_v, 3)} to {num(snap.data.reading.max_v, 3)} V</span>],
                    ["Data split", snap.data.reading.split ? snap.data.reading.split.charAt(0).toUpperCase() + snap.data.reading.split.slice(1) : "n/a"],
                  ]} />
                </Section>
              </div>
              <div className="mt-8 flex flex-wrap gap-3">
                <Link className="btn btn-primary" href={`/app/report?bearing=${bearing}&ts=${encodeURIComponent(snap.data.timestamp)}`}>Write a report for this snapshot</Link>
                <Link className="btn" href={`/app/risk?bearing=${bearing}&ts=${encodeURIComponent(snap.data.timestamp)}`}>Risk at this snapshot</Link>
                <Link className="btn" href={`/app/iso?bearing=${bearing}&ts=${encodeURIComponent(snap.data.timestamp)}`}>ISO check</Link>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
