import { NextResponse } from "next/server";
import { eq } from "drizzle-orm";
import { db } from "@/lib/db/client";
import { roleCapacity } from "@/lib/db/schema";
import { staffingPlan } from "@/lib/engine";

export const dynamic = "force-dynamic";
export const maxDuration = 30;

/** The roles of engine/fde_engine/calc.py. */
const ROLES = ["fde", "integration", "data", "security"];

export async function GET() {
  const result = await staffingPlan();
  return NextResponse.json(result, { status: result.ok ? 200 : 500 });
}

/** Sets one role's hours per week. Null clears it. */
export async function PATCH(req: Request) {
  const body = (await req.json().catch(() => ({}))) as Record<string, unknown>;
  const { role, weeklyHours } = body;

  if (typeof role !== "string" || !ROLES.includes(role)) {
    return NextResponse.json({ error: `role must be one of ${ROLES.join(", ")}.` }, { status: 400 });
  }
  if (weeklyHours === null) {
    await db.delete(roleCapacity).where(eq(roleCapacity.role, role));
    return NextResponse.json({ ok: true });
  }
  if (typeof weeklyHours !== "number" || !(weeklyHours >= 0 && weeklyHours <= 10_000)) {
    return NextResponse.json(
      { error: "Hours per week must be between 0 and 10,000, or empty." },
      { status: 400 }
    );
  }
  await db
    .insert(roleCapacity)
    .values({ role, weeklyHours })
    .onConflictDoUpdate({ target: roleCapacity.role, set: { weeklyHours } });
  return NextResponse.json({ ok: true });
}
