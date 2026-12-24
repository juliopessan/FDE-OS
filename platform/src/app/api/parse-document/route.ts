import { NextRequest, NextResponse } from "next/server";
import {
  MAX_DOCUMENT_BYTES,
  MAX_INTAKE_CHARS,
  MAX_UPLOAD_BODY_BYTES,
  readBody,
  tooLong,
} from "@/lib/limits";

export const runtime = "nodejs";

const TOO_LARGE = `This file is too large. The limit is ${MAX_DOCUMENT_BYTES / 1024 / 1024} MB.`;

/** The extracted text, unless it is longer than an engagement may hold. */
function textResponse(text: string) {
  return text.length > MAX_INTAKE_CHARS
    ? NextResponse.json(
        { error: tooLong("This document", text.length, MAX_INTAKE_CHARS) },
        { status: 413 }
      )
    : NextResponse.json({ text });
}

export async function POST(req: NextRequest) {
  const raw = await readBody(req, MAX_UPLOAD_BODY_BYTES);
  if (!raw) return NextResponse.json({ error: TOO_LARGE }, { status: 413 });

  const formData = await new Response(new Uint8Array(raw), {
    headers: { "Content-Type": req.headers.get("content-type") ?? "" },
  })
    .formData()
    .catch(() => null);
  const file = formData?.get("file");

  if (!file || !(file instanceof File)) {
    return NextResponse.json({ error: "No file provided." }, { status: 400 });
  }

  if (file.size > MAX_DOCUMENT_BYTES) {
    return NextResponse.json({ error: TOO_LARGE }, { status: 413 });
  }

  const name = file.name.toLowerCase();
  const buffer = Buffer.from(await file.arrayBuffer());

  try {
    if (name.endsWith(".pdf")) {
      const pdfParse = (await import("pdf-parse")).default;
      const result = await pdfParse(buffer);
      return textResponse(result.text);
    }

    if (name.endsWith(".docx")) {
      const mammoth = await import("mammoth");
      const result = await mammoth.extractRawText({ buffer });
      return textResponse(result.value);
    }

    // Plain text formats (.txt, .md) — decode directly.
    return textResponse(buffer.toString("utf-8"));
  } catch (err) {
    return NextResponse.json(
      {
        error:
          err instanceof Error
            ? `Could not extract text from ${file.name}: ${err.message}`
            : `Could not extract text from ${file.name}.`,
      },
      { status: 422 }
    );
  }
}
