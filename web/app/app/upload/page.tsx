import type { Metadata } from "next";
import { requirePermission } from "@/lib/auth";
import { PageHeader, Section } from "@/components/app/Page";
import { UploadForm } from "@/components/app/UploadForm";
import { api, type IngestBatch } from "@/lib/api";
import { dateTime } from "@/lib/format";

export const metadata: Metadata = { title: "Upload data" };
export const dynamic = "force-dynamic";

const SOURCE: Record<string, string> = { raw_snapshot: "Raw snapshot", feature_csv: "Feature CSV", replay: "Replay" };

export default async function UploadPage() {
  await requirePermission("ingest:write");
  const batches = await api<{ items: IngestBatch[] }>("/ingest/batches");
  return (
    <>
      <PageHeader title="Upload data">
        Add new readings. Each one is scored by the same anomaly model and threshold as the recorded run, stored, and checked against the notification rules. Upload a file again and the readings already on record are skipped.
      </PageHeader>

      <Section title="New readings">
        <UploadForm />
      </Section>

      <Section title="Recent uploads">
        {!batches.ok ? (
          <p className="panel p-5 text-sm text-ink-2">Upload history needs the database: {batches.error.message}</p>
        ) : batches.data.items.length === 0 ? (
          <p className="panel p-5 text-sm text-ink-2">Nothing uploaded yet. The recorded run was loaded by setup and does not appear here.</p>
        ) : (
          <div className="panel overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <thead className="text-left text-muted">
                <tr>{["When (UTC)", "Source", "File", "Readings", "Stored", "Skipped", "Above threshold"].map((h) => <th key={h} className="px-4 py-2 font-normal">{h}</th>)}</tr>
              </thead>
              <tbody className="text-ink-2">
                {batches.data.items.map((b) => (
                  <tr key={b.batch_id} className="border-t border-rule">
                    <td className="measured px-4 py-2">{b.created_at ? dateTime(b.created_at) : ""}</td>
                    <td className="px-4 py-2">{SOURCE[b.source] ?? b.source}</td>
                    <td className="measured max-w-[16rem] truncate px-4 py-2">{b.filename}</td>
                    <td className="measured px-4 py-2">{b.rows_received}</td>
                    <td className="measured px-4 py-2">{b.rows_inserted}</td>
                    <td className="measured px-4 py-2">{b.rows_skipped}</td>
                    <td className="measured px-4 py-2">{b.rows_flagged}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title="Stream readings instead">
        <div className="panel p-5 text-sm text-ink-2">
          <p>To watch the system work as if the rig were running, replay the recorded run into a separate database, one snapshot at a time. Alerts open, escalate and clear as the readings arrive.</p>
          <pre className="measured mt-3 overflow-x-auto rounded-control bg-paper-2 p-3 text-ink">python scripts/replay_stream.py --create --speed 5{"\n"}python scripts/run_app.py --db-name autoinfra_replay</pre>
        </div>
      </Section>
    </>
  );
}
