import type { CashPosition } from "../services/queries/cashPosition";

export type CalmState = "covered" | "attention";

export type CalmSummary = {
  state: CalmState;
  /** What needs a look, in plain words. Empty when everything is covered. */
  reasons: string[];
};

/** Is everything due before the next payday covered, with nothing late or
 *  missing? Drives the "tranquilo" screen's headline. */
export function calmSummary(p: CashPosition): CalmSummary {
  const reasons: string[] = [];
  if (p.deficit) reasons.push("Hay una quincena donde la plata no alcanza.");
  if (p.overdue.length > 0) reasons.push(`Pagos vencidos: ${p.overdue.join(", ")}.`);
  if (p.late_incomes.length > 0) reasons.push(`Ingresos que no llegaron: ${p.late_incomes.join(", ")}.`);
  if (Number(p.free) < 0) reasons.push("Lo libre quedó en negativo.");
  return { state: reasons.length === 0 ? "covered" : "attention", reasons };
}

export function daysUntil(iso: string, todayIso: string): number {
  const a = Date.parse(`${iso}T12:00:00Z`);
  const b = Date.parse(`${todayIso}T12:00:00Z`);
  return Math.round((a - b) / 86_400_000);
}
