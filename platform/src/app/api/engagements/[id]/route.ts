import { NextResponse } from "next/server";
import { and, eq, ne } from "drizzle-orm";
import { db } from "@/lib/db/client";
import { engagements } from "@/lib/db/schema";
import { getEngagementRuns, getLatestReport, getModelCalls } from "@/lib/db/queries";

export async function GET(
  _req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const [engagement] = await db.select().from(engagements).where(eq(engagements.id, id));

  if (!engagement) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }

  const runs = await getEngagementRuns(id);
  const calls = await getModelCalls(id);
  const report = await getLatestReport(id);

  return NextResponse.json({ engagement, runs, calls, report: report ?? null });
}

const LIMITS = {
  hourlyRate: { min: 0.01, max: 10_000 },
  weeklyHours: { min: 1, max: 60 },
  bufferPct: { min: 0, max: 100 },
} as const;

/** A real calendar day within ten years, so a typo cannot plan a century. */
function isStartDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const day = new Date(`${value}T00:00:00Z`);
  return (
    !Number.isNaN(day.getTime()) &&
    day.toISOString().startsWith(value) &&
    Math.abs(day.getUTCFullYear() - new Date().getUTCFullYear()) <= 10
  );
}

/** Sets the assumptions the engine calculates with. Null clears one. */
export async function PATCH(
  req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const body = (await req.json().catch(() => ({}))) as Record<string, unknown>;
  const changes: Partial<typeof engagements.$inferInsert> = {};

  for (const key of ["hourlyRate", "weeklyHours", "bufferPct"] as const) {
    if (!(key in body)) continue;
    const value = body[key];
    const { min, max } = LIMITS[key];
    if (value !== null && (typeof value !== "number" || !(value >= min && value <= max))) {
      return NextResponse.json(
        { error: `${key} must be between ${min} and ${max}, or empty.` },
        { status: 400 }
      );
    }
    changes[key] = value;
  }
  if ("rateCurrency" in body) {
    if (typeof body.rateCurrency !== "string" || !/^[A-Z]{3}$/.test(body.rateCurrency)) {
      return NextResponse.json(
        { error: "Currency must be a three-letter code, such as USD." },
        { status: 400 }
      );
    }
    changes.rateCurrency = body.rateCurrency;
  }
  if ("startDate" in body) {
    if (body.startDate !== null && !isStartDate(body.startDate)) {
      return NextResponse.json(
        { error: "Start date must be a real date, such as 2027-01-04, or empty." },
        { status: 400 }
      );
    }
    changes.startDate = body.startDate;
  }
  if (Object.keys(changes).length === 0) {
    return NextResponse.json({ error: "Nothing to change." }, { status: 400 });
  }

  // Not while the engine is calculating with the old values. updatedAt stays
  // untouched: it is the running engine's heartbeat.
  const updated = await db
    .update(engagements)
    .set(changes)
    .where(and(eq(engagements.id, id), ne(engagements.status, "running")))
    .returning({ id: engagements.id });
  if (updated.length === 0) {
    return NextResponse.json(
      { error: "This engagement is running or does not exist. Try again when it finishes." },
      { status: 409 }
    );
  }
  return NextResponse.json({ ok: true });
}
