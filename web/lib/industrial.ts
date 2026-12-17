/** Types of the industrial demonstration facility API (api/industrial_router.py). */
import type { Level } from "@/lib/format";

export type IndSource = "postgresql" | "demo_definition";
export type Origin = "real_public_dataset" | "synthetic" | "live";
export type IndStatus = "NORMAL" | "ADVISORY" | "ALARM" | "NO_SIGNAL";

export type When = { seq: number; timestamp: string | null; elapsed_h: number | null; segment: string };

export type Limits = { advisory: number; alarm: number; direction: "high" | "low"; basis: string };
export type RealSource = {
  dataset: string; dataset_family: string; recording: string; label_kind: "proxy" | "real"; labels: string; rig: string;
  model: string; threshold_rule: string; source_files: string[]; time_axis: "timestamp" | "elapsed" | "window"; note: string | null;
};

export type IndEvent = {
  event_id: string; machine_id: string; component_id: string; sensor_id: string; sensor_name: string; origin: Origin;
  simulated: boolean; severity: "ADVISORY" | "ALARM"; samples: number; start: When; end: When; ongoing: boolean;
  peak_value: number | null; unit: string; peak_score: number | null; threshold: number | null; label_detail: string | null; rule: string;
};

export type IndSensor = {
  sensor_id: string; component_id: string; name: string; stored_type: string; instrument: string; measurement: string; unit: string;
  origin: Origin; origin_text: string; simulated_alerts: boolean; limits: Limits | null; real_source: RealSource | null;
  samples: number; score_kind: string | null; status: IndStatus;
  latest: (When & { value: number | null; score: number | null; threshold: number | null; ratio: number | null; label_detail: string | null }) | null;
  first?: When; last?: When; signal_lost_tail: number; counts?: Record<IndStatus, number>; events: IndEvent[]; sparkline: (number | null)[];
};

export type IndComponent = {
  component_id: string; name: string; type: string; role: string | null; status: IndStatus; origins: Origin[];
  sensor_count: number; active_alerts: number; sensors?: IndSensor[];
};

export type Maintenance = { maintenance_id: string; machine_id: string; component_id: string | null; maintenance_type: string; description: string; performed_at: string | null };

export type IndMachine = {
  machine_id: string; name: string; type: string; duty: string | null; rated: Record<string, string>; status: IndStatus;
  operating_state: { running: boolean; speed_rpm: number | null; sensor_id: string | null; simulated: boolean };
  component_status: Record<IndStatus, number>; sensor_origins: Record<Origin, number>; active_alerts: number; active_alerts_simulated: number;
  components: IndComponent[]; unmapped_sensors: string[];
};

type Common = {
  source: IndSource; disclaimer: string; factory: { id: string; name: string; location: string };
  telemetry: { available: boolean; generator_version?: string; telemetry_sha256?: string; synthetic_start_utc?: string; synthetic_hours?: number; file?: string; manifest?: string; documentation?: string };
  rules: Record<string, string>;
};

export type Facility = Common & {
  origins: Record<Origin, { sensors: number; description: string }>;
  kpis: { machines: number; components: number; sensors: number; active_alerts: number; active_alerts_simulated: number; active_alerts_real_replay: number };
  machines: IndMachine[]; active_alerts: IndEvent[]; maintenance: Maintenance[];
};

export type MachineDetail = Common & IndMachine & { active_alerts: IndEvent[]; events: IndEvent[]; maintenance: Maintenance[] };

export type SensorPoint = { seq: number; timestamp: string | null; elapsed_h: number | null; segment: string; value: number | null; score: number | null; threshold: number | null; status: IndStatus; label: number | null; label_detail: string | null };
export type SensorSeries = Omit<IndSensor, "sparkline"> & { source: IndSource; disclaimer: string; machine_id: string; step: number; points: SensorPoint[] };

export function statusLevel(s: IndStatus | string): Level {
  return ({ NORMAL: "ok", ADVISORY: "advisory", ALARM: "critical", NO_SIGNAL: "unknown" } as Record<string, Level>)[s] ?? "unknown";
}

export function statusWord(s: IndStatus | string): string {
  return ({ NORMAL: "Normal", ADVISORY: "Advisory", ALARM: "Alarm", NO_SIGNAL: "No signal" } as Record<string, string>)[s] ?? s;
}

export const ORIGIN_LABEL: Record<Origin, string> = {
  real_public_dataset: "Real, replayed public data",
  synthetic: "Synthetic",
  live: "Live",
};

/** What a sensor measures, from its unit: a one-letter glyph for drawings and a plain word. */
export function sensorKind(unit: string): { glyph: string; word: string } {
  const map: Record<string, { glyph: string; word: string }> = {
    "mm/s": { glyph: "V", word: "Vibration" }, g: { glyph: "V", word: "Vibration" }, "°C": { glyph: "T", word: "Temperature" },
    "bar(g)": { glyph: "P", word: "Pressure" }, "m³/h": { glyph: "F", word: "Flow" }, rpm: { glyph: "N", word: "Speed" },
    "µm": { glyph: "X", word: "Shaft position" }, A: { glyph: "I", word: "Current" },
  };
  return map[unit] ?? { glyph: "·", word: "Reading" };
}

/** Worst first: what needs attention is listed first. */
export const STATUS_ORDER: Record<string, number> = { ALARM: 0, ADVISORY: 1, NO_SIGNAL: 2, NORMAL: 3 };
