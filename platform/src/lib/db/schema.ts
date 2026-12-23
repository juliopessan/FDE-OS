import { sql } from "drizzle-orm";
import { sqliteTable, text, integer, real } from "drizzle-orm/sqlite-core";

export const engagements = sqliteTable("engagements", {
  id: text("id").primaryKey(),
  customerName: text("customer_name").notNull(),
  industry: text("industry"),
  companySize: text("company_size"),
  objective: text("objective").notNull(),
  currentBaseline: text("current_baseline"),
  constraints: text("constraints"),
  rawIntake: text("raw_intake"),
  // Set by the operator, used by the engine's calculations. Null means "not
  // provided" for the rate — which the report says out loud — and "use the
  // method's default" for the other two (engine/fde_engine/calc.py).
  hourlyRate: real("hourly_rate"),
  rateCurrency: text("rate_currency"),
  weeklyHours: real("weekly_hours"),
  bufferPct: real("buffer_pct"),
  /** YYYY-MM-DD. Staffing counts an engagement only once this is set. */
  startDate: text("start_date"),
  phase: text("phase").notNull().default("qualification"),
  status: text("status").notNull().default("active"),
  createdAt: text("created_at")
    .notNull()
    .default(sql`(current_timestamp)`),
  updatedAt: text("updated_at")
    .notNull()
    .default(sql`(current_timestamp)`),
});

export const phaseRuns = sqliteTable("phase_runs", {
  id: text("id").primaryKey(),
  engagementId: text("engagement_id")
    .notNull()
    .references(() => engagements.id, { onDelete: "cascade" }),
  phaseKey: text("phase_key").notNull(),
  agentKey: text("agent_key").notNull(),
  agentName: text("agent_name").notNull(),
  status: text("status").notNull().default("pending"),
  model: text("model"),
  outputMarkdown: text("output_markdown"),
  promptTokens: integer("prompt_tokens"),
  completionTokens: integer("completion_tokens"),
  errorMessage: text("error_message"),
  startedAt: text("started_at"),
  completedAt: text("completed_at"),
  createdAt: text("created_at")
    .notNull()
    .default(sql`(current_timestamp)`),
});

export const reports = sqliteTable("reports", {
  id: text("id").primaryKey(),
  engagementId: text("engagement_id")
    .notNull()
    .references(() => engagements.id, { onDelete: "cascade" }),
  version: integer("version").notNull().default(1),
  // The rendered document is never the source of truth here — the engine
  // renders fresh from this markdown and the stored phase artifacts on every
  // view, so a template or sanitiser fix reaches every past report for free.
  // Nullable because a report written before this column existed has no
  // markdown to render from; the report route falls back to htmlContent for
  // those, frozen as they were on the day they were generated.
  executiveSummaryMarkdown: text("executive_summary_markdown"),
  htmlContent: text("html_content"),
  generatedAt: text("generated_at")
    .notNull()
    .default(sql`(current_timestamp)`),
});

/** Inputs and results of the engine's effort and ROI calculations, as JSON. */
export const calculations = sqliteTable("calculations", {
  id: text("id").primaryKey(),
  engagementId: text("engagement_id")
    .notNull()
    .references(() => engagements.id, { onDelete: "cascade" }),
  runId: text("run_id").notNull(),
  kind: text("kind").notNull(),
  inputsJson: text("inputs_json").notNull(),
  resultsJson: text("results_json").notNull(),
  createdAt: text("created_at").notNull(),
});

/**
 * Billed model calls that are not an agent's own phase run: the synthesis, the
 * brief extraction, corrections. engagementId is null between extracting a
 * brief and creating the engagement it becomes.
 */
export const modelCalls = sqliteTable("model_calls", {
  id: text("id").primaryKey(),
  engagementId: text("engagement_id").references(() => engagements.id, {
    onDelete: "cascade",
  }),
  purpose: text("purpose").notNull(),
  model: text("model").notNull(),
  promptTokens: integer("prompt_tokens"),
  completionTokens: integer("completion_tokens"),
  completedAt: text("completed_at").notNull(),
});

/** Hours available per week for each delivery role, over all engagements. */
export const roleCapacity = sqliteTable("role_capacity", {
  role: text("role").primaryKey(),
  weeklyHours: real("weekly_hours").notNull(),
});

export type ModelCall = typeof modelCalls.$inferSelect;
export type Engagement = typeof engagements.$inferSelect;
export type NewEngagement = typeof engagements.$inferInsert;
export type PhaseRun = typeof phaseRuns.$inferSelect;
export type NewPhaseRun = typeof phaseRuns.$inferInsert;
export type Report = typeof reports.$inferSelect;
