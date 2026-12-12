export const FACTOR_NAMES: Record<string, string> = {
  error_ratio: "Error against threshold",
  persistence: "Alarms in recent snapshots",
  trend: "Error trend",
  iso_zone: "ISO zone (estimated)",
  clipping: "Sensor clipping",
  history: "Earlier fault episodes",
};

export function factorName(key: string): string {
  return FACTOR_NAMES[key] ?? key;
}
