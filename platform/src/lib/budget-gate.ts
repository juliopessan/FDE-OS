import { NextResponse } from "next/server";
import { budgetError } from "./budget";
import { getEngagementRuns, getModelCalls } from "./db/queries";

/** The refusal to send instead of starting a billed run, or null to go ahead. */
export async function refuseOverBudget(engagementId: string): Promise<NextResponse | null> {
  const limit = process.env.FDE_MAX_COST_USD;
  if (!limit?.trim()) return null;

  const [runs, calls] = await Promise.all([
    getEngagementRuns(engagementId),
    getModelCalls(engagementId),
  ]);
  const error = budgetError(limit, [...runs, ...calls]);
  return error ? NextResponse.json({ ok: false, error }, { status: 402 }) : null;
}
