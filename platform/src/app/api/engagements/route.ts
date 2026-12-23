import { NextRequest, NextResponse } from "next/server";
import { nanoid } from "nanoid";
import { and, desc, inArray, isNull } from "drizzle-orm";
import { db } from "@/lib/db/client";
import { engagements, modelCalls } from "@/lib/db/schema";

export async function GET() {
  const rows = await db.select().from(engagements).orderBy(desc(engagements.createdAt));
  return NextResponse.json({ engagements: rows });
}

export async function POST(req: NextRequest) {
  const body = await req.json();

  if (!body.customerName || !body.objective) {
    return NextResponse.json(
      { error: "customerName and objective are required." },
      { status: 400 }
    );
  }

  const id = nanoid();
  await db.insert(engagements).values({
    id,
    customerName: body.customerName,
    industry: body.industry ?? null,
    companySize: body.companySize ?? null,
    objective: body.objective,
    currentBaseline: body.currentBaseline ?? null,
    constraints: body.constraints ?? null,
    rawIntake: body.rawIntake ?? null,
    phase: "qualification",
    status: "active",
  });

  // The brief was extracted before this engagement existed. Its cost belongs here.
  const callIds: string[] = Array.isArray(body.extractionCallIds)
    ? body.extractionCallIds.filter((c: unknown) => typeof c === "string").slice(0, 50)
    : [];
  if (callIds.length > 0) {
    await db
      .update(modelCalls)
      .set({ engagementId: id })
      .where(and(inArray(modelCalls.id, callIds), isNull(modelCalls.engagementId)));
  }

  return NextResponse.json({ id }, { status: 201 });
}
