# Implementation Plan: RewardCraft AI

## Overview

Build RewardCraft AI as a Streamlit desktop-web app in Python, structured in four layers: presentation (`app.py` + `pages/`), service (`services/`), data access (`db/`), and suggestion subsystem (`suggesters/`). The implementation follows a vertical-slice MVP approach across three phases. Phase 1 delivers a fully runnable app — create profiles, complete tasks, redeem rewards, view history — without any AI suggestions. Phase 2 adds the suggestion subsystem and full UI forms with Gemini/rule-based integration. Phase 3 adds cross-cutting correctness tests, integration tests, and final wiring validation.

## Tasks

---

## Phase 1 — Runnable Core

- [x] 1. Set up project structure, configuration, and data models
  - Create the directory layout: `rewardcraft/`, `pages/`, `services/`, `suggesters/`, `db/`, `models/`, `tests/`
  - Create `requirements.txt` listing `streamlit`, `google-genai`, `python-dotenv`, `hypothesis`, `pytest`, `freezegun`, `pytest-cov`
  - Create `config.py`: load `.env` via `python-dotenv`; expose `GEMINI_API_KEY`, `GEMINI_MODEL` (default `"gemini-2.0-flash"`), `GEMINI_TIMEOUT_SECONDS` (default `8`), `DB_PATH` (default `"rewardcraft.db"`)
  - Create `.env.example` (without any real key) and add `.env` and `rewardcraft.db` to `.gitignore`
  - Create `models/models.py` with all dataclasses: `Profile`, `ProfileContext`, `Task`, `Reward`, `Transaction`, `Suggestion`
  - _Requirements: 1.1, 2.1, 3.1, 4.1, 5.1, 6.10, 12.7, 13.1_

- [x] 2. Implement the database layer
  - [x] 2.1 Write `db/schema.sql` with `CREATE TABLE IF NOT EXISTS` statements for `profile`, `task`, `reward`, `transaction`, `schema_version`, and all indexes
    - Include all column constraints, CHECK clauses, and `ON DELETE` rules exactly as specified in the design
    - _Requirements: 1.1, 2.1, 3.1, 4.6, 5.6, 9.3, 12.1, 12.4_
  - [x] 2.2 Write `db/db.py` with `get_connection()` (thread-local, WAL mode, FK enforcement, `isolation_level=None`), `execute()`, `execute_many()`, and `init_schema()`
    - `init_schema()` reads and applies `schema.sql` idempotently; wrap the startup failure path so callers can catch `DatabaseError`
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.6_
  - [x] 2.3 Write unit test for DB rollback atomicity
    - Simulate a failure after `INSERT transaction` but before `UPDATE profile.balance`; assert balance and transaction count are both unchanged
    - _Requirements: 4.7, 12.3_

- [x] 3. Implement profile service
  - [x] 3.1 Write `services/profile_service.py` implementing `list_profiles()`, `create_profile()`, `load_profile()`, `update_profile_context()`, and `seed_demo_profiles()`
    - `create_profile` validates name (1–32 chars, letters/digits/spaces/hyphens/underscores), raises `ValidationError` on invalid or duplicate name, creates profile with `balance=0`
    - `update_profile_context` validates `goal_category` against allowed set and each text field ≤ 300 chars
    - `seed_demo_profiles` is idempotent; creates exactly two demo profiles (different `goal_category`) with ≥ 3 tasks, ≥ 2 rewards, populated context, and ≥ 1 task with context text ≥ 10 chars — only when the DB is empty
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6, 1.8, 1.10, 10.1, 10.2, 10.3, 10.4_
  - [x]* 3.2 Write property test for Property 1 — Profile name validation rejects all invalid inputs
    - **Property 1: Profile name validation rejects all invalid inputs**
    - **Validates: Requirements 1.1, 1.5, 1.6**
  - [x]* 3.3 Write property test for Property 2 — New profile always starts with zero balance
    - **Property 2: New profile always starts with zero balance**
    - **Validates: Requirements 1.4**
  - [x]* 3.4 Write unit tests for `profile_service`
    - Boundary names (1 char, 32 chars, 33 chars), disallowed character rejection, duplicate name rejection, demo seed idempotency (run twice → still 2 profiles), `update_profile_context` valid/invalid `goal_category`, field exceeding 300 chars → `ValidationError`, unknown `profile_id` → `NotFoundError`
    - _Requirements: 1.1, 1.4, 1.5, 1.6, 1.10, 10.1, 10.4_

- [x] 4. Implement task service
  - [x] 4.1 Write `services/task_service.py` implementing `list_tasks()`, `create_task()`, `update_task()`, `delete_task()`, and `complete_task()`
    - `create_task` and `update_task` validate name (1–100 non-whitespace-only chars) and `point_value` (1–10,000); raise `ValidationError` on failure
    - `update_task` and `delete_task` validate profile ownership; raise `OwnershipError` if mismatched
    - `list_tasks` returns tasks sorted alphabetically by name (case-insensitive)
    - `complete_task` checks recurrence using `task_id`. Boundaries are computed in Python using the `datetime` module:
      - **Daily:** compute `day_start` = today's midnight in local time (Python `datetime`); query: `SELECT COUNT(*) FROM transaction WHERE profile_id=? AND task_id=? AND type='completion' AND timestamp >= ? AND timestamp < ?` with params `(day_start_iso, next_midnight_iso)`
      - **Weekly:** compute `week_start` = most recent Monday 00:00 local time; `week_end` = next Monday 00:00 local time; same parameterized range query with `week_start_iso` and `week_end_iso`
      - Both boundaries are ISO-8601 strings computed in Python and passed as query parameters — no SQLite date functions used for recurrence logic
      - Raises `RecurrenceLimitError(next_available)` when cap is reached: `next_available` is `week_end` for weekly, `next_midnight` for daily
      - Wraps INSERT + UPDATE balance in an explicit `BEGIN`/`COMMIT`/`ROLLBACK` transaction
    - Note: Do not use SQLite's `strftime('%G-%V', ...)` for recurrence. All calendar boundaries are computed in Python and passed as parameterized ISO-8601 strings.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_
  - [x]* 4.2 Write property test for Property 3 — Task validation rejects out-of-range inputs
    - **Property 3: Task and reward creation validation rejects out-of-range inputs (task portion)**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4**
  - [x]* 4.3 Write property test for Property 4 — Mutations never alter existing transaction records (task portion)
    - **Property 4: Mutations never alter existing transaction records**
    - **Validates: Requirements 2.4, 2.5**
  - [x]* 4.4 Write property test for Property 5 — Task catalog is always sorted alphabetically by name
    - **Property 5: Catalogs are always sorted alphabetically by name (task portion)**
    - **Validates: Requirements 2.7**
  - [x] 4.5 Write property test for Property 6 — Task completion always conserves the balance
    - **Property 6: Task completion always conserves the balance**
    - **Validates: Requirements 4.1, 4.6**
  - [x] 4.6 Write property test for Property 7 — Recurrence rule prevents duplicate completion within the same period
    - Use `freezegun` to fix `datetime.now()` to a known local time. Compute `day_start` and `week_start` boundaries in Python (same logic as `task_service`). Complete the task once → succeeds. Complete again → `RecurrenceLimitError`. Advance frozen time past the boundary → completion succeeds again. Test rename-then-complete-same-day still raises `RecurrenceLimitError` (tracked by `task_id`). Test year-end boundary: freeze to December 31 23:59, complete, advance to January 1 00:00, assert completion succeeds again (new day).
    - **Property 7: Recurrence rule prevents duplicate completion within the same period**
    - **Validates: Requirements 4.3, 4.4, 4.5**
  - [x]* 4.7 Write unit tests for `task_service`
    - Point value at boundaries (1, 10,000; reject 0 and 10,001), recurrence daily/weekly enforcement by `task_id`, deletion preserves transactions (with NULL `task_id`), `RecurrenceLimitError` message contains `next_available` datetime, rename-then-complete same day raises `RecurrenceLimitError`
    - Complete task at 23:59 local time (frozen) → succeeds. Advance to 00:00 next day (frozen) → succeeds again (new calendar day). Complete at Monday 23:59 → succeeds. Advance to Tuesday 00:01 same week → blocked (same ISO week). Advance to next Monday 00:00 → succeeds again.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 4.3, 4.4, 4.5_

- [x] 5. Implement reward service
  - [x] 5.1 Write `services/reward_service.py` implementing `list_rewards()`, `create_reward()`, `update_reward()`, `delete_reward()`, and `redeem_reward()`
    - `create_reward` and `update_reward` validate name (1–100 chars) and `cost` (1–99,999); raise `ValidationError` on failure
    - `update_reward` and `delete_reward` validate profile ownership; raise `OwnershipError` if mismatched
    - `list_rewards` returns rewards sorted alphabetically by name (case-insensitive)
    - `redeem_reward` checks balance ≥ cost; raises `InsufficientBalanceError(shortfall)` if not; raises `RewardUnavailableError` if reward no longer exists at deduction time; wraps INSERT + UPDATE balance in explicit transaction
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 5.1, 5.2, 5.3, 5.5, 5.6, 5.7, 5.8_
  - [x]* 5.2 Write property test for Property 3 — Reward validation rejects out-of-range inputs
    - **Property 3: Task and reward creation validation rejects out-of-range inputs (reward portion)**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4**
  - [x]* 5.3 Write property test for Property 4 — Mutations never alter existing transaction records (reward portion)
    - **Property 4: Mutations never alter existing transaction records (reward portion)**
    - **Validates: Requirements 3.4, 3.5**
  - [x]* 5.4 Write property test for Property 5 — Reward catalog is always sorted alphabetically by name
    - **Property 5: Catalogs are always sorted alphabetically by name (reward portion)**
    - **Validates: Requirements 3.7**
  - [x] 5.5 Write property test for Property 8 — Reward redemption always conserves the balance when sufficient
    - **Property 8: Reward redemption always conserves the balance when sufficient**
    - **Validates: Requirements 5.1, 5.6**
  - [x] 5.6 Write property test for Property 9 — Redemption is rejected without side-effects when balance is insufficient
    - **Property 9: Redemption is rejected without side-effects when balance is insufficient**
    - **Validates: Requirements 5.2, 5.8**
  - [x]* 5.7 Write unit tests for `reward_service`
    - Cost boundaries (1, 99,999; reject 0 and 100,000), insufficient-balance rejection with correct shortfall value, reward unavailable at deduction time, delete reward preserves transaction row with NULL `reward_id`
    - _Requirements: 3.1, 3.2, 3.3, 5.2, 5.7, 5.8_

- [x] 6. Implement transaction service
  - [x] 6.1 Write `services/transaction_service.py` implementing `get_transactions(profile_id, page, page_size)` returning `(list[Transaction], total_count)`
    - Query orders by `(id DESC)` within profile; apply `LIMIT`/`OFFSET` pagination
    - _Requirements: 9.1, 9.2, 9.4, 9.5_
  - [x]* 6.2 Write property test for Property 16 — Transaction history is always in reverse-chronological order
    - Generate N > 50 transactions; assert page 1 = 50 newest, page 2 = remainder, no overlap or gap
    - **Property 16: Transaction history is always in reverse-chronological order**
    - **Validates: Requirements 9.1, 9.4**
  - [x]* 6.3 Write unit tests for `transaction_service`
    - Page 1 returns 50 of 60 transactions, page 2 returns remaining 10; profile with 0 transactions returns empty list and total_count of 0
    - _Requirements: 9.4, 9.5_

- [x] 7. Build minimal Streamlit UI (vertical slice)
  - [x] 7.1 Write `app.py`
    - Load `.env` and call `init_schema()` before any page renders; catch `DatabaseError` and render a full-screen `st.error` with file path and OS error text, halting further rendering
    - Dispatch to page modules based on `st.session_state["page"]` (default `"profile_select"`); define all global session-state keys
    - _Requirements: 1.2, 1.3, 1.7, 12.4, 12.6_
  - [x] 7.2 Write `pages/profile_select.py` with a `render()` function
    - If profiles exist: list all profiles by name with a "Select" button each, plus a "Create My Own Profile" button
    - If no profiles exist: navigate directly to profile creation form
    - On selection: load profile and navigate to dashboard
    - Include inline profile creation form: accept name input, validate on submit, display error on name conflict or invalid input, navigate to dashboard on success
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.9, 10.6_
  - [x] 7.3 Write a minimal `pages/dashboard.py` with a `render()` function
    - Display active profile name and current balance
    - List tasks (name, point value, recurrence rule) with "Complete", "Edit", and "Delete" buttons; handle `RecurrenceLimitError` → show next-available time; handle `DatabaseError` → show error without altering displayed balance
    - List rewards (name, redemption cost) with "Redeem" (with inline confirmation showing reward name, cost, and resulting balance before deducting), "Edit", and "Delete" buttons; handle `InsufficientBalanceError` → show shortfall; handle `RewardUnavailableError` → show error
    - Show updated balance within the time limits specified (2 s for task completion, 1 s for redemption)
    - Include minimal add-task form (name + point value + recurrence rule only, no suggestion UI yet) and minimal add-reward form (name + cost only, no suggestion UI yet); navigate to dedicated form pages on edit actions
    - _Requirements: 2.7, 3.7, 4.2, 4.5, 5.2, 5.3, 5.4, 5.5, 5.7, 5.8_
  - [x] 7.4 Write `pages/history.py` with a `render()` function
    - Display up to 50 transactions per page in reverse-chronological order: type, source name, point amount with direction sign, timestamp formatted as `YYYY-MM-DD HH:MM`, and running balance after the transaction
    - Show "Load older transactions" button if `total_count > 50`; display empty-state message when profile has no transactions
    - _Requirements: 9.1, 9.2, 9.4, 9.5_
  - [x] 7.5 Checkpoint — verify runnable core
    - Run `streamlit run app.py`. Verify you can create a profile, add tasks, complete them, add rewards, redeem them, and see the transaction history. Pause here and report results.
    - Follow-up before this checkpoint:
      - Timestamp normalization: decide and enforce one timestamp format (naive local vs timezone-aware) across `task_service`, `reward_service` and `transaction_service`, and reject or convert timezone-aware `now` values so the range comparison stays valid.
      - DST handling: verify daily/weekly period boundaries on spring-forward and fall-back days (a local day can be 23 or 25 hours); add tests with explicit dates.

---

## Phase 2 — Personalization

- [ ] 8. Implement the suggestion subsystem
  - [ ] 8.1 Write `suggesters/base.py` defining abstract `BaseSuggester` with `suggest_task_points()` and `suggest_reward_cost()` abstract methods
    - _Requirements: 13.1_
  - [ ] 8.2 Write `suggesters/rule_based_suggester.py` implementing `RuleBasedSuggester(BaseSuggester)`
    - Implement task point formula: `base=10`, duration bonus (`floor(minutes/15)*5`), difficulty bonus (`(diff-1)*10`), `GOAL_TASK_MULTIPLIERS`, clamp to [1, 100]
    - Implement reward cost formula: `WEEKLY_POINTS_BASELINE=70`, frequency divisor, `desirability_multiplier`, `GOAL_REWARD_MULTIPLIERS`, clamp to [1, 10,000]
    - Raise `ValueError` (surface as `ValidationError` to callers) if name is empty or exceeds 200 chars
    - Apply harmful-keyword safety check; a keyword in a protective/avoidance context must NOT trigger a refusal
    - _Requirements: 8.1, 8.2, 8.4, 8.5, 8.6, 11.5_
  - [ ]* 8.3 Write property test for Property 12 — Rule-based suggester is deterministic
    - Generate valid `(name, duration, difficulty, goal_category, ProfileContext)` tuples; call twice; assert values equal
    - **Property 12: Rule-based suggester is deterministic**
    - **Validates: Requirements 8.4**
  - [ ]* 8.4 Write property test for Property 18 — Rule-based engine produces different suggestions for different goal categories
    - Generate a task with fixed `name`, `estimated_duration_minutes`, and `difficulty` where the raw scores for both profiles do NOT both clamp to the same boundary. Specifically: pick `duration` and `difficulty` such that neither profile's raw score exceeds 100 or falls below 1 after applying distinct multipliers. Assert that the two returned `value` results are different. For example: `duration=60, difficulty=3` with `goal_category="fitness"` (multiplier 1.5 → raw 75) vs `goal_category="general"` (multiplier 1.0 → raw 50) — both are in [1, 100], so they differ. The test must skip or exclude input combinations where both raw scores clamp to the same value.
    - **Property 18: Rule-based engine produces different task-point suggestions for profiles with different goal categories**
    - *For any* task with `name`, `estimated_duration_minutes`, and `difficulty` where the formula produces raw scores that do NOT both clamp to the same boundary for two `ProfileContext` values with different `goal_category` multipliers, the Rule-Based Engine must return different `value` results for those two contexts. When both raw scores clamp to the same value (both 1 or both 100), the property is vacuously satisfied and need not assert a difference.
    - **Validates: Requirements 8.1, 8.4, 10.5**
  - [ ]* 8.5 Write unit tests for `RuleBasedSuggester` (task points)
    - `duration=None, difficulty=None, goal_category="general"` → 10 pts; `duration=15, difficulty=1, goal_category="general"` → 15 pts; `duration=60, difficulty=5, goal_category="general"` → 70 pts; `duration=300, difficulty=5, goal_category="fitness"` → clamped to 100 pts; same output on repeated calls; error on empty name and 201-char name; harmful keywords in harmful context return refusal; protective phrasing passes; cross-profile differentiation for `duration=60, difficulty=3`: fitness=75, learning=60, general=50
    - _Requirements: 8.1, 8.4, 8.5, 11.5_
  - [ ]* 8.6 Write unit tests for `RuleBasedSuggester` (reward cost)
    - `freq=1.0, desirability=3, goal_category="general"` → 70 pts; `freq=0.5, desirability=5, goal_category="fitness"` → 392 pts; `freq=2.0, desirability=1, goal_category="wellness"` → 21 pts; all defaults (`desirability=None, freq=None, goal_category="general"`) → 70 pts; overflow test (`freq=0.001, desirability=5, goal_category="fitness"`) → clamped to 10,000 pts
    - _Requirements: 8.2, 8.4_
  - [ ] 8.7 Write `suggesters/gemini_suggester.py` implementing `GeminiSuggester(BaseSuggester)`
    - Use `google.genai` SDK; read API key from `config.GEMINI_API_KEY`, model from `config.GEMINI_MODEL`, timeout from `config.GEMINI_TIMEOUT_SECONDS`
    - System instruction tells Gemini to refuse harmful activities and return `{"value": int, "reasoning": str}`
    - If response value is out of range, cannot be parsed, API times out, or any other error: raise `SuggesterError`
    - Never embed API key in source code; never send data from other profiles
    - _Requirements: 6.1, 6.2, 6.8, 6.9, 6.10, 6.11, 6.12, 7.1, 7.8, 7.9, 7.11, 13.4_
  - [ ]* 8.8 Write unit tests for `GeminiSuggester`
    - Out-of-range value triggers `SuggesterError`; parse error triggers `SuggesterError`; API exception triggers `SuggesterError`; timeout triggers `SuggesterError`; interface conformance: both `GeminiSuggester` and `RuleBasedSuggester` are instances of `BaseSuggester`
    - _Requirements: 6.8, 6.9, 6.11, 13.1_
  - [ ] 8.9 Write `suggesters/suggester_factory.py` implementing `get_suggester() -> BaseSuggester`
    - Return `GeminiSuggester` when `config.GEMINI_API_KEY` is set; otherwise return `RuleBasedSuggester`
    - Called per-request so env-var changes during development take effect without restart
    - _Requirements: 13.2_
  - [ ] 8.10 Write `services/suggestion_service.py` implementing `suggest_task_points()` and `suggest_reward_cost()`
    - `suggest_task_points`: run safety check first; if harmful → return `None`; else call factory suggester, catch `SuggesterError` and fall back to `RuleBasedSuggester`; ensure final value is in [1, 100] (fall back if Gemini returns out-of-range)
    - `suggest_reward_cost`: same fallback pattern; ensure final value is in [1, 10,000]; validate reward name is non-empty before invoking any suggester
    - Set `source` label: `"Gemini AI"` for Gemini success, `"Rule-based Estimate"` for all fallback cases
    - _Requirements: 6.1, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.11, 6.12, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.11, 8.3, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 13.3_
  - [ ]* 8.11 Write property test for Property 10 — Suggestion values are always within the valid range
    - **Property 10: Suggestion values are always within the valid range**
    - **Validates: Requirements 6.1, 6.11, 7.1, 8.1, 8.2**
  - [ ]* 8.12 Write property test for Property 11 — Generating a suggestion never modifies application state
    - **Property 11: Generating a suggestion never modifies application state**
    - **Validates: Requirements 6.5, 7.5**
  - [ ]* 8.13 Write property test for Property 15 — Safety guardrail suppresses suggestions for harmful tasks
    - Use `st.sampled_from(HARMFUL_KEYWORDS)` in harmful phrasing; assert `None` returned; then protective/avoidance phrasing; assert not `None`
    - **Property 15: Safety guardrail suppresses suggestions for harmful tasks**
    - **Validates: Requirements 11.1, 11.2, 11.5**

- [ ] 9. Build full UI with suggestions and profile context
  - [ ] 9.1 Write `pages/task_form.py` with a `render()` function
    - Fields: name (required), description (optional, max 500 chars), point value (required, 1–10,000), estimated duration in minutes (optional), difficulty 1–5 (optional), recurrence rule (None / daily / weekly)
    - "Suggest Points" button: call `suggest_task_points`; display returned value and reasoning with Suggestion Source Label; "Accept" populates point value field; "Dismiss" leaves field unchanged
    - If `suggest_task_points` returns `None` (harmful content): display supportive message, do not populate the point field
    - On submit: validate and call `create_task` or `update_task`; display validation errors inline; navigate back to dashboard on success
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.6, 6.1, 6.3, 6.4, 6.5, 6.7, 6.8, 6.9, 6.11, 6.12, 11.1, 11.2, 11.6_
  - [ ] 9.2 Write `pages/reward_form.py` with a `render()` function
    - Fields: name (required), description (optional, max 500 chars), redemption cost (required, 1–99,999), desirability 1–5 (optional), target redemptions per week (optional positive float)
    - "Suggest Cost" button: validate that name is non-empty first; call `suggest_reward_cost`; display value and reasoning with Suggestion Source Label; "Accept" populates cost field; "Decline" leaves field unchanged
    - On submit: validate and call `create_reward` or `update_reward`; display validation errors inline; navigate back to dashboard on success
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.6, 7.1, 7.2, 7.3, 7.4, 7.5, 7.7, 7.8, 7.9, 7.10, 7.11_
  - [ ] 9.3 Write `pages/profile_context.py` with a `render()` function
    - Four fields: Goals (text area, max 300 chars), Goal Category (selectbox), Personal Constraints (text area, max 300 chars), Reward Preferences (text area, max 300 chars)
    - On save: call `update_profile_context`; show validation errors inline; navigate back to dashboard on success
    - _Requirements: 1.10_
  - [ ] 9.4 Upgrade `pages/dashboard.py` to link to profile context editor and show full task/reward fields
    - Add "Edit My Profile & Goals" button that navigates to `profile_context` page
    - Replace minimal add forms with links to dedicated `task_form.py` and `reward_form.py` pages (edit actions already navigate there)
    - _Requirements: 1.10, 2.6, 3.6_
  - [ ] 9.5 Checkpoint — verify suggestions and profile context
    - Run the app again. Verify suggestions work (rule-based and optionally Gemini). Verify profile context can be set and influences suggestions. Pause and report results.

---

## Phase 3 — Correctness and Polish

- [ ] 10. Implement cross-cutting service properties
  - [ ] 10.1 Write property test for Property 13 — Data persists exactly across a simulated restart
    - Write profiles, tasks, rewards, and transactions; reopen DB connection; read back; assert field-by-field equality for all types including `desirability`, `target_redemptions_per_week`, `goals`, `goal_category`, `constraints`, `reward_preferences`
    - **Property 13: Data persists exactly across a simulated restart**
    - **Validates: Requirements 9.3, 12.2, 12.5**
  - [ ] 10.2 Write property test for Property 14 — Profile isolation — mutations on one profile never affect another
    - **Property 14: Profile isolation — mutations on one profile never affect another**
    - **Validates: Requirements 1.8**
  - [ ] 10.3 Write property test for Property 17 — Service operations enforce profile ownership
    - Create task/reward under Profile A; call update/delete/complete/redeem with Profile B's `profile_id`; assert `OwnershipError` and no data changes
    - **Property 17: Service operations enforce profile ownership**
    - **Validates: Requirements 1.8**
  - [ ]* 10.4 Write unit tests for ownership enforcement
    - Attempt to complete Profile A's task as Profile B → `OwnershipError`; attempt to delete Profile A's reward as Profile B → `OwnershipError`
    - _Requirements: 1.8_

- [ ] 11. Implement integration tests
  - [ ] 11.1 Write integration test: full task-completion flow
    - Create profile → create task → complete task → verify balance and transaction in DB (including `task_id` on transaction row)
    - _Requirements: 4.1, 4.6, 12.3_
  - [ ] 11.2 Write integration test: full redemption flow
    - Complete tasks to accumulate points → redeem reward → verify balance and transaction (including `reward_id` on transaction row)
    - _Requirements: 5.1, 5.6, 12.3_
  - [ ]* 11.3 Write integration test: demo seed
    - Fresh DB → `seed_demo_profiles()` → assert exactly 2 profiles with different `goal_category`, each with ≥ 3 tasks, ≥ 2 rewards, populated context fields, and ≥ 1 task with context text ≥ 10 chars
    - _Requirements: 10.1, 10.2_
  - [ ]* 11.4 Write integration test: seed idempotency
    - Run `seed_demo_profiles()` twice → assert profile count is still 2 and data is unchanged
    - _Requirements: 10.4_
  - [ ]* 11.5 Write integration test: rule-based engine produces different reward cost suggestions for each demo profile
    - _Requirements: 10.5_
  - [ ]* 11.6 Write integration test: Gemini suggester skipped when key absent
    - Mark with `pytest.mark.skipif(config.GEMINI_API_KEY is None, reason="No Gemini key")`
    - _Requirements: 6.6, 7.6, 13.2_

- [ ] 12. Wire everything together and validate end-to-end
  - [ ] 12.1 Connect all page navigation in `app.py` and verify that `init_schema()` runs before any page, that `seed_demo_profiles()` runs only on empty DB, and that all `st.session_state` keys are initialized at startup
    - _Requirements: 1.2, 1.3, 10.1, 10.4, 12.4_
  - Follow-up: concurrent task completion test — run two threads or processes against one file-based SQLite database completing the same recurring task and assert exactly one succeeds and the balance is credited once.
  - Follow-up: `get_transactions` reads the profile check, the total count and the page in three separate statements; wrap them in one read transaction (or one connection snapshot) so `total_count` cannot go stale, and add a test.
  - [ ] 12.2 Write `conftest.py` for the test suite
    - Provide a `db_connection` fixture that creates an in-memory SQLite DB, runs `init_schema()`, and tears down after each test; configure Hypothesis settings (min 100 iterations per property, `suppress_health_check` where appropriate for DB fixtures)
    - _Requirements: 12.4_
  - [ ]* 12.3 Run the full test suite and confirm all tests pass
    - Run `pytest --tb=short -q` (not in watch mode) and verify zero failures and zero errors
    - _Requirements: all_

- [ ] 13. Final checkpoint — ensure all tests pass
  - Run `pytest --tb=short -q`. Ensure all tests pass and no properties are violated. Ask the user if any questions arise before concluding.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation at logical breaks
- Property tests (marked with `*` unless listed as required) validate universal invariants defined in the design; they complement unit tests and are not stand-alone tasks
- Required (non-starred) property tests: 4.5 (P6 balance conservation), 4.6 (P7 recurrence), 5.5 (P8 redemption conservation), 5.6 (P9 insufficient balance), 10.2 (P14 profile isolation), 10.3 (P17 ownership enforcement)
- Required integration tests: 11.1 (task-completion flow), 11.2 (redemption flow)
- Unit tests (non-starred) validate specific examples and boundary conditions and must be implemented
- Run tests with `pytest --tb=short -q` (single-run mode; do not use `pytest --watch`)
- The `.env` file holds `GEMINI_API_KEY`; without it the app works fully via the Rule-Based Engine
- All DB mutations use explicit `BEGIN`/`COMMIT`/`ROLLBACK` — never rely on SQLite auto-commit
- Recurrence boundaries are always computed in Python using `datetime` and passed as ISO-8601 parameterized strings — do not use SQLite's `strftime('%G-%V', ...)` for recurrence logic
- Follow-up (task 7.5): normalize timestamps to one format (naive local vs timezone-aware) across all services and reject or convert timezone-aware `now` values; verify daily/weekly boundaries on DST spring-forward and fall-back days with explicit-date tests
- Follow-up (task 12): add a concurrent task completion test (two threads or processes, one file-based SQLite DB, same recurring task; exactly one succeeds and the balance is credited once)
- Follow-up (task 12): `get_transactions` reads the profile check, the total count and the page in three separate statements; wrap them in one read transaction (or one connection snapshot) so `total_count` cannot go stale, and add a test.
- UI modules live in `views/`, not `pages/`: Streamlit auto-discovers a `pages/` folder next to the entry script, so task text that mentions `pages/...` refers to `views/...`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1", "2.1"] },
    { "id": 1, "tasks": ["2.2"] },
    { "id": 2, "tasks": ["2.3", "3.1"] },
    { "id": 3, "tasks": ["3.2", "3.3", "3.4", "4.1"] },
    { "id": 4, "tasks": ["4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "5.1"] },
    { "id": 5, "tasks": ["5.2", "5.3", "5.4", "5.5", "5.6", "5.7", "6.1"] },
    { "id": 6, "tasks": ["6.2", "6.3", "7.1"] },
    { "id": 7, "tasks": ["7.2", "7.3"] },
    { "id": 8, "tasks": ["7.4", "7.5"] },
    { "id": 9, "tasks": ["8.1"] },
    { "id": 10, "tasks": ["8.2"] },
    { "id": 11, "tasks": ["8.3", "8.4", "8.5", "8.6", "8.7"] },
    { "id": 12, "tasks": ["8.8", "8.9"] },
    { "id": 13, "tasks": ["8.10"] },
    { "id": 14, "tasks": ["8.11", "8.12", "8.13", "9.1", "9.2"] },
    { "id": 15, "tasks": ["9.3", "9.4", "9.5"] },
    { "id": 16, "tasks": ["10.1", "10.2", "10.3"] },
    { "id": 17, "tasks": ["10.4", "11.1", "11.2", "11.3", "11.4", "11.5", "11.6"] },
    { "id": 18, "tasks": ["12.1", "12.2"] },
    { "id": 19, "tasks": ["12.3", "13"] }
  ]
}
```
