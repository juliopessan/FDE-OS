import { NextResponse } from "next/server";
import { refuseOverBudget } from "@/lib/budget-gate";
import { callEngine } from "@/lib/engine";

export const maxDuration = 300;

/**
 * Runs the pipeline to the end, resuming at the first agent without a
 * completed artifact. The engine holds the engagement while it works, so a
 * second request for the same engagement is refused with 409 rather than
 * starting a second, fully billed run beside the first.
 */
export async function POST(
  _req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const refused = await refuseOverBudget(id);
  if (refused) return refused;

  const result = await callEngine("run", id);

  const status = result.ok ? 200 : result.code === "run_in_progress" ? 409 : 500;
  return NextResponse.json(result, { status });
}
