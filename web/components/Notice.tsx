import type { ApiError } from "@/lib/api";
import { StatusChip } from "./StatusChip";

/** The error state for a region that could not load. Says what broke and what to run. */
export function ErrorState({ error, what, nested = false }: { error: ApiError; what: string; nested?: boolean }) {
  const fix = {
    api_down: { title: "The API is not running", body: "Start the API and the web app together:", cmd: "python scripts/run_app.py" },
    db_down: { title: "The database is unreachable", body: "Start PostgreSQL, then reload. Or switch to demo data from the predictions file.", cmd: "python scripts/setup_local.py" },
    schema_old: { title: "The database needs updating", body: "This version adds tables your database does not have yet. Apply the migrations and rebuild the alerts, then reload:", cmd: "alembic upgrade head; python -m services.notification_service" },
    not_found: { title: `No ${what} yet`, body: "Load the predictions into the database:", cmd: "python -m services.db_ingest" },
    unauthorized: { title: "Sign in to see this", body: error.message, cmd: null },
    forbidden: { title: `No access to ${what}`, body: error.message, cmd: null },
    error: { title: `Could not load ${what}`, body: error.message, cmd: null },
  }[error.kind];
  return (
    <div role="status" className={`flex flex-col gap-3 ${nested ? "px-2 py-4" : "panel p-6"}`}>
      <div className="flex items-center gap-3">
        <StatusChip level="unknown">{error.kind === "db_down" ? "Database down" : error.kind === "api_down" ? "API down" : error.kind === "schema_old" ? "Update needed" : error.kind === "unauthorized" ? "Signed out" : error.kind === "forbidden" ? "No access" : "No data"}</StatusChip>
        <h3 className="text-lg">{fix.title}</h3>
      </div>
      <p className="max-w-prose text-sm text-muted">{fix.body}</p>
      {fix.cmd && <code className="w-fit rounded-control border border-rule bg-paper-3 px-3 py-2 text-ink">{fix.cmd}</code>}
      {error.kind === "unauthorized" && <a href="/login" className="btn btn-primary w-fit">Sign in</a>}
      {error.kind === "db_down" && (
        <form action="/demo" method="post">
          <input type="hidden" name="on" value="1" />
          <button className="btn" type="submit">Use demo data</button>
        </form>
      )}
    </div>
  );
}

/** Shown on every screen while demo data is on, so demo numbers are never read as real ones. */
export function DemoBanner() {
  return (
    <div role="status" className="border-b border-demo/60 bg-demo-soft">
      <div className="mx-auto flex max-w-[80rem] flex-wrap items-center gap-x-4 gap-y-2 px-6 py-2.5 text-sm text-ink">
        <StatusChip level="advisory">Demo data</StatusChip>
        <p>The database is down. These numbers come from the predictions file on disk, not from PostgreSQL.</p>
        <form action="/demo" method="post" className="ml-auto">
          <input type="hidden" name="on" value="0" />
          <button className="btn" type="submit">Turn off demo data</button>
        </form>
      </div>
    </div>
  );
}
