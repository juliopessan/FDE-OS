import { NextResponse } from "next/server";
import { callEngine } from "@/lib/engine";
import { getLatestReport } from "@/lib/db/queries";

export const maxDuration = 30;

/**
 * The report opens as its own origin, so nothing in it can read this app's API.
 * The engine already escapes what the agents write; this also covers the frozen
 * documents below, which were stored before it did. Scripts draw the diagrams,
 * modals open the print dialog, popups let source links open normally.
 */
const HEADERS = {
  "Content-Type": "text/html; charset=utf-8",
  "Content-Security-Policy":
    "sandbox allow-scripts allow-modals allow-popups allow-popups-to-escape-sandbox",
};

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
    return new NextResponse(rendered.html, { headers: HEADERS });
  }

  const legacy = await getLatestReport(id);
  if (legacy?.htmlContent) {
    return new NextResponse(legacy.htmlContent, { headers: HEADERS });
  }

  return NextResponse.json(
    { error: rendered.error ?? "Report not generated yet." },
    { status: 404 }
  );
}
