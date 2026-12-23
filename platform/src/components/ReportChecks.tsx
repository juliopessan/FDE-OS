"use client";

import { useEffect, useState } from "react";
import { Eyebrow } from "@/components/Eyebrow";
import type { EngineResult } from "@/lib/engine";

/** What the free checks found in the finished report, before a client does. */
export function ReportChecks({ engagementId, version }: { engagementId: string; version: string }) {
  const [result, setResult] = useState<EngineResult | null>(null);

  useEffect(() => {
    let current = true;
    fetch(`/api/engagements/${engagementId}/checks`, { cache: "no-store" })
      .then((res) => res.json())
      .catch(() => ({ ok: false, error: "Could not reach the server." }))
      .then((body) => current && setResult(body));
    return () => {
      current = false;
    };
    // `version` changes when the report is rebuilt, and so must the result.
  }, [engagementId, version]);

  const checks = result?.checks ?? [];

  return (
    <section className="mt-14">
      <Eyebrow>Report checks</Eyebrow>
      <p role="status" className="mt-5 text-small text-ink/70 max-w-[70ch]">
        {!result
          ? "Checking…"
          : !result.ok
            ? result.error
            : result.total === 0
              ? "No known defects found. This does not replace reading the report before you send it."
              : `${result.total} ${result.total === 1 ? "thing" : "things"} to review before the client reads this.`}
      </p>
      {checks.length > 0 && (
        <ul className="mt-5 divide-y divide-ink/12 border-t border-b border-ink/12">
          {checks.map((check) => {
            const count = check.findings.length;
            const row = (
              <>
                <span className="text-small">{check.label}</span>
                <span
                  className={`mono-face text-label tracking-[0.1em] uppercase shrink-0 ${
                    count ? "text-rustink" : "text-ink/60"
                  }`}
                >
                  {!check.applies ? "Not calculated" : count ? `${count} to review ↓` : "Passed"}
                </span>
              </>
            );
            return (
              <li key={check.key}>
                {count ? (
                  <details>
                    <summary className="flex cursor-pointer items-center justify-between gap-4 py-3 min-h-[44px]">
                      {row}
                    </summary>
                    <ul className="pb-4 space-y-4">
                      {check.findings.map((f, i) => (
                        <li key={i} className="text-small max-w-[75ch]">
                          <span className="font-medium">{f.section}.</span> {f.detail}
                          {f.excerpt && (
                            <span className="mt-1 block text-ink/60 [overflow-wrap:anywhere]">“{f.excerpt}”</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : (
                  <div className="flex items-center justify-between gap-4 py-3 min-h-[44px]">{row}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
