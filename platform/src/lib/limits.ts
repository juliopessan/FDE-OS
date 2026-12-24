/**
 * How much a request may carry.
 *
 * Next puts no limit on a route handler's body, so one oversized file would be
 * held in memory whole. The intake also has a price: every agent reads it.
 */

const MB = 1024 * 1024;

export const MAX_DOCUMENT_BYTES = 10 * MB;
/** The multipart envelope around a document of the size above. */
export const MAX_UPLOAD_BODY_BYTES = MAX_DOCUMENT_BYTES + MB;
export const MAX_JSON_BODY_BYTES = 2 * MB;

/** Far above any discovery document, and still a bounded cost per agent. */
export const MAX_INTAKE_CHARS = 200_000;
export const MAX_LONG_FIELD_CHARS = 10_000;
export const MAX_SHORT_FIELD_CHARS = 300;

/**
 * The request body, or null once it passes `maxBytes`. Counted as it arrives:
 * Content-Length can be missing or wrong, so it only serves to refuse early.
 */
export async function readBody(req: Request, maxBytes: number): Promise<Buffer | null> {
  if (Number(req.headers.get("content-length")) > maxBytes) return null;
  if (!req.body) return Buffer.alloc(0);

  const reader = req.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return Buffer.concat(chunks);
    size += value.byteLength;
    if (size > maxBytes) {
      await reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(value);
  }
}

export type JsonBody =
  | { ok: true; body: Record<string, unknown> }
  | { ok: false; status: 400 | 413; error: string };

export async function readJson(req: Request): Promise<JsonBody> {
  const raw = await readBody(req, MAX_JSON_BODY_BYTES);
  if (!raw) return { ok: false, status: 413, error: "This request is too large." };
  try {
    const body: unknown = JSON.parse(raw.toString("utf8"));
    if (body && typeof body === "object" && !Array.isArray(body)) {
      return { ok: true, body: body as Record<string, unknown> };
    }
  } catch {
    // Reported below, with the other bodies that are not an object.
  }
  return { ok: false, status: 400, error: "The request body must be a JSON object." };
}

const ENGAGEMENT_FIELDS = {
  customerName: { label: "Customer", max: MAX_SHORT_FIELD_CHARS },
  industry: { label: "Industry", max: MAX_SHORT_FIELD_CHARS },
  companySize: { label: "Company size", max: MAX_SHORT_FIELD_CHARS },
  objective: { label: "Stated objective", max: MAX_LONG_FIELD_CHARS },
  currentBaseline: { label: "Current baseline", max: MAX_LONG_FIELD_CHARS },
  constraints: { label: "Constraints", max: MAX_LONG_FIELD_CHARS },
  rawIntake: { label: "Full discovery intake", max: MAX_INTAKE_CHARS },
} as const;

/** What is wrong with a new engagement's text fields, or null. */
export function engagementFieldError(body: Record<string, unknown>): string | null {
  for (const [key, { label, max }] of Object.entries(ENGAGEMENT_FIELDS)) {
    const value = body[key];
    if (value === undefined || value === null) continue;
    if (typeof value !== "string") return `${label} must be text.`;
    if (value.length > max) return tooLong(label, value.length, max);
  }
  return null;
}

export function tooLong(label: string, length: number, max: number): string {
  const n = (v: number) => v.toLocaleString("en-US");
  return `${label} has ${n(length)} characters; the limit is ${n(max)}.`;
}
