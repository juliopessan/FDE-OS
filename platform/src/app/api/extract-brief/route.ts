import { NextRequest, NextResponse } from "next/server";
import { callEngineWithInput } from "@/lib/engine";
import { MAX_INTAKE_CHARS, readJson, tooLong } from "@/lib/limits";

export async function POST(req: NextRequest) {
  const parsed = await readJson(req);
  if (!parsed.ok) return NextResponse.json({ error: parsed.error }, { status: parsed.status });

  const { rawIntake } = parsed.body;
  if (!rawIntake || typeof rawIntake !== "string" || !rawIntake.trim()) {
    return NextResponse.json({ error: "rawIntake is required." }, { status: 400 });
  }
  if (rawIntake.length > MAX_INTAKE_CHARS) {
    return NextResponse.json(
      { error: tooLong("This document", rawIntake.length, MAX_INTAKE_CHARS) },
      { status: 413 }
    );
  }

  const result = await callEngineWithInput("extract-brief", rawIntake);
  if (!result.ok) {
    return NextResponse.json({ error: result.error }, { status: 500 });
  }

  return NextResponse.json({ brief: result.brief, callId: result.callId });
}
