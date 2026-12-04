# Design Document

## Overview

RewardCraft AI is a single-user-at-a-time desktop web app that runs locally via Streamlit. Multiple named profiles each maintain an independent task catalog, reward catalog, points balance, and transaction history. Users earn points by completing tasks and spend them by redeeming rewards. An AI suggester (Google Gemini API) recommends point values and redemption costs; when Gemini is unavailable a deterministic rule-based engine takes over seamlessly. All data lives in one SQLite file on the local machine.

The design follows a clean layered architecture: a thin Streamlit presentation layer calls a service layer, which calls a data access layer (SQLite). The suggestion subsystem is a separate, interchangeable component plugged in by the service layer. No business logic lives in Streamlit page files.

**Key design decisions:**

| Decision | Choice | Rationale |
|---|---|---|
| UI framework | Streamlit | Zero-boilerplate, Python-native, hackathon-appropriate |
| Persistence | SQLite via `sqlite3` stdlib | Zero config, single file, no server |
| AI provider | Google Gemini 2.0 Flash (default, configurable via `GEMINI_MODEL`) | Free-tier API, low latency, simple Python SDK (`google-genai`) |
| Fallback | Rule-based engine (deterministic formula using duration, difficulty, profile context) | No network, always works, same output on every call |
| Navigation | `st.session_state` + single `app.py` dispatcher | Avoids Streamlit multi-page widget-state pitfalls |
| Env config | `python-dotenv` loading `.env` at startup | Standard pattern; keeps key out of source code |
| PBT library | `hypothesis` | Mature Python property-based testing library |

---

## Architecture

The app is structured in four layers. Each layer depends only on the layer directly below it.

```mermaid
graph TD
    UI["Presentation Layer\n(Streamlit pages rendered by app.py)"]
    SVC["Service Layer\n(profile_service, task_service,\nreward_service, transaction_service,\nsuggestion_service)"]
    DAL["Data Access Layer\n(db.py — sqlite3 wrapper\n+ schema migrations)"]
    DB[("SQLite\nrewardcraft.db")]
    SUG["Suggestion Subsystem\n(suggester_factory → GeminiSuggester\nor RuleBasedSuggester)"]

    UI --> SVC
    SVC --> DAL
    DAL --> DB
    SVC --> SUG
```

**Directory layout:**

```
rewardcraft/
├── app.py                      # Entry point: st.session_state dispatcher
├── .env                        # GEMINI_API_KEY (git-ignored)
├── requirements.txt
├── views/
│   ├── profile_select.py       # Profile selection / creation screen
│   ├── dashboard.py            # Main dashboard (task list, reward list, balance)
│   ├── task_form.py            # Add / edit task with AI suggestion
│   ├── reward_form.py          # Add / edit reward with AI suggestion
│   ├── history.py              # Transaction history with pagination
│   └── profile_context.py      # Profile context editing screen (goals, category, constraints, reward preferences)
├── services/
│   ├── profile_service.py
│   ├── task_service.py
│   ├── reward_service.py
│   ├── transaction_service.py
│   └── suggestion_service.py
├── suggesters/
│   ├── base.py                 # Abstract BaseSuggester interface
│   ├── gemini_suggester.py
│   ├── rule_based_suggester.py
│   └── suggester_factory.py
├── db/
│   ├── db.py                   # Connection helpers, schema init
│   └── schema.sql              # CREATE TABLE statements
├── models/
│   └── models.py               # Dataclasses: Profile, Task, Reward, Transaction, Suggestion, ProfileContext
└── config.py                   # Loads .env, exposes settings
```

**Request flow — task completion example:**

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant P as dashboard.py
    participant TS as task_service
    participant D as db.py

    U->>P: clicks "Complete Task"
    P->>TS: complete_task(profile_id, task_id)
    TS->>TS: check ownership (profile_id matches task.profile_id)
    TS->>TS: check recurrence rule (by task_id)
    TS->>D: BEGIN TRANSACTION
    TS->>D: INSERT transaction row (with task_id)
    TS->>D: UPDATE profile balance
    D-->>TS: COMMIT OK
    TS-->>P: Transaction dataclass (with new balance)
    P-->>U: display updated balance (< 2 s)
```

**Request flow — suggestion with Gemini fallback:**

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant F as task_form.py
    participant SS as suggestion_service
    participant G as GeminiSuggester
    participant R as RuleBasedSuggester

    U->>F: clicks "Suggest Points"
    F->>SS: suggest_task_points(name, description, duration, difficulty, profile_context)
    SS->>SS: safety_check(name, description)
    alt harmful content detected
        SS-->>F: refusal + supportive explanation
    else safe
        SS->>G: suggest(name, description, duration, difficulty, profile_context)
        alt Gemini succeeds + value in range
            G-->>SS: Suggestion(value, reasoning, "Gemini AI")
        else Gemini fails / out-of-range / parse error
            SS->>R: suggest(name, description, duration, difficulty, profile_context)
            R-->>SS: Suggestion(value, reasoning, "Rule-based Estimate")
        end
        SS-->>F: Suggestion
    end
    F-->>U: display value + source label
```

---

## Components and Interfaces

### Presentation Layer (`app.py` + `views/`)

`app.py` reads `st.session_state["page"]` (default `"profile_select"`) and renders the matching page module. Each page module exposes a single `render()` function. Navigation sets `st.session_state["page"]` and calls `st.rerun()`.

`st.session_state` keys used globally:

| Key | Type | Description |
|---|---|---|
| `page` | `str` | Current page name |
| `active_profile_id` | `int \| None` | Loaded profile's DB row ID |
| `active_profile_name` | `str \| None` | Display name |
| `editing_task_id` | `int \| None` | Task being edited (`None` = new) |
| `editing_reward_id` | `int \| None` | Reward being edited (`None` = new) |
| `last_suggestion` | `Suggestion \| None` | Most recent suggestion result |

`profile_context.py` renders a form with four fields that allow the user to set or update their profile context at any time:
- **Goals** — text area, max 300 chars (e.g., "lose weight and sleep better")
- **Goal Category** — selectbox: fitness / learning / creativity / wellness / general
- **Personal Constraints** — text area, max 300 chars (e.g., time limits, physical limitations)
- **Reward Preferences** — text area, max 300 chars (e.g., "movies, gaming, food treats")

On save, it calls `profile_service.update_profile_context(...)`. On success, it navigates back to dashboard. The page uses `active_profile_id` from session state; no additional session keys are required. The dashboard displays an "Edit My Profile & Goals" button that navigates to this page.

### Service Layer

Each service module contains pure functions (no class instances). Services receive and return dataclass objects from `models.py`. All DB mutations are wrapped in explicit transactions by the service layer.

**`profile_service.py`**

```python
def list_profiles() -> list[Profile]
def create_profile(name: str) -> Profile          # raises ValidationError
def load_profile(profile_id: int) -> Profile      # raises NotFoundError
def seed_demo_profiles() -> None                  # idempotent; runs only on empty DB
def update_profile_context(profile_id: int,
                           goals: str,
                           goal_category: str,
                           constraints: str,
                           reward_preferences: str) -> Profile
# raises ValidationError if goal_category not in allowed set
# raises ValidationError if any text field exceeds 300 chars
# raises NotFoundError if profile_id not found
```

**`task_service.py`**

```python
def list_tasks(profile_id: int) -> list[Task]     # sorted alphabetically by name
def create_task(profile_id: int, name: str, description: str,
                point_value: int, recurrence: str | None,
                estimated_duration_minutes: int | None,
                difficulty: int | None) -> Task
def update_task(profile_id: int, task_id: int, **fields) -> Task   # validates ownership
def delete_task(profile_id: int, task_id: int) -> None             # validates ownership
def complete_task(profile_id: int, task_id: int) -> Transaction    # validates ownership
```

**`reward_service.py`**

```python
def list_rewards(profile_id: int) -> list[Reward]  # sorted alphabetically by name
def create_reward(profile_id: int, name: str, description: str, cost: int,
                  desirability: int | None = None,
                  target_redemptions_per_week: float | None = None) -> Reward
def update_reward(profile_id: int, reward_id: int, **fields) -> Reward  # validates ownership
# **fields can include desirability and target_redemptions_per_week
def delete_reward(profile_id: int, reward_id: int) -> None              # validates ownership
def redeem_reward(profile_id: int, reward_id: int) -> Transaction       # validates ownership
```

**`transaction_service.py`**

```python
def get_transactions(profile_id: int, page: int = 1,
                     page_size: int = 50) -> tuple[list[Transaction], int]
# returns (transactions_for_page, total_count)
```

**`suggestion_service.py`**

```python
def suggest_task_points(name: str, description: str,
                        estimated_duration_minutes: int | None,
                        difficulty: int | None,
                        profile_context: ProfileContext) -> Suggestion | None
# Returns None if content is flagged as harmful (UI shows supportive message)

def suggest_reward_cost(name: str, description: str,
                        desirability: int | None,
                        target_redemptions_per_week: float | None,
                        profile_context: ProfileContext) -> Suggestion
```

`suggestion_service` calls `suggester_factory.get_suggester()` to obtain either `GeminiSuggester` or `RuleBasedSuggester`, then delegates to it. Safety checks run before the suggester is invoked.

### Suggestion Subsystem (`suggesters/`)

**Abstract base (`base.py`):**

```python
from abc import ABC, abstractmethod
from models.models import Suggestion, ProfileContext

class BaseSuggester(ABC):
    @abstractmethod
    def suggest_task_points(self, name: str, description: str,
                             estimated_duration_minutes: int | None,
                             difficulty: int | None,
                             profile_context: ProfileContext) -> Suggestion: ...
    @abstractmethod
    def suggest_reward_cost(self, name: str, description: str,
                             desirability: int | None,
                             target_redemptions_per_week: float | None,
                             profile_context: ProfileContext) -> Suggestion: ...
```

Both `GeminiSuggester` and `RuleBasedSuggester` implement `BaseSuggester`. Substituting one for the other requires no changes outside the `suggesters/` package (Requirement 13.1).

**`GeminiSuggester`** calls `google.genai` (the `google-genai` package) with the model name read from `config.GEMINI_MODEL` (default `"gemini-2.0-flash"`). It sends a structured prompt containing only the task/reward name, optional description, duration, difficulty, and all four `ProfileContext` fields (`goals`, `goal_category`, `constraints`, `reward_preferences`) — never data from other profiles. A system instruction tells Gemini to refuse harmful activities and return a JSON block `{"value": int, "reasoning": str}`. If the returned value is outside the allowed range, the response cannot be parsed, the API times out (default 8 s, configurable via `config.GEMINI_TIMEOUT_SECONDS`), or any other error occurs, `GeminiSuggester` raises `SuggesterError` and the caller falls back to `RuleBasedSuggester`.

**`RuleBasedSuggester`** is deterministic and makes no network calls. It computes suggestions using the formulas below, applied to the task/reward name, optional duration and difficulty, and the `ProfileContext`. The same input tuple always produces the same output (Requirement 8.4). It applies the same harmful-keyword safety check; a keyword match in a harmful context returns a refusal-indication value. It never raises; it always returns a valid `Suggestion`.

**Task point suggestion formula:**

```
base_points = 10
duration_bonus  = floor(estimated_duration_minutes / 15) * 5   # if duration given, else 0
difficulty_bonus = (difficulty - 1) * 10                        # if difficulty given, else 0
goal_factor      = GOAL_TASK_MULTIPLIERS[profile_context.goal_category]  # float, see table below
raw_score        = (base_points + duration_bonus + difficulty_bonus) * goal_factor
raw_score        = round(raw_score)
raw_score        = clamp(raw_score, 1, 100)
```

**`GOAL_TASK_MULTIPLIERS` lookup table** (task points):

| `goal_category`  | `goal_factor` |
|------------------|---------------|
| `"fitness"`      | 1.5           |
| `"learning"`     | 1.2           |
| `"creativity"`   | 1.1           |
| `"wellness"`     | 1.0           |
| `"general"`      | 1.0 (default) |

Examples:
- `duration=None, difficulty=None, goal_category="general"` → 10 pts
- `duration=15, difficulty=1, goal_category="general"` → (10+5+0)*1.0 = 15 pts
- `duration=60, difficulty=5, goal_category="general"` → (10+20+40)*1.0 = 70 pts
- `duration=60, difficulty=3, goal_category="fitness"` → (10+20+20)*1.5 = 75 pts
- `duration=60, difficulty=3, goal_category="learning"` → (10+20+20)*1.2 = 60 pts
- `duration=300, difficulty=5, goal_category="fitness"` → (10+100+40)*1.5 = 225 → clamped to 100 pts

**Reward cost suggestion formula:**

```
# Step 1: estimate weekly point earnings (expected income baseline)
# Default assumption: user earns roughly 70 points/week (a reasonable hackathon default)
WEEKLY_POINTS_BASELINE = 70

# Step 2: derive target_cost from redemption frequency
freq = target_redemptions_per_week if provided, else 1.0
affordable_cost = WEEKLY_POINTS_BASELINE / freq
# e.g. freq=0.5 → affordable_cost = 140 (once every 2 weeks)
# e.g. freq=2.0 → affordable_cost = 35  (twice per week)

# Step 3: apply desirability multiplier
desirability_multiplier = 1.0 + (desirability - 3) * 0.2 if provided, else 1.0
# desirability=1 → 0.6x;  desirability=3 → 1.0x;  desirability=5 → 1.4x

# Step 4: apply goal_category multiplier
goal_multiplier = GOAL_REWARD_MULTIPLIERS[profile_context.goal_category]

# Step 5: compute raw cost
raw_cost = round(affordable_cost * desirability_multiplier * goal_multiplier)
raw_cost = clamp(raw_cost, 1, 10000)
```

**`GOAL_REWARD_MULTIPLIERS` lookup table** (reward cost):

| `goal_category`  | `goal_multiplier` |
|------------------|-------------------|
| `"fitness"`      | 2.0               |
| `"learning"`     | 1.5               |
| `"creativity"`   | 1.2               |
| `"wellness"`     | 1.0               |
| `"general"`      | 1.0 (default)     |

Examples:
- `freq=1.0, desirability=3, goal_category="general"` → 70 * 1.0 * 1.0 = 70 pts
- `freq=0.5, desirability=5, goal_category="fitness"` → 140 * 1.4 * 2.0 = 392 pts
- `freq=2.0, desirability=1, goal_category="wellness"` → 35 * 0.6 * 1.0 = 21 pts
- `freq=1.0, desirability=None, goal_category="general"` → 70 * 1.0 * 1.0 = 70 pts (defaults)

The two demo profiles must use different `goal_category` values (e.g., one `"fitness"`, one `"learning"`) so the rule-based engine produces distinct suggestions for each. Each demo profile populates all four context fields (`goals`, `goal_category`, `constraints`, `reward_preferences`) with meaningful values.

**`suggester_factory.py`:**

```python
def get_suggester() -> BaseSuggester:
    if config.GEMINI_API_KEY:
        return GeminiSuggester(api_key=config.GEMINI_API_KEY,
                               model=config.GEMINI_MODEL,
                               timeout=config.GEMINI_TIMEOUT_SECONDS)
    return RuleBasedSuggester()
```

The factory is called per-request so that adding or removing the env var during development takes effect without a restart.

### Data Access Layer (`db/db.py`)

Wraps `sqlite3` with helpers:

```python
def get_connection() -> sqlite3.Connection   # thread-local connection, WAL mode, FK enforcement
def execute(sql: str, params: tuple = ()) -> sqlite3.Cursor
def execute_many(sql: str, rows: list[tuple]) -> None
def init_schema() -> None                    # applies schema.sql idempotently on startup
```

`isolation_level` is set to `None` (manual transaction control). Services issue `BEGIN` / `COMMIT` / `ROLLBACK` explicitly. `init_schema()` is called once in `app.py` before any page renders.

### Configuration (`config.py`)

```python
GEMINI_API_KEY: str | None          # None if not set; read from env / .env only
GEMINI_MODEL: str = "gemini-2.0-flash"   # configurable via GEMINI_MODEL env var
GEMINI_TIMEOUT_SECONDS: int = 8     # configurable
DB_PATH: str = "rewardcraft.db"
```

---

## Data Models

### Dataclasses (`models/models.py`)

```python
@dataclass
class Profile:
    id: int
    name: str                     # 1–32 chars; letters, digits, spaces, hyphens, underscores
    balance: int                  # >= 0, non-negative integer
    created_at: datetime
    # --- onboarding context fields ---
    goals: str                    # free-text, up to 300 chars; e.g. "lose weight and sleep better"
    goal_category: str            # "fitness"|"learning"|"creativity"|"wellness"|"general"
    constraints: str              # free-text, up to 300 chars; e.g. "30 min/day max, bad knees"
    reward_preferences: str       # free-text, up to 300 chars; e.g. "movies, gaming, food treats"

@dataclass
class ProfileContext:
    goals: str           # from profile.goals
    goal_category: str   # from profile.goal_category
    constraints: str     # from profile.constraints
    reward_preferences: str  # from profile.reward_preferences

@dataclass
class Task:
    id: int
    profile_id: int
    name: str                               # 1–100 chars, non-whitespace-only
    description: str                        # up to 500 chars
    point_value: int                        # 1–10,000 inclusive
    recurrence: str | None                  # None | "daily" | "weekly"
    estimated_duration_minutes: int | None  # optional; must be > 0 if provided
    difficulty: int | None                  # optional; 1–5 scale if provided

@dataclass
class Reward:
    id: int
    profile_id: int
    name: str                   # 1–100 chars
    description: str            # up to 500 chars
    cost: int                   # 1–99,999 inclusive
    desirability: int | None                   # optional; 1–5 scale (1=low desire, 5=high desire)
    target_redemptions_per_week: float | None  # optional; e.g. 0.5 = once per 2 weeks, 2.0 = twice/week

@dataclass
class Transaction:
    id: int
    profile_id: int
    type: str                   # "completion" | "redemption"
    source_name: str            # task or reward name captured at event time (historical snapshot)
    amount: int                 # positive = earned, negative = redeemed
    balance_after: int          # >= 0
    timestamp: datetime
    task_id: int | None         # set on completion rows; NULL on redemption rows
    reward_id: int | None       # set on redemption rows; NULL on completion rows

@dataclass
class Suggestion:
    value: int
    reasoning: str              # non-empty plain text, max 300 chars for rewards
    source: str                 # "Gemini AI" | "Rule-based Estimate"
```

### SQLite Schema

```sql
CREATE TABLE IF NOT EXISTS profile (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT    NOT NULL UNIQUE,
    balance          INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at       TEXT    NOT NULL,            -- ISO-8601 UTC
    goals            TEXT    NOT NULL DEFAULT '',
    goal_category    TEXT    NOT NULL DEFAULT 'general'
                             CHECK (goal_category IN ('fitness','learning','creativity','wellness','general')),
    constraints      TEXT    NOT NULL DEFAULT '',
    reward_preferences TEXT  NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS task (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id                  INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    name                        TEXT    NOT NULL,
    description                 TEXT    NOT NULL DEFAULT '',
    point_value                 INTEGER NOT NULL CHECK (point_value BETWEEN 1 AND 10000),
    recurrence                  TEXT    CHECK (recurrence IN ('daily', 'weekly') OR recurrence IS NULL),
    estimated_duration_minutes  INTEGER CHECK (estimated_duration_minutes > 0
                                               OR estimated_duration_minutes IS NULL),
    difficulty                  INTEGER CHECK (difficulty BETWEEN 1 AND 5
                                               OR difficulty IS NULL)
);

CREATE TABLE IF NOT EXISTS reward (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id   INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    name         TEXT    NOT NULL,
    description  TEXT    NOT NULL DEFAULT '',
    cost         INTEGER NOT NULL CHECK (cost BETWEEN 1 AND 99999),
    desirability INTEGER CHECK (desirability BETWEEN 1 AND 5
                                OR desirability IS NULL),
    target_redemptions_per_week REAL CHECK (target_redemptions_per_week > 0
                                            OR target_redemptions_per_week IS NULL)
);

CREATE TABLE IF NOT EXISTS transaction (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id     INTEGER NOT NULL REFERENCES profile(id) ON DELETE CASCADE,
    type           TEXT    NOT NULL CHECK (type IN ('completion', 'redemption')),
    source_name    TEXT    NOT NULL,              -- historical snapshot; never used for identity
    amount         INTEGER NOT NULL,
    balance_after  INTEGER NOT NULL CHECK (balance_after >= 0),
    timestamp      TEXT    NOT NULL,              -- ISO-8601, local timezone
    task_id        INTEGER REFERENCES task(id) ON DELETE SET NULL,   -- set on completion rows
    reward_id      INTEGER REFERENCES reward(id) ON DELETE SET NULL  -- set on redemption rows
);

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY
);
```

**Indexes:**

```sql
CREATE INDEX IF NOT EXISTS idx_task_profile   ON task(profile_id);
CREATE INDEX IF NOT EXISTS idx_reward_profile ON reward(profile_id);
CREATE INDEX IF NOT EXISTS idx_txn_profile    ON transaction(profile_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_txn_task_id    ON transaction(task_id);
CREATE INDEX IF NOT EXISTS idx_txn_reward_id  ON transaction(reward_id);
```

### Recurrence Enforcement

`task_service.complete_task()` queries the `transaction` table using `task_id` (not `source_name`) before crediting points. Using the stable `task_id` ensures that renaming a task does not break recurrence enforcement and that two tasks sharing the same name never collide.

- **daily:** `SELECT COUNT(*) FROM transaction WHERE profile_id=? AND task_id=? AND type='completion' AND date(timestamp,'localtime') = date('now','localtime')`
- **weekly:** `SELECT COUNT(*) FROM transaction WHERE profile_id=? AND task_id=? AND type='completion' AND strftime('%G-%V', timestamp, 'localtime') = strftime('%G-%V', 'now', 'localtime')`

The weekly query uses `%G-%V` (ISO 8601 week: Monday–Sunday, year assigned to the week containing Thursday) rather than `%Y-%W` to avoid a known SQLite bug where `%Y-%W` misassigns week 00 of January across year boundaries.

If count ≥ 1, the service raises `RecurrenceLimitError` containing the next-available datetime (midnight for daily; next Monday 00:00 for weekly). The presentation layer formats this timestamp in device local time for display.

When a task is deleted, `ON DELETE SET NULL` sets `task_id` to NULL on existing transaction rows. The `source_name` snapshot is retained for display, but those rows no longer participate in recurrence checks (they cannot, since the task no longer exists).

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Profile name validation rejects all invalid inputs

*For any* string that is empty, exceeds 32 characters, or contains characters outside letters/digits/spaces/hyphens/underscores, profile creation must raise a `ValidationError` and must not write any row to the `profile` table. *For any* valid name that already exists in the database, a second creation attempt must raise a `ValidationError` and leave the row count unchanged.

**Validates: Requirements 1.1, 1.5, 1.6**

### Property 2: New profile always starts with zero balance

*For any* valid, unique profile name, the profile created by `create_profile` must have a balance of exactly zero.

**Validates: Requirements 1.4**

### Property 3: Task and reward creation validation rejects out-of-range inputs

*For any* integer outside [1, 10,000] submitted as a task point value, task creation and task update must both raise a `ValidationError` and must not persist any change. *For any* integer outside [1, 99,999] submitted as a reward cost, reward creation and reward update must both raise a `ValidationError` and must not persist any change. *For any* task name that is blank or exceeds 100 characters, or any reward name that is blank or exceeds 100 characters, the respective creation and update operations must raise `ValidationError` without persisting any change.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4**

### Property 4: Mutations never alter existing transaction records

*For any* task or reward that has associated transaction records, editing that task/reward (name, description, point value, cost, or recurrence) or deleting it must leave every pre-existing transaction record unchanged in the database — same `id`, `type`, `source_name`, `amount`, `balance_after`, and `timestamp`. The `task_id` and `reward_id` columns on existing rows must remain unchanged after an edit; after a deletion they must become NULL (via `ON DELETE SET NULL`), but the transaction row itself must be preserved.

**Validates: Requirements 2.4, 2.5, 3.4, 3.5**

### Property 5: Catalogs are always sorted alphabetically by name

*For any* set of tasks belonging to a profile, `list_tasks` must return them ordered case-insensitively by name ascending. *For any* set of rewards belonging to a profile, `list_rewards` must return them ordered case-insensitively by name ascending.

**Validates: Requirements 2.7, 3.7**

### Property 6: Task completion always conserves the balance

*For any* profile with a known balance and any task with a valid point value in [1, 10,000], calling `complete_task` must increase the profile balance by exactly the task's saved `point_value` and record a transaction whose `amount` equals that `point_value` and whose `balance_after` equals the new balance.

**Validates: Requirements 4.1, 4.6**

### Property 7: Recurrence rule prevents duplicate completion within the same period

*For any* profile and any task with a `"daily"` recurrence rule (identified by `task_id`), completing the task more than once within the same calendar day must succeed on the first attempt and be rejected with `RecurrenceLimitError` on all subsequent attempts that day, leaving the balance unchanged from after the first completion. The same invariant holds for `"weekly"` tasks within the same ISO 8601 Monday-to-Sunday calendar week. Additionally, renaming a task and then attempting to complete it again on the same day must still raise `RecurrenceLimitError`, because recurrence is tracked by `task_id`, not by name.

**Validates: Requirements 4.3, 4.4, 4.5**

### Property 8: Reward redemption always conserves the balance when sufficient

*For any* profile whose balance is greater than or equal to a reward's redemption cost, calling `redeem_reward` must decrease the balance by exactly the redemption cost and record a transaction whose `amount` equals the negative of the cost and whose `balance_after` equals the new balance.

**Validates: Requirements 5.1, 5.6**

### Property 9: Redemption is rejected without side-effects when balance is insufficient

*For any* profile whose balance is strictly less than a reward's redemption cost, calling `redeem_reward` must raise `InsufficientBalanceError`, leave the balance unchanged, and not write any new transaction row to the database.

**Validates: Requirements 5.2, 5.8**

### Property 10: Suggestion values are always within the valid range

*For any* task name, optional duration, optional difficulty, and `ProfileContext`, `suggest_task_points` must return a value in [1, 100] inclusive regardless of whether the Gemini Suggester or the Rule-Based Engine produced it. *For any* reward name, optional `desirability` (None or integer in [1, 5]), optional `target_redemptions_per_week` (None or any positive float), and `ProfileContext`, `suggest_reward_cost` must return a value in [1, 10,000] inclusive. If the Gemini Suggester returns a value outside these ranges, the system must fall back to the Rule-Based Engine before returning to the caller.

**Validates: Requirements 6.1, 6.11, 7.1, 8.1, 8.2**

### Property 11: Generating a suggestion never modifies application state

*For any* profile, calling `suggest_task_points` or `suggest_reward_cost` must not change the profile's balance, must not add or modify any task or reward record, and must not write any transaction row.

**Validates: Requirements 6.5, 7.5**

### Property 12: Rule-based suggester is deterministic

*For any* combination of task name, `estimated_duration_minutes`, `difficulty`, `goal_category`, and `ProfileContext` where the name is non-empty and at most 200 characters, the Rule-Based Engine must return the same integer suggestion value on every invocation, regardless of call count or elapsed time. The same guarantee applies to reward cost suggestions given the same reward name, `desirability`, `target_redemptions_per_week`, and `ProfileContext`.

**Validates: Requirements 8.4**

### Property 13: Data persists exactly across a simulated restart

*For any* set of profiles, tasks, rewards, and transactions written to SQLite, reopening the database connection (simulating a restart) must return every previously written record with the same field values: type, source_name, point amount (exact integer), timestamp (to the nearest second), and `balance_after` for transactions; name, point value, cost, description, recurrence, `estimated_duration_minutes`, and `difficulty` for tasks; name, cost, description, `desirability`, and `target_redemptions_per_week` for rewards; name, balance, `goals`, `goal_category`, `constraints`, and `reward_preferences` for profiles.

**Validates: Requirements 9.3, 12.2, 12.5**

### Property 14: Profile isolation — mutations on one profile never affect another

*For any* set of two or more profiles, any mutation applied to one profile (task completion, reward redemption, task create/edit/delete, reward create/edit/delete) must leave every other profile's balance, task catalog, reward catalog, and transaction history byte-for-byte identical to what they were before the mutation.

**Validates: Requirements 1.8**

### Property 15: Safety guardrail suppresses suggestions for harmful tasks

*For any* task name or description containing a clearly harmful keyword (food restriction, sleep deprivation, unsafe overwork, physical harm) used in a harmful context, `suggest_task_points` must return `None` (a refusal) without invoking either the Gemini Suggester or the Rule-Based Engine. Conversely, *for any* task name that uses a harmful keyword in a protective or avoidance context (e.g., "avoid sleep deprivation"), the safety check must NOT refuse, and suggestion generation must proceed normally.

**Validates: Requirements 11.1, 11.2, 11.5**

### Property 16: Transaction history is always in reverse-chronological order

*For any* profile with one or more transactions, `get_transactions` with page 1 must return the most recent transactions first (descending by timestamp and id). *For any* profile with more than 50 transactions, page 1 must contain exactly 50 transactions and page 2 must contain the next batch, with no overlap and no gap between pages.

**Validates: Requirements 9.1, 9.4**

### Property 17: Service operations enforce profile ownership

*For any* task that belongs to Profile A, any attempt by Profile B to edit, delete, or complete that task (by passing Profile B's `profile_id`) must raise `OwnershipError` and leave all data — the task record, the balance of both profiles, and the transaction history — unchanged. The same guarantee applies to rewards: any attempt by Profile B to edit, delete, or redeem a reward owned by Profile A must raise `OwnershipError` with no side-effects.

**Validates: Requirements 1.8**

### Property 18: Rule-based engine produces different task-point suggestions for profiles with different goal categories

*For any* task with fixed `name`, `estimated_duration_minutes`, and `difficulty`, the Rule-Based Engine must return different `value` results when called with two `ProfileContext` objects whose `goal_category` values map to unequal `GOAL_TASK_MULTIPLIERS` entries (e.g., `"fitness"` with factor 1.5 vs `"general"` with factor 1.0). The difference between the two returned values must be non-zero.

**Validates: Requirements 8.1, 8.4, 10.5**

---

## Error Handling

### Service-layer exceptions

| Exception | Raised by | Meaning |
|---|---|---|
| `ValidationError(field, message)` | Any service | Input fails a business rule |
| `NotFoundError(entity, id)` | load / update / delete | Row does not exist |
| `OwnershipError(entity, id)` | update / delete / complete / redeem | Item does not belong to the given profile |
| `RecurrenceLimitError(next_available)` | `complete_task` | Recurrence cap reached; `next_available` is a `datetime` |
| `InsufficientBalanceError(shortfall)` | `redeem_reward` | Balance too low; `shortfall` is a positive integer |
| `RewardUnavailableError` | `redeem_reward` | Reward deleted between prompt and confirm |
| `DatabaseError(cause)` | `db.py` | SQLite error; wraps `sqlite3.Error` |
| `SuggesterError(source, cause)` | `GeminiSuggester` | API call failed; triggers fallback in `suggestion_service` |
| `HarmfulContentRefusal(explanation)` | `suggestion_service` | Safety check blocked the request |

The presentation layer catches these exceptions and maps them to `st.error()` or `st.warning()`. Raw exception messages are logged to the console; only user-friendly text is shown in the UI.

### Database write atomicity

Task completion and reward redemption each require two writes: an `INSERT` into `transaction` and an `UPDATE` to `profile.balance`. Both are wrapped in an explicit SQLite transaction:

```sql
BEGIN;
  INSERT INTO transaction (profile_id, type, source_name, amount, balance_after, timestamp,
                           task_id, reward_id)
  VALUES (?, ?, ?, ?, ?, ?, ?, ?);
  UPDATE profile SET balance = ? WHERE id = ?;
COMMIT;
```

If either write fails, the transaction is rolled back. The displayed balance is taken from the returned `Transaction` dataclass only after a successful commit, satisfying the requirement that the on-screen balance always reflects the database state.

### Gemini API failure handling

```mermaid
flowchart TD
    A[User clicks Suggest] --> SC{Safety check}
    SC -- Harmful --> REF[Return None — show supportive message]
    SC -- Safe --> B{GEMINI_API_KEY set?}
    B -- No --> F[RuleBasedSuggester]
    B -- Yes --> C[GeminiSuggester.call with timeout]
    C -- Success --> D{Value in valid range?}
    D -- Yes --> E[Return Suggestion — label: Gemini AI]
    D -- No --> F
    C -- API error / timeout / parse error --> F
    F --> G[Return Suggestion — label: Rule-based Estimate]
```

Raw API error details are never surfaced in the UI.

### SQLite startup failure

If `init_schema()` or the first `get_connection()` raises (file missing, permissions error, corrupt DB), `app.py` catches the exception, renders a full-screen `st.error` with the file path and OS error text, and halts further rendering. No other UI is accessible until the issue is resolved.

---

## Testing Strategy

### Approach

The test suite uses a dual strategy: example-based unit tests for specific scenarios and edge cases, and property-based tests (Hypothesis) for universal invariants. Property tests run against an in-memory SQLite database (`:memory:`) to stay fast and side-effect-free.

### Unit tests

Focus on the service and suggester layers with concrete examples and edge cases.

**Key unit test areas:**

- `profile_service`: name boundary lengths (1 char, 32 chars, 33 chars), disallowed character rejection, duplicate name rejection, demo seed idempotency
- `task_service`: point value at boundaries (1, 10,000; reject 0 and 10,001), recurrence daily/weekly enforcement by `task_id`, task deletion preserves transactions (with NULL `task_id`), recurrence limit error message contains next-available datetime, rename-then-complete same day raises `RecurrenceLimitError`, complete task at 23:59 and midnight boundary
- `reward_service`: cost boundaries (1, 99,999; reject 0 and 100,000), insufficient-balance rejection with correct shortfall value, reward unavailable at deduction time, delete reward preserves transaction row with NULL `reward_id`
- `transaction_service`: page 1 returns 50 of 60, page 2 returns 10; profile with 0 transactions returns empty-state indicator
- `RuleBasedSuggester` formula boundary inputs (task points):
  - `duration=None, difficulty=None, goal_category="general"` → 10 pts
  - `duration=15, difficulty=1, goal_category="general"` → 15 pts
  - `duration=60, difficulty=5, goal_category="general"` → 70 pts
  - `duration=300, difficulty=5, goal_category="fitness"` → clamped to 100 pts
  - same-output-on-repeat call, error on empty name and 201-char name, harmful keywords in harmful context return refusal, protective phrasing passes
- `RuleBasedSuggester` cross-profile task-point differentiation:
  - Same task `duration=60, difficulty=3`: goal_category="fitness" → 75 pts; goal_category="learning" → 60 pts; goal_category="general" → 50 pts
  - Same task `duration=None, difficulty=None`: goal_category="fitness" → 15 pts; goal_category="general" → 10 pts
  - Assert `suggestion_fitness.value != suggestion_general.value` for both cases
- `RuleBasedSuggester` reward cost formula:
  - `freq=1.0, desirability=3, goal_category="general"` → 70 pts
  - `freq=0.5, desirability=5, goal_category="fitness"` → 392 pts
  - `freq=2.0, desirability=1, goal_category="wellness"` → 21 pts
  - `desirability=None, freq=None, goal_category="general"` → 70 pts (all defaults)
  - `freq=0.001, desirability=5, goal_category="fitness"` → clamped to 10,000 pts (overflow test)
- `GeminiSuggester`: out-of-range value triggers fallback, parse error triggers fallback, API exception triggers fallback, timeout triggers fallback
- `db.py`: rollback on UPDATE failure leaves balance and transaction count unchanged
- Interface conformance: both `GeminiSuggester` and `RuleBasedSuggester` are instances of `BaseSuggester`
- Ownership enforcement: attempt to complete Profile A's task as Profile B → `OwnershipError`; attempt to delete Profile A's reward as Profile B → `OwnershipError`
- `update_profile_context`: valid update sets all four fields → returns updated Profile with new values; invalid `goal_category` → `ValidationError`; any text field exceeds 300 chars → `ValidationError`; unknown `profile_id` → `NotFoundError`

### Property-based tests

The property-based test suite uses **Hypothesis**. Each test runs a minimum of 100 iterations. Test tags use the format `Feature: kiroween-ai-reward-system, Property N: <property title>`.

| Property | Hypothesis strategy |
|---|---|
| P1 — Profile name validation | `st.text` filtered to invalid lengths/chars; assert `ValidationError` and no DB row |
| P2 — New profile starts at zero | `st.text` filtered to valid names; create profile; assert `balance == 0` |
| P3 — Task/reward validation | `st.integers().filter(lambda x: not 1 <= x <= 10000)` for tasks; similar for rewards; assert `ValidationError` |
| P4 — Mutations preserve transactions | Generate task with transactions; edit or delete; assert transaction rows preserved (`task_id` NULL after delete, unchanged after edit) |
| P5 — Catalog sort order | `st.lists(st.text(...))` for task/reward names; assert returned list is sorted |
| P6 — Task completion balance conservation | `st.integers(1, 10000)` for point value; complete task; assert `balance_after == old_balance + point_value` |
| P7 — Recurrence daily/weekly | `freezegun` to fix date/week; complete twice by `task_id`; assert second raises `RecurrenceLimitError`; rename then try again; assert still raises |
| P8 — Redemption balance conservation | Seed `balance >= cost`; redeem; assert `balance_after == old_balance - cost` |
| P9 — Redemption insufficient balance | Seed `balance < cost`; assert `InsufficientBalanceError`, no new transaction row |
| P10 — Suggestion range | Generate valid names, optional durations, optional difficulties, `ProfileContext`; call both suggesters; assert value in allowed range |
| P11 — Suggestion no side-effects | Call suggest; assert DB task count, reward count, and balance all unchanged |
| P12 — Rule-based determinism | Generate valid `(name, duration, difficulty, goal_category, ProfileContext)` tuple; call twice; assert returned values equal |
| P13 — Data persistence round-trip | Write records; reopen connection; read back; assert field-by-field equality including `desirability`, `target_redemptions_per_week` for rewards and `goals`, `goal_category`, `constraints`, `reward_preferences` for profiles |
| P14 — Profile isolation | `st.lists(st.builds(Profile,...), min_size=2)`; mutate one; assert others unchanged |
| P15 — Safety guardrail | `st.sampled_from(HARMFUL_KEYWORDS)` in harmful phrasing; assert `None` returned; then protective phrasing; assert not `None` |
| P16 — Transaction history order and pagination | Generate N > 50 transactions; assert page 1 = 50 newest, page 2 = remainder, no overlap |
| P17 — Profile ownership enforcement | Generate two profiles; create task/reward under Profile A; call update/delete/complete/redeem with Profile B's `profile_id`; assert `OwnershipError` and no data changes |
| P18 — Cross-profile task-point differentiation | Generate task with fixed name, duration, difficulty; call Rule-Based Engine with two `ProfileContext` objects whose `goal_category` maps to unequal multipliers (e.g., `"fitness"` vs `"general"`); assert returned values differ |

### Integration tests

A small set of end-to-end tests verify component wiring:

- Full task-completion flow: create profile → create task → complete task → verify balance and transaction in DB (including `task_id` on transaction row)
- Full redemption flow: complete tasks to accumulate points → redeem reward → verify balance and transaction (including `reward_id` on transaction row)
- Demo seed: fresh DB → `seed_demo_profiles()` → assert exactly 2 profiles with different `goal_category` values, each with ≥ 3 tasks, ≥ 2 rewards, populated `goals`/`constraints`/`reward_preferences` fields, and ≥ 1 task with context text ≥ 10 chars
- Seed idempotency: run `seed_demo_profiles()` twice → assert profile count is still 2 and data is unchanged
- Rule-based engine produces different reward cost suggestions for each demo profile (due to distinct `goal_category`)
- Gemini suggester skipped if `GEMINI_API_KEY` not set (marked `pytest.mark.skipif`)

### Test tooling

| Tool | Purpose |
|---|---|
| `pytest` | Test runner |
| `hypothesis` | Property-based test generation (min 100 iterations per property) |
| `freezegun` | Mock `datetime.now()` for recurrence and timestamp tests |
| `pytest-cov` | Coverage reporting |
| In-memory SQLite (`:memory:`) | Fast, isolated DB for unit and property tests |
