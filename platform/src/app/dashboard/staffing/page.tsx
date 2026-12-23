"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { SiteHeader } from "@/components/SiteHeader";
import { Eyebrow } from "@/components/Eyebrow";
import { ApiKeyDialog } from "@/components/ApiKeyDialog";
import type { EngineResult, StaffingPlan } from "@/lib/engine";

const LABEL = "mono-face text-label tracking-[0.14em] uppercase text-ink/60";
const INPUT =
  "bg-transparent border-b border-ink/50 pb-2 text-body tabular-nums placeholder-ink/60 focus:outline-none focus:border-ink transition-colors";

function day(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** Hours without a trailing ".0". */
const h = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 1 });

function headline(plan: StaffingPlan): string {
  if (plan.weeks.length === 0) return "No demand from this week on. Give an engagement a start date to plan it.";
  const short = plan.roles.filter((r) => r.shortWeeks > 0);
  if (short.length > 0) {
    return short
      .map((r) => `${r.label}: up to ${h(r.maxShort)} h a week short, first in the week of ${day(r.firstShortWeek!)}.`)
      .join(" ");
  }
  const unset = plan.roles.filter((r) => r.capacity === null && r.peakHours > 0);
  return unset.length > 0
    ? `Set the capacity of ${unset.map((r) => r.label).join(", ")} to see shortages.`
    : "Every week fits the capacity you set.";
}

export default function StaffingPage() {
  const [plan, setPlan] = useState<StaffingPlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const body = (await (await fetch("/api/staffing", { cache: "no-store" })).json()) as EngineResult;
      if (body.ok && body.plan) setPlan(body.plan);
      else setError(body.error ?? "Could not calculate the plan.");
    } catch {
      setError("Could not reach the server.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(url: string, body: Record<string, unknown>) {
    setError(null);
    try {
      const res = await fetch(url, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        setError((await res.json()).error ?? "Could not save.");
        return;
      }
      await load();
    } catch {
      setError("Could not reach the server.");
    }
  }

  function saveCapacity(role: string, text: string, current: number | null) {
    const value = text.trim() === "" ? null : Number(text.trim().replace(",", "."));
    if (value === current) return;
    if (value !== null && !Number.isFinite(value)) {
      setError("Hours per week must be a number.");
      return;
    }
    save("/api/staffing", { role, weeklyHours: value });
  }

  return (
    <div className="min-h-screen bg-paper text-ink">
      <SiteHeader meta="Capacity" />
      <ApiKeyDialog />

      <main className="max-w-[1180px] mx-auto px-6 py-14">
        <Eyebrow>Staffing</Eyebrow>
        <h1 className="display-face mt-4 text-[clamp(1.8rem,3.4vw,2.5rem)] font-bold tracking-[-0.02em]">
          Demand by role
        </h1>
        <p role="status" className="mt-3 text-ink/70 text-body max-w-[70ch]">
          {plan ? headline(plan) : error ? null : "Calculating…"}
        </p>
        {error && (
          <p role="alert" className="mt-3 text-small text-rustink">
            {error}
          </p>
        )}

        {plan && (
          <>
            <section className="mt-12">
              <Eyebrow>Hours available per week</Eyebrow>
              <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-x-8 gap-y-6">
                {plan.roles.map((r) => (
                  <div key={r.key}>
                    <label htmlFor={`capacity-${r.key}`} className={`${LABEL} block mb-2`}>
                      {r.label}
                    </label>
                    <input
                      id={`capacity-${r.key}`}
                      key={`${r.key}-${r.capacity}`}
                      defaultValue={r.capacity ?? ""}
                      placeholder="Not set"
                      inputMode="decimal"
                      onBlur={(e) => saveCapacity(r.key, e.target.value, r.capacity)}
                      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                      className={`${INPUT} w-full`}
                    />
                    <p className="mt-2 text-small text-ink/60">
                      {r.peakWeek ? `Peak ${h(r.peakHours)} h, week of ${day(r.peakWeek)}` : "No demand"}
                    </p>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-small text-ink/60">Over the whole team. One person is about 25 billable hours.</p>
            </section>

            {plan.weeks.length > 0 && (
              <section className="mt-14">
                <Eyebrow>Hours needed per week</Eyebrow>
                <div className="mt-6 overflow-x-auto">
                  <table className="w-full min-w-[640px] text-small tabular-nums border-t border-ink/12">
                    <thead>
                      <tr className="border-b border-ink/12">
                        <th scope="col" className={`${LABEL} text-left font-normal py-3 pr-4`}>
                          Week of
                        </th>
                        {plan.roles.map((r) => (
                          <th key={r.key} scope="col" className={`${LABEL} text-right font-normal py-3 pl-4 align-bottom`}>
                            {r.label}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {plan.weeks.map((w) => (
                        <tr key={w.week} className="border-b border-ink/12 align-top">
                          <th scope="row" className="text-left font-normal py-3 pr-4 whitespace-nowrap">
                            {day(w.week)}
                          </th>
                          {plan.roles.map((r) => {
                            const cell = w.roles[r.key];
                            return (
                              <td
                                key={r.key}
                                title={cell.by.map((b) => `${b.name}: ${h(b.hours)} h`).join("\n") || undefined}
                                className="text-right py-3 pl-4"
                              >
                                {cell.hours ? h(cell.hours) : <span className="text-ink/60">–</span>}
                                {cell.short > 0 && (
                                  <span className="block text-rustink">{h(cell.short)} short</span>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-4 text-small text-ink/60 max-w-[75ch]">
                  From each engagement&apos;s estimate, buffer included. Phases run one after another with one
                  person per role, which is the shortest schedule and not a commitment.
                </p>
              </section>
            )}

            <section className="mt-14">
              <Eyebrow>Engagements</Eyebrow>
              <ul className="mt-6 divide-y divide-ink/12 border-t border-b border-ink/12">
                {plan.engagements.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 py-4">
                    <div className="min-w-0">
                      <Link href={`/dashboard/${e.id}`} className="text-small font-medium hover:text-rustink transition-colors">
                        {e.name}
                      </Link>
                      <p className="mt-1 text-small text-ink/60">
                        {!e.hasEstimate
                          ? "No calculated estimate. Run it, or recalculate its report, to plan it."
                          : !e.startDate
                            ? "Not counted until it has a start date."
                            : e.remainingHours
                              ? `${h(e.remainingHours)} h ahead, last week of ${day(e.endWeek!)}`
                              : "All its weeks are in the past."}
                      </p>
                    </div>
                    {e.hasEstimate && (
                      <label className="flex items-center gap-3">
                        <span className={LABEL}>Starts</span>
                        <input
                          type="date"
                          defaultValue={e.startDate ?? ""}
                          onChange={(ev) => {
                            const { value, validity } = ev.target;
                            // While a year is typed the field passes through 0002, 0020 and
                            // 0202, and half a date reads as empty. Neither is an answer.
                            if (validity.badInput || (value && value < "2000")) return;
                            save(`/api/engagements/${e.id}`, { startDate: value || null });
                          }}
                          className={`${INPUT} dark:[color-scheme:dark]`}
                        />
                      </label>
                    )}
                  </li>
                ))}
              </ul>
              {plan.engagements.length === 0 && <p className="mt-6 text-small text-ink/60">No engagements yet.</p>}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
