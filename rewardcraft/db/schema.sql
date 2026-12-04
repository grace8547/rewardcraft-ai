-- RewardCraft AI — SQLite schema
-- All statements use CREATE TABLE IF NOT EXISTS / CREATE INDEX IF NOT EXISTS
-- so this file is safe to re-execute on every startup.

CREATE TABLE IF NOT EXISTS profile (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    balance         INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at      TEXT    NOT NULL,           -- ISO-8601 UTC
    goals           TEXT    NOT NULL DEFAULT '',
    goal_category   TEXT    NOT NULL DEFAULT 'general'
                            CHECK (goal_category IN ('fitness','learning','creativity','wellness','general')),
    constraints         TEXT NOT NULL DEFAULT '',
    reward_preferences  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS task (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id                  INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    name                        TEXT    NOT NULL,
    description                 TEXT    NOT NULL DEFAULT '',
    point_value                 INTEGER NOT NULL CHECK (point_value BETWEEN 1 AND 10000),
    recurrence                  TEXT    CHECK (recurrence IN ('daily', 'weekly') OR recurrence IS NULL),
    estimated_duration_minutes  INTEGER CHECK (estimated_duration_minutes > 0 OR estimated_duration_minutes IS NULL),
    difficulty                  INTEGER CHECK (difficulty BETWEEN 1 AND 5 OR difficulty IS NULL)
);

CREATE TABLE IF NOT EXISTS reward (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id                  INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    name                        TEXT    NOT NULL,
    description                 TEXT    NOT NULL DEFAULT '',
    cost                        INTEGER NOT NULL CHECK (cost BETWEEN 1 AND 99999),
    desirability                INTEGER CHECK (desirability BETWEEN 1 AND 5 OR desirability IS NULL),
    target_redemptions_per_week REAL    CHECK (target_redemptions_per_week > 0 OR target_redemptions_per_week IS NULL)
);

CREATE TABLE IF NOT EXISTS "transaction" (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id    INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    type          TEXT    NOT NULL CHECK (type IN ('completion', 'redemption')),
    source_name   TEXT    NOT NULL,
    amount        INTEGER NOT NULL,
    balance_after INTEGER NOT NULL CHECK (balance_after >= 0),
    timestamp     TEXT    NOT NULL,             -- ISO-8601, local timezone
    task_id       INTEGER REFERENCES task(id)   ON DELETE SET NULL,
    reward_id     INTEGER REFERENCES reward(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_task_profile   ON task(profile_id);
CREATE INDEX IF NOT EXISTS idx_reward_profile ON reward(profile_id);
CREATE INDEX IF NOT EXISTS idx_txn_profile    ON "transaction"(profile_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_txn_task_id    ON "transaction"(task_id);
CREATE INDEX IF NOT EXISTS idx_txn_reward_id  ON "transaction"(reward_id);
