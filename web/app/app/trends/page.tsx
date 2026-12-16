import type { Metadata } from "next";
import { bearingsFor, requirePermission } from "@/lib/auth";
import { ErrorTrace } from "@/components/charts/ErrorTrace";
import { TimeChart } from "@/components/charts/TimeChart";
import { ChartLegend } from "@/components/ChartLegend";
import { Callout, PageHeader, Section, Segmented, Stats } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { api, demoRequested, pickBearing, type Series } from "@/lib/api";
import { dateTime, int, num, sig } from "@/lib/format";

export const metadata: Metadata = { title: "Telemetry trends" };
export const dynamic = "force-dynamic";

export default async function TrendsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const me = await requirePermission("telemetry:read");
  const sp = await searchParams;
  const bearing = pickBearing(sp.bearing, bearingsFor(me));
  const demo = await demoRequested();
  const s = await api<Series>(`/bearings/${bearing}/series`, { demo });
  const picker = <Segmented label="Bearing" options={bearingsFor(me)} value={bearing} href={(b) => `/app/trends?bearing=${b}`} />;
  if (!s.ok) {
    return (
      <>
        <PageHeader title="Telemetry trends" actions={picker}>How far the model&apos;s error and the raw vibration have moved over the run.</PageHeader>
        <div className="mt-8"><ErrorState error={s.error} what="telemetry" /></div>
      </>
    );
  }
  const pts = s.data.points;
  const valid = pts.filter((p) => !p.signal_lost);
  const last = valid[valid.length - 1];
  const train = pts.filter((p) => p.split === "train" && p.rms !== null);
  const baseRms = train.length ? train.reduce((a, p) => a + (p.rms as number), 0) / train.length : null;
  const above = pts.filter((p) => p.anomaly).length;
  const lostN = pts.length - valid.length;
  const series = (k: "rms" | "peak_to_peak" | "kurtosis") => pts.map((p) => ({ t: p.timestamp, v: p[k], lost: p.signal_lost }));

  return (
    <>
      <PageHeader title="Telemetry trends" actions={picker}>
        How far the model&apos;s error and the raw vibration have moved over the run. Figures are for <span className="measured text-ink-2">{dateTime(last.timestamp)}</span>, the last valid snapshot.
      </PageHeader>
      <Stats items={[
        { label: "Reconstruction error", value: sig(last.error), note: `${num(last.error / s.data.threshold, 1)}× the threshold of ${sig(s.data.threshold, 4)}` },
        { label: "RMS acceleration", value: <>{num(last.rms, 3)} <span className="text-base text-muted">g</span></>, note: baseRms ? `${num((last.rms as number) / baseRms, 1)}× the training average of ${num(baseRms, 3)} g` : undefined },
        { label: "Excess kurtosis", value: num(last.kurtosis, 2), note: "0 for a healthy, Gaussian signal" },
        { label: "Snapshots above threshold", value: int(above), note: `of ${int(pts.length)}` },
      ]} />
      {lostN > 0 && (
        <Callout title={`Signal lost on ${lostN} snapshot${lostN > 1 ? "s" : ""}`}>
          RMS under 0.01 g means the rig stopped or the sensor dropped out. Those snapshots are hatched on the charts and left out of the figures above.
        </Callout>
      )}
      <Section title="Reconstruction error" note="How badly the model rebuilds each snapshot">
        <figure className="panel px-3 pt-4 pb-3 sm:px-5">
          <ErrorTrace
            points={pts}
            threshold={s.data.threshold}
            title={`${bearing} reconstruction error over the run`}
            marks={s.data.test_split_start ? [{ at: s.data.test_split_start, label: "Test data starts" }] : []}
            height={300}
            width={960}
          />
          <figcaption className="px-2 pt-2"><ChartLegend items={["error", "threshold", "above", "clipping", "lost"]} /></figcaption>
        </figure>
      </Section>
      <Section title="Vibration features" note="Three charts on one time axis; each has its own unit">
        <div className="panels">
          <figure className="px-3 pt-3 sm:px-5"><TimeChart points={series("rms")} yLabel="RMS acceleration, g" title={`${bearing} RMS acceleration`} height={160} showDays={false} refs={baseRms ? [{ at: baseRms, label: "Training avg" }] : []} /></figure>
          <figure className="px-3 pt-3 sm:px-5"><TimeChart points={series("peak_to_peak")} yLabel="Peak to peak, g" title={`${bearing} peak-to-peak acceleration`} height={160} showDays={false} /></figure>
          <figure className="px-3 pt-3 pb-2 sm:px-5"><TimeChart points={series("kurtosis")} yLabel="Excess kurtosis" title={`${bearing} excess kurtosis`} height={190} /></figure>
        </div>
      </Section>
    </>
  );
}
