import { asc, desc, eq } from "drizzle-orm";
import { db } from "./client";
import { modelCalls, phaseRuns, reports } from "./schema";

/**
 * Reads the dashboard and the report route need.
 *
 * These used to live in the pipeline module, which meant a route that only
 * wanted to list phase runs pulled in the model client and every agent prompt
 * behind it. The pipeline now runs in the Python engine; what stayed behind is
 * this — plain queries against tables Drizzle owns.
 *
 * Both queries order explicitly. SQLite returns rows in whatever order the
 * plan produces, which is usually insertion order and is not promised to be —
 * and "usually" is not good enough for "which report is the latest".
 */

/** Oldest first, so a caller that keys by agent keeps the newest attempt. */
export async function getEngagementRuns(engagementId: string) {
  return db
    .select()
    .from(phaseRuns)
    .where(eq(phaseRuns.engagementId, engagementId))
    .orderBy(asc(phaseRuns.startedAt));
}

/** The synthesis, brief extraction and corrections: billed, but no agent's run. */
export async function getModelCalls(engagementId: string) {
  return db.select().from(modelCalls).where(eq(modelCalls.engagementId, engagementId));
}

export async function getLatestReport(engagementId: string) {
  const [latest] = await db
    .select()
    .from(reports)
    .where(eq(reports.engagementId, engagementId))
    .orderBy(desc(reports.version))
    .limit(1);
  return latest;
}
