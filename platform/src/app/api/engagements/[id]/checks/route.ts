import { NextResponse } from "next/server";
import { callEngine } from "@/lib/engine";

export const maxDuration = 30;

/** Checks the stored report for known defects. Free: no model is called. */
export async function GET(
  _req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const result = await callEngine("check", id);
  return NextResponse.json(result, { status: result.ok ? 200 : 404 });
}
