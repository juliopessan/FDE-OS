import assert from "node:assert/strict";
import { test } from "node:test";
import {
  engagementFieldError,
  MAX_INTAKE_CHARS,
  MAX_JSON_BODY_BYTES,
  MAX_SHORT_FIELD_CHARS,
  readBody,
  readJson,
} from "./limits";

const post = (body: BodyInit, headers?: HeadersInit) =>
  new Request("http://localhost/", { method: "POST", body, headers, duplex: "half" } as RequestInit);

test("a body at the limit is read whole, one byte more is refused", async () => {
  assert.equal((await readBody(post("abcd"), 4))?.toString(), "abcd");
  assert.equal(await readBody(post("abcde"), 4), null);
});

test("a declared length over the limit is refused", async () => {
  assert.equal(await readBody(post("a", { "content-length": "99" }), 4), null);
});

test("a stream with no declared length stops being read at the limit", async () => {
  let sent = 0;
  const endless = new ReadableStream({
    pull(c) {
      sent += 1;
      c.enqueue(new Uint8Array(10));
    },
  });
  assert.equal(await readBody(post(endless), 100), null);
  assert.ok(sent < 20, `read ${sent} chunks`);
});

test("JSON bodies: object accepted, anything else refused with a reason", async () => {
  assert.deepEqual(await readJson(post('{"a":1}')), { ok: true, body: { a: 1 } });
  for (const bad of ["", "{", "[]", "null", '"x"']) {
    const r = await readJson(post(bad));
    assert.equal(!r.ok && r.status, 400, bad);
  }
  const big = await readJson(post("x".repeat(MAX_JSON_BODY_BYTES + 1)));
  assert.equal(!big.ok && big.status, 413);
});

test("engagement fields: length and type", () => {
  assert.equal(engagementFieldError({ customerName: "Acme", industry: null }), null);
  assert.equal(engagementFieldError({ customerName: "x".repeat(MAX_SHORT_FIELD_CHARS) }), null);
  assert.match(engagementFieldError({ customerName: "x".repeat(MAX_SHORT_FIELD_CHARS + 1) })!, /301.*300/);
  assert.match(engagementFieldError({ rawIntake: "x".repeat(MAX_INTAKE_CHARS + 1) })!, /200,000/);
  assert.match(engagementFieldError({ objective: { a: 1 } })!, /must be text/);
});
