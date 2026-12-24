/**
 * An optional ceiling on what one engagement may spend on models.
 *
 * FDE_MAX_COST_USD unset means no ceiling. It is checked before a billed run
 * starts, not during one, so the run that crosses it still finishes.
 */

import { formatUsd, summarizeConsumption } from "./token-cost";

type Calls = Parameters<typeof summarizeConsumption>[0];

/** Why a billed run must not start, or null when it may. */
export function budgetError(limit: string | undefined, calls: Calls): string | null {
  const raw = limit?.trim();
  if (!raw) return null;

  const max = Number(raw);
  // A mistyped limit must not read as "no limit".
  if (!Number.isFinite(max) || max < 0) {
    return `FDE_MAX_COST_USD is "${raw}", which is not an amount in dollars. Fix or remove it.`;
  }

  const spent = summarizeConsumption(calls).costUsd ?? 0;
  if (spent < max) return null;
  return (
    `This engagement has spent an estimated ${formatUsd(spent)}, and the limit is ` +
    `${formatUsd(max)}. Raise FDE_MAX_COST_USD to run it again.`
  );
}
