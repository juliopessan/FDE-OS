import { NextResponse } from "next/server";
import { callEngine } from "@/lib/engine";
import { getLatestReport } from "@/lib/db/queries";

export const maxDuration = 30;

/**
 * Renders fresh on every request rather than serving a stored document: the
 * engine builds the HTML from the synthesis markdown and the phase artifacts
 * each time, at no model cost, so a fix to the report template or a markdown
 * sanitiser applies to a report generated last week the same as one generated
 * a minute ago.
 *
 * A report written before this existed has no stored markdown to render
 * from — the engine says so, and this falls back to that report's
 * `html_content`, frozen exactly as it looked on the day it was generated.
 * `regenerate-report` upgrades it to the render-on-read form.
 */
export async function GET(
  _req: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;
  const rendered = await callEngine("render-report", id);

  if (rendered.ok && rendered.html) {
    return new NextResponse(rendered.html, {
      headers: { "Content-Type": "text/html; charset=utf-8" },
    });
  }

  const legacy = await getLatestReport(id);
  if (legacy?.htmlContent) {
    return new NextResponse(legacy.htmlContent, {
      headers: { "Content-Type": "text/html; charset=utf-8" },
    });
  }

  return NextResponse.json(
    { error: rendered.error ?? "Report not generated yet." },
    { status: 404 }
  );
}
