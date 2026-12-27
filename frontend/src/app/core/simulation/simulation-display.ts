import type { SimulationRun } from './simulation.models';

const simulatedTime = new Intl.DateTimeFormat('ro-RO', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'UTC',
});
const wholeUnits = new Intl.NumberFormat('ro-RO');

export function formatRunTime(value: string | null): string {
  const timestamp = value ? Date.parse(value) : NaN;
  return Number.isFinite(timestamp) ? `${simulatedTime.format(timestamp)} UTC` : 'Indisponibil';
}

export function runLabel(run: SimulationRun): string {
  const strategy = run.strategy === 'traditional' ? 'Tradițională' : 'Optimizată';
  return `${strategy} · ${formatRunTime(run.created_at)} · ${run.run_id.slice(0, 8)}`;
}

export function formatUnits(value: bigint | null, decimalPlaces: number, unit: string): string {
  if (value === null) return 'Indisponibil';
  const divisor = 10n ** BigInt(decimalPlaces);
  const fraction = String(value % divisor).padStart(decimalPlaces, '0').replace(/0+$/, '');
  return `${wholeUnits.format(value / divisor)}${fraction ? ',' + fraction : ''} ${unit}`;
}
