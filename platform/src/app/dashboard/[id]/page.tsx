"use client";

import { useEffect, useCallback, useState, use } from "react";
import { SiteHeader } from "@/components/SiteHeader";
import { Eyebrow } from "@/components/Eyebrow";
import { ApiKeyDialog } from "@/components/ApiKeyDialog";
import { AGENT_ROSTER } from "@/lib/agents/roster";
import { ActiveVerb } from "@/components/ActiveVerb";
import { AssumptionsPanel } from "@/components/AssumptionsPanel";
import { ReportChecks } from "@/components/ReportChecks";
import { formatElapsed, formatTotalElapsed } from "@/lib/format-elapsed";
import {
  FULL_COST_SINCE,
  formatTokens,
  formatUsd,
  RATES_VERIFIED_ON,
  summarizeConsumption,
} from "@/lib/token-cost";
import type { Engagement, ModelCall, PhaseRun, Report } from "@/lib/db/schema";

interface EngagementData {
  engagement: Engagement;
  runs: PhaseRun[];
  calls: ModelCall[];
  report: Report | null;
}

/** One figure in the consumption strip: mono label above a lining-figure value. */
function Meta({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div title={title}>
      <dt className="mono-face text-label tracking-[0.14em] uppercase text-ink/60">{label}</dt>
      <dd className="mt-1 text-small tabular-nums">{value}</dd>
    </div>
  );
}

const statusDot: Record<string, string> = {
  pending: "bg-ink/15",
  running: "bg-amber node-active",
  completed: "bg-lime",
  failed: "bg-rust",
};

export default function EngagementDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [data, setData] = useState<EngagementData | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await fetch(`/api/engagements/${id}`, { cache: "no-store" });
    if (res.ok) setData(await res.json());
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  // The engine marks the engagement 'running' in the database for as long as
  // it holds it. Polling on that, not only on this tab's own request, is what
  // keeps a reload mid-run showing progress instead of an idle Run button.
  const inFlight = data?.engagement.status === "running";
  const polling = running || inFlight;

  useEffect(() => {
    if (!polling) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [polling, load]);

  async function handleRun(action: "run" | "recalculate" = "run") {
    setRunning(true);
    setError(null);
    const res = await fetch(`/api/engagements/${id}/${action}`, { method: "POST" });
    const body = await res.json();
    setRunning(false);
    // 409 means another tab's run holds the engagement. That run is fine, and
    // the poll above is already following it — nothing here failed.
    if (res.status !== 409 && (!res.ok || !body.ok)) {
      setError(body.error ?? "Pipeline run failed.");
    }
    load();
  }

  if (!data) {
    return (
      <div className="min-h-screen bg-paper text-ink">
        <SiteHeader meta="Engagement" />
      <ApiKeyDialog />
        <main className="max-w-[900px] mx-auto px-6 py-24 text-ink/60 mono-face text-small">Loading…</main>
      </div>
    );
  }

  const { engagement, runs, calls, report } = data;
  // Runs arrive oldest first, so the Map keeps each agent's newest attempt.
  const runByAgent = new Map(runs.map((r) => [r.agentKey, r]));
  const pipelineDone = engagement.status === "completed" && report;

  // The engine resumes at the first agent with no completed artifact, and the
  // button says so — "Run" on a half-finished engagement reads as starting
  // over, and the whole point is that the finished half is not paid for twice.
  const completed = new Set(runs.filter((r) => r.status === "completed").map((r) => r.agentKey));
  const resumeFrom =
    completed.size > 0 ? AGENT_ROSTER.find((a) => !completed.has(a.key)) : undefined;
  const lastFailure = !polling
    ? [...runByAgent.values()].find((r) => r.status === "failed")
    : undefined;
  const totalElapsed = formatTotalElapsed(runs);
  const consumption = summarizeConsumption([...runs, ...calls]);
  const costReadsLow = runs.some((r) => (r.completedAt ?? r.startedAt ?? FULL_COST_SINCE) < FULL_COST_SINCE);

  return (
    <div className="min-h-screen bg-paper text-ink">
      <SiteHeader meta="Engagement" />

      <main className="max-w-[900px] mx-auto px-6 py-14">
        <Eyebrow>{engagement.phase}</Eyebrow>
        <h1 className="display-face mt-4 text-[clamp(1.8rem,3.4vw,2.5rem)] font-bold tracking-[-0.02em]">
          {engagement.customerName}
        </h1>
        <p className="mt-3 text-ink/70 text-body max-w-[60ch]">{engagement.objective}</p>

        <div className="mt-10 flex flex-wrap gap-4">
          {!pipelineDone && (
            <button
              onClick={() => handleRun()}
              disabled={polling || engagement.status === "completed"}
              className="mono-face text-label tracking-[0.12em] uppercase bg-ink text-paper px-6 py-4 hover:bg-rust transition-colors disabled:opacity-50"
            >
              {polling
                ? "Running pipeline…"
                : resumeFrom
                  ? `Resume from ${resumeFrom.name} →`
                  : "Run agent pipeline →"}
            </button>
          )}
          {pipelineDone && (
            <a
              href={`/api/engagements/${id}/report`}
              target="_blank"
              rel="noreferrer"
              className="mono-face text-label tracking-[0.12em] uppercase bg-lime text-ink dark:text-paper px-6 py-4 hover:opacity-80 transition-opacity"
            >
              View enterprise report →
            </a>
          )}
        </div>

        {error ? (
          <p className="mt-4 text-rustink text-small">{error}</p>
        ) : lastFailure?.errorMessage ? (
          // The request that failed may belong to a tab closed long ago. The
          // reason is in the database, so it survives the reload.
          <p className="mt-4 text-rustink text-small max-w-[70ch]">
            {lastFailure.agentName} stopped: {lastFailure.errorMessage}
          </p>
        ) : null}

        <AssumptionsPanel
          key={engagement.id}
          engagement={engagement}
          disabled={polling}
          canRecalculate={Boolean(pipelineDone)}
          onSaved={load}
          onRecalculate={() => handleRun("recalculate")}
        />

        {pipelineDone && !polling && <ReportChecks engagementId={id} version={report.id} />}

        <div className="mt-14">
          <Eyebrow>Pipeline status</Eyebrow>

          {/* Runtime alone was one figure hanging off the eyebrow. With
              consumption beside it there are four, so they get a proper strip —
              the same label-over-value pattern the report masthead uses, which
              wraps on a narrow window instead of compressing. */}
          {totalElapsed || consumption.promptTokens > 0 ? (
            <dl className="mt-5 flex flex-wrap gap-x-10 gap-y-4">
              {totalElapsed ? <Meta label="Agent runtime" value={totalElapsed} /> : null}
              {consumption.promptTokens > 0 ? (
                <Meta
                  label="Input tokens"
                  value={formatTokens(consumption.promptTokens)}
                  title={`${consumption.promptTokens.toLocaleString("en-US")} input tokens`}
                />
              ) : null}
              {consumption.completionTokens > 0 ? (
                <Meta
                  label="Output tokens"
                  value={formatTokens(consumption.completionTokens)}
                  title={`${consumption.completionTokens.toLocaleString("en-US")} output tokens`}
                />
              ) : null}
              {consumption.costUsd !== null ? (
                <Meta
                  label="Est. cost"
                  value={formatUsd(consumption.costUsd)}
                  title={`Estimated from published list rates verified ${RATES_VERIFIED_ON}. Excludes prompt-cache discounts.${
                    costReadsLow
                      ? ` Runs before ${FULL_COST_SINCE} did not record reasoning tokens or the summary, so the real cost was higher.`
                      : ""
                  }`}
                />
              ) : null}
            </dl>
          ) : null}
          <div className="mt-6 divide-y divide-ink/12 border-t border-b border-ink/12">
            {AGENT_ROSTER.map((agent, i) => {
              const run = runByAgent.get(agent.key);
              const status = run?.status ?? "pending";
              const elapsed = formatElapsed(run?.startedAt, run?.completedAt);
              return (
                <div key={agent.key} className="flex items-center justify-between gap-4 py-4">
                  <div className="flex items-center gap-4 min-w-0">
                    <span className="mono-face text-label text-rustink shrink-0">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <div className="min-w-0">
                      <div className="text-small font-medium truncate">{agent.name}</div>
                      <div className="mono-face text-label tracking-[0.1em] uppercase text-ink/60 truncate">
                        {agent.phaseLabel}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    {elapsed ? (
                      <span className="mono-face text-label tracking-[0.1em] text-ink/60 tabular-nums">
                        {elapsed}
                      </span>
                    ) : null}
                    <span className="mono-face text-label tracking-[0.1em] uppercase text-ink/60">
                      {status === "running" ? (
                        <ActiveVerb verbs={agent.activeVerbs} seed={i} />
                      ) : (
                        status
                      )}
                    </span>
                    <span className={`w-2 h-2 rounded-full ${statusDot[status] ?? "bg-ink/15"}`} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </main>
    </div>
  );
}
