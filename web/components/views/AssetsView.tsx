import Link from "next/link";
import { requirePermission } from "@/lib/auth";
import { Facts, ViewHeader, Section } from "@/components/app/Page";
import { ErrorState } from "@/components/Notice";
import { api, demoRequested, type Fleet, type Machine } from "@/lib/api";
import { int, riskLevel } from "@/lib/format";
import { RigDiagram } from "@/components/machines/RigDiagram";


export async function AssetsView() {
  await requirePermission("fleet:read");
  const demo = await demoRequested();
  const [m, fleet] = await Promise.all([api<Machine>("/machine", { demo }), api<Fleet>("/fleet?alerts=0", { demo })]);
  if (!m.ok) {
    return (
      <>
        <ViewHeader title="Asset register">Where each accelerometer sits on the rig and how its signal is recorded.</ViewHeader>
        <div className="mt-8"><ErrorState error={m.error} what="asset records" /></div>
      </>
    );
  }
  const { factory, machine, components, sensor_spec: spec } = m.data;
  const above = new Map(fleet.ok ? fleet.data.bearings.map((b) => [b.bearing_id, b]) : []);
  if (!components?.length) {
    return (
      <>
        <ViewHeader title="Asset register" />
        <div className="mt-8"><ErrorState error={{ kind: "not_found", message: "" }} what="assets" /></div>
      </>
    );
  }
  return (
    <>
      <ViewHeader title="Asset register">Where each accelerometer sits on the rig and how its signal is recorded.</ViewHeader>
      <figure className="panel mt-6 px-3 pt-4 pb-3 sm:px-6">
        <RigDiagram title={`${machine.id} component diagram`} rpm={machine.speed_rpm} load={machine.radial_load_lbs}
          bearings={components.map((c) => { const b = above.get(c.id); return { id: c.id, level: b ? riskLevel(b.risk_level) : "unknown", status: `DAQ channel ${c.channel}`, sensor: c.sensor_id, signalLost: !!b && b.signal_lost_tail > 0, href: `/app/machines?tab=rig&bearing=${c.id}#bearing` }; })} />
        <figcaption className="mt-2 text-xs text-muted">Bearing housings with their accelerometer and data-acquisition channel, coloured by current risk level.</figcaption>
      </figure>
      <div className="mt-8 grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-labelledby="rig">
          <h3 id="rig" className="mb-3 text-lg"><span className="measured">{machine.id}</span>, {machine.name}</h3>
          <Facts rows={[
            ["Facility", factory.name.split(" (")[0]],
            ["Location", factory.location],
            ["Duty", <><span className="measured">{int(machine.speed_rpm)} RPM</span> continuous, <span className="measured">{int(machine.radial_load_lbs)} lbf</span> radial load</>],
            ["Bearings", `${components.length} × Rexnord ZA-2115 double-row spherical roller`],
            ["Commissioned", <span key="c" className="measured">{machine.commission_date}</span>],
            ["Status", machine.status.charAt(0) + machine.status.slice(1).toLowerCase()],
          ]} />
        </section>
        <section aria-labelledby="acq">
          <h3 id="acq" className="mb-3 text-lg">Acquisition</h3>
          <Facts rows={[
            ["Transducer", spec.type],
            ["Sampling", <><span className="measured">{int(spec.sampling_rate_hz)} Hz</span>, <span className="measured">{int(spec.samples_per_snapshot)}</span> samples per snapshot</>],
            ["Interval", "One snapshot every 10 minutes"],
            ["Range", <><span className="measured">{spec.voltage_range}</span>, clips at <span className="measured">±4.998 V</span></>],
            ["Sensitivity", <span key="s" className="measured">{spec.sensitivity_mv_per_g} mV/g</span>],
          ]} />
        </section>
      </div>
      <Section title="Channel map" note="One accelerometer per bearing housing.">
        <div className="panels overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <caption className="sr-only">Bearing, sensor and DAQ channel</caption>
            <thead className="text-left text-muted">
              <tr className="border-b border-rule">
                {["Bearing", "Model", "Sensor", "DAQ channel", "Snapshots above threshold", ""].map((h, i) => <th key={i} scope="col" className={`px-5 py-2.5 font-medium ${i === 3 || i === 4 ? "text-right" : ""}`}>{h || <span className="sr-only">Open</span>}</th>)}
              </tr>
            </thead>
            <tbody>
              {components.map((c) => {
                const b = above.get(c.id);
                return (
                  <tr key={c.id} className="border-b border-rule last:border-b-0">
                    <th scope="row" className="measured px-5 py-3 text-left font-normal text-ink">{c.id}</th>
                    <td className="px-5 py-3">{c.type.replace(" Double Row Spherical Roller Bearing", "")}</td>
                    <td className="measured px-5 py-3">{c.sensor_id}</td>
                    <td className="measured px-5 py-3 text-right">{c.channel}</td>
                    <td className="measured px-5 py-3 text-right text-ink">{b ? <>{int(b.above_threshold)} <span className="text-muted">of {int(b.windows)}</span></> : "n/a"}</td>
                    <td className="px-5 py-3 text-right"><Link href={`/app/machines?tab=rig&bearing=${c.id}#bearing`}>Open</Link></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
