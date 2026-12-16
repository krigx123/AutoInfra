import { AppHeader } from "@/components/app/AppHeader";
import { AppNav } from "@/components/app/AppNav";
import { DemoBanner } from "@/components/Notice";
import { api, demoRequested, type Health } from "@/lib/api";
import { dateTime } from "@/lib/format";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [health, demo, fleetTs, alerts] = await Promise.all([
    api<Health>("/health"),
    demoRequested(),
    api<{ points: { timestamp: string }[] }>("/bearings/BRG-01/series?step=100"),
    api<{ open_by_priority: Record<string, number> }>("/notifications?limit=1"),
  ]);
  const dbDown = health.ok && !health.data.database.ok;
  const last = fleetTs.ok ? fleetTs.data.points[fleetTs.data.points.length - 1]?.timestamp : null;
  return (
    <div className="lg:flex">
      <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-paper-2 focus:px-3 focus:py-2">Skip to content</a>
      <AppNav />
      <div className="min-w-0 flex-1">
        {demo && dbDown && <DemoBanner />}
        <AppHeader health={health.ok ? health.data : null} apiUp={health.ok} lastSnapshot={last ? dateTime(last) : null} openAlerts={alerts.ok ? alerts.data.open_by_priority : null} />
        <main id="content" className="mx-auto max-w-[80rem] px-6 pt-8 pb-24 lg:px-10">{children}</main>
      </div>
    </div>
  );
}
