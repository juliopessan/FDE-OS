import { createClient } from "@libsql/client";

/**
 * Minimal bootstrap: creates tables directly (no migration history) so a fresh
 * clone works without running drizzle-kit generate/push. Switch to drizzle-kit
 * migrations once the schema stabilizes.
 */
async function main() {
  const client = createClient({
    url: process.env.DATABASE_URL ?? "file:./local.db",
  });

  await client.execute(`
    CREATE TABLE IF NOT EXISTS engagements (
      id TEXT PRIMARY KEY,
      customer_name TEXT NOT NULL,
      industry TEXT,
      company_size TEXT,
      objective TEXT NOT NULL,
      current_baseline TEXT,
      constraints TEXT,
      raw_intake TEXT,
      phase TEXT NOT NULL DEFAULT 'qualification',
      status TEXT NOT NULL DEFAULT 'active',
      created_at TEXT NOT NULL DEFAULT (current_timestamp),
      updated_at TEXT NOT NULL DEFAULT (current_timestamp)
    );
  `);

  // Idempotent forward-migration for databases created before raw_intake existed.
  try {
    await client.execute(`ALTER TABLE engagements ADD COLUMN raw_intake TEXT;`);
  } catch {
    // Column already exists — safe to ignore.
  }

  await client.execute(`
    CREATE TABLE IF NOT EXISTS phase_runs (
      id TEXT PRIMARY KEY,
      engagement_id TEXT NOT NULL REFERENCES engagements(id) ON DELETE CASCADE,
      phase_key TEXT NOT NULL,
      agent_key TEXT NOT NULL,
      agent_name TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending',
      model TEXT,
      output_markdown TEXT,
      prompt_tokens INTEGER,
      completion_tokens INTEGER,
      error_message TEXT,
      started_at TEXT,
      completed_at TEXT,
      created_at TEXT NOT NULL DEFAULT (current_timestamp)
    );
  `);

  await client.execute(`
    CREATE TABLE IF NOT EXISTS reports (
      id TEXT PRIMARY KEY,
      engagement_id TEXT NOT NULL REFERENCES engagements(id) ON DELETE CASCADE,
      version INTEGER NOT NULL DEFAULT 1,
      executive_summary_markdown TEXT,
      html_content TEXT,
      generated_at TEXT NOT NULL DEFAULT (current_timestamp)
    );
  `);

  await migrateReportsToRenderOnRead(client);

  console.log("Database schema is ready.");
}

/**
 * A database created before this column existed has `html_content TEXT NOT
 * NULL` — a constraint SQLite has no ALTER for, so satisfying it means
 * rebuilding the table. Existing rows keep their html_content exactly as
 * generated (there is no markdown to recover it from) and get a NULL
 * executive_summary_markdown, which the report route reads as "render this
 * one from its frozen HTML instead."
 *
 * Guarded on the column already being nullable, so a database created fresh
 * by the CREATE TABLE above — where it already is — skips this entirely.
 */
async function migrateReportsToRenderOnRead(
  client: ReturnType<typeof createClient>
) {
  const columns = await client.execute(`PRAGMA table_info(reports);`);
  const htmlContent = columns.rows.find((r) => r.name === "html_content");
  if (!htmlContent || htmlContent.notnull === 0) return;

  // A prior run of this function could have been interrupted after creating
  // the staging table but before the swap — drop it and start clean.
  await client.execute(`DROP TABLE IF EXISTS reports_migrating;`);

  const before = await client.execute(`SELECT COUNT(*) AS n FROM reports;`);

  await client.batch(
    [
      `CREATE TABLE reports_migrating (
        id TEXT PRIMARY KEY,
        engagement_id TEXT NOT NULL REFERENCES engagements(id) ON DELETE CASCADE,
        version INTEGER NOT NULL DEFAULT 1,
        executive_summary_markdown TEXT,
        html_content TEXT,
        generated_at TEXT NOT NULL DEFAULT (current_timestamp)
      )`,
      `INSERT INTO reports_migrating
         (id, engagement_id, version, html_content, generated_at)
       SELECT id, engagement_id, version, html_content, generated_at FROM reports`,
      `DROP TABLE reports`,
      `ALTER TABLE reports_migrating RENAME TO reports`,
    ],
    "write"
  );

  const after = await client.execute(`SELECT COUNT(*) AS n FROM reports;`);
  if (after.rows[0].n !== before.rows[0].n) {
    throw new Error(
      `Report migration lost rows: had ${before.rows[0].n}, now ${after.rows[0].n}.`
    );
  }
  console.log(
    `Migrated ${after.rows[0].n} existing report(s) to the render-on-read schema.`
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
