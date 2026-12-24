import { NextResponse } from "next/server";
import { refuseOverBudget } from "@/lib/budget-gate";
import { callEngine, repairFrom } from "@/lib/engine";

export const maxDuration = 300;

/**
 * Re-runs the pipeline from the first agent whose figures the engine
 * calculates, then rewrites the summary. Everything after Capacity Planning
 * quotes those figures, so updating the tables alone would leave the prose
 * around them wrong. Eight agents and a synthesis, all billed.
 */
export async function POST(
  _req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const refused = await refuseOverBudget(id);
  if (refused) return refused;

  const repaired = await repairFrom(id, "capacity-planner");
  const result = repaired.ok ? await callEngine("regenerate-report", id) : repaired;

  const status = result.ok ? 200 : result.code === "run_in_progress" ? 409 : 500;
  return NextResponse.json(result, { status });
}
