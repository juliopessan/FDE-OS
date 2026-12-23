"use client";

import { useState } from "react";
import { Eyebrow } from "@/components/Eyebrow";
import type { Engagement } from "@/lib/db/schema";

const FIELDS = [
  {
    key: "hourlyRate",
    label: "Loaded cost per hour",
    placeholder: "Not provided",
    hint: "What an hour of the client's team costs. Leave empty if they have not said.",
  },
  {
    key: "weeklyHours",
    label: "Billable hours per week",
    placeholder: "25",
    hint: "Per person on the delivery team.",
  },
  {
    key: "bufferPct",
    label: "Effort buffer, %",
    placeholder: "20",
    hint: "The method asks for 15 to 20.",
  },
] as const;

type Key = (typeof FIELDS)[number]["key"];

/**
 * The assumptions behind the calculated figures. They belong to the operator:
 * an agent asked for a labour rate invents a different one on every run.
 */
export function AssumptionsPanel({
  engagement,
  disabled,
  canRecalculate,
  onSaved,
  onRecalculate,
}: {
  engagement: Engagement;
  disabled: boolean;
  canRecalculate: boolean;
  onSaved: () => void;
  onRecalculate: () => void;
}) {
  const [values, setValues] = useState<Record<Key, string>>({
    hourlyRate: engagement.hourlyRate?.toString() ?? "",
    weeklyHours: engagement.weeklyHours?.toString() ?? "",
    bufferPct: engagement.bufferPct?.toString() ?? "",
  });
  const [currency, setCurrency] = useState(engagement.rateCurrency ?? "USD");
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function edit(apply: () => void) {
    apply();
    setDirty(true);
    setSaved(false);
    setError(null);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body: Record<string, number | string | null> = { rateCurrency: currency.toUpperCase() };
    for (const { key, label } of FIELDS) {
      // A comma is the decimal separator on half the keyboards this meets.
      const text = values[key].trim().replace(",", ".");
      const value = text === "" ? null : Number(text);
      if (value !== null && !Number.isFinite(value)) {
        setError(`${label} must be a number.`);
        return;
      }
      body[key] = value;
    }

    setSaving(true);
    try {
      const res = await fetch(`/api/engagements/${engagement.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error ?? "Could not save the assumptions.");
        return;
      }
      setDirty(false);
      setSaved(true);
      onSaved();
    } catch {
      setError("Could not reach the server.");
    } finally {
      setSaving(false);
    }
  }

  const input =
    "w-full bg-transparent border-b border-ink/50 pb-2 text-body tabular-nums placeholder-ink/60 focus:outline-none focus:border-ink transition-colors disabled:opacity-50";
  const label = "mono-face block text-label tracking-[0.14em] uppercase text-ink/60 mb-2";

  return (
    <form onSubmit={save} className="mt-14">
      <Eyebrow>Assumptions</Eyebrow>
      <div className="mt-6 grid grid-cols-1 sm:grid-cols-3 gap-x-8 gap-y-6">
        {FIELDS.map((f) => (
          <div key={f.key}>
            <label htmlFor={f.key} className={label}>
              {f.label}
            </label>
            <div className="flex gap-3">
              {f.key === "hourlyRate" && (
                <input
                  aria-label="Currency"
                  value={currency}
                  maxLength={3}
                  disabled={disabled}
                  onChange={(e) => edit(() => setCurrency(e.target.value))}
                  className={`${input} uppercase !w-14 shrink-0`}
                />
              )}
              <input
                id={f.key}
                inputMode="decimal"
                value={values[f.key]}
                placeholder={f.placeholder}
                disabled={disabled}
                onChange={(e) => edit(() => setValues((v) => ({ ...v, [f.key]: e.target.value })))}
                className={input}
              />
            </div>
            <p className="mt-2 text-small text-ink/60">{f.hint}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-x-6 gap-y-3">
        <button
          type="submit"
          disabled={disabled || saving || !dirty}
          className="mono-face text-label tracking-[0.12em] uppercase border border-ink/25 px-5 py-3 hover:border-ink transition-colors disabled:opacity-40"
        >
          {saving ? "Saving…" : "Save assumptions"}
        </button>
        {canRecalculate && !dirty && (
          <button
            type="button"
            disabled={disabled}
            onClick={onRecalculate}
            className="mono-face text-label tracking-[0.12em] uppercase text-rustink hover:text-peach transition-colors min-h-[44px] disabled:opacity-40"
          >
            Recalculate the report →
          </button>
        )}
        {error ? (
          <p role="alert" className="text-small text-rustink">
            {error}
          </p>
        ) : (
          <p role="status" className="text-small text-ink/60">
            {canRecalculate
              ? saved
                ? "Saved. The report keeps the old figures until you recalculate it."
                : "Recalculating re-runs eight agents and is billed like a new run."
              : saved
                ? "Saved. The next run uses these."
                : null}
          </p>
        )}
      </div>
    </form>
  );
}
