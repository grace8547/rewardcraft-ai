# Requirements Document

## Introduction

RewardCraft AI is a personalized productivity and self-care application built for the Kiroween 2026 hackathon. It lets users define their own tasks and rewards, assign point values to them, and redeem rewards when they earn enough points by completing tasks. A rule-based engine is always available to suggest point values and redemption costs using the active Profile's goals, task durations, difficulty ratings, and reward preferences. Users may optionally enable Gemini AI suggestions by configuring a GEMINI_API_KEY in a local .env file; if the key is absent, the rule-based engine is used automatically. All suggestions are advisory — the user always sets the final values. Multiple local profiles share one installation, each with an independent task catalog, reward catalog, points balance, and transaction history. All data persists in SQLite across restarts.

---

## Glossary

- **System**: The RewardCraft AI application.
- **User**: A person who operates the System under a named local profile.
- **Profile**: A named local identity that owns an independent task catalog, reward catalog, points balance, and transaction history. Each Profile stores structured context fields — `goals`, `goal_category`, `constraints`, and `reward_preferences` — that personalize point and cost suggestions. Profiles are not secured by passwords and are intended for hackathon demonstration only.
- **Task**: A unit of work defined by the User, with a name, optional description, point value, and optional recurrence rule.
- **Reward**: An incentive item defined by the User, with a name, optional description, and a redemption cost in points.
- **Point**: The unit of currency in the System. Points are Profile-specific and have no universal monetary value.
- **Balance**: The current total of unspent Points owned by a Profile.
- **Task Completion**: The act of a User marking a Task as done, which awards the Task's saved point value to the Balance.
- **Redemption**: The act of a User claiming a Reward by spending Points equal to the Reward's saved redemption cost.
- **Transaction**: An immutable record of a single Balance change, capturing the amount, direction (credit or debit), source (task completion or redemption), timestamp, and resulting Balance.
- **Gemini Suggester**: The System component that calls the Google Gemini API to generate point and cost suggestions. Only active when GEMINI_API_KEY is configured.
- **Rule-Based Engine**: The always-available, context-aware, deterministic component that generates point and cost suggestions using the active Profile's goals, estimated task duration, task difficulty, and reward preferences, without making any network calls.
- **Suggestion**: A Gemini- or rule-based-generated proposed point value or redemption cost, accompanied by a brief reasoning explanation.
- **Suggestion Source Label**: A UI label indicating whether a suggestion was produced by the Gemini Suggester ("Gemini AI") or the Rule-Based Engine ("Rule-based Estimate").
- **Recurrence Rule**: A configuration on a Task that limits how many times the Task may be completed per day or per week.
- **Context**: User-provided structured information describing a task or reward, including goals, estimated task duration, task difficulty, and reward preferences, used to inform suggestions from both the Gemini Suggester and the Rule-Based Engine.
- **.env file**: A local environment file, excluded from version control, that may contain GEMINI_API_KEY and other environment-specific configuration.

---

## Requirements

### Requirement 1: Profile Management

**User Story:** As a User, I want to create and select named local profiles, so that each person in a demo can maintain an independent reward economy without logging in.

#### Acceptance Criteria

1. THE System SHALL store each Profile with a unique name of 1–32 characters containing only letters, digits, spaces, hyphens, or underscores, a creation timestamp, and a current Balance expressed as a non-negative integer number of points.
2. WHEN the System starts and one or more Profiles exist, THE System SHALL display a profile selection screen listing all existing Profiles by name.
3. WHEN the System starts and no Profiles exist, THE System SHALL display the profile creation screen directly.
4. WHEN a User enters a valid unique name and confirms, THE System SHALL create a new Profile with a Balance of zero points.
5. IF a User enters a name that already exists, THEN THE System SHALL display an error message indicating the name is taken and prompt the User to choose a different name.
6. IF a User enters a name that violates the length or character rules, THEN THE System SHALL display an error message indicating the naming rules and prevent Profile creation.
7. WHEN a User selects an existing Profile, THE System SHALL load that Profile's task catalog, reward catalog, Balance, and transaction history and present the main dashboard.
8. THE System SHALL support a minimum of 10 simultaneous Profiles such that modifying the Balance, task catalog, reward catalog, or transaction history of one Profile does not alter the corresponding data of any other Profile.
9. THE System SHALL provide a clearly visible "Create My Own Profile" action on the profile selection screen, including when demo Profiles exist, allowing a User to create and use a new independent Profile.
10. WHEN a User opens an existing Profile, THE System SHALL provide a way to view and edit the Profile's `goals`, `goal_category`, `constraints`, and `reward_preferences` at any time.

---

### Requirement 2: Task Catalog Management

**User Story:** As a User, I want to create, edit, and delete tasks in my personal catalog, so that I can track the work I want to reward myself for completing.

#### Acceptance Criteria

1. WHEN a User submits a new Task with a name of 1–100 non-whitespace-only characters and a point value between 1 and 10,000 inclusive, THE System SHALL save the Task to the active Profile's task catalog.
2. IF a User submits a Task with a name that is absent, blank, or exceeds 100 characters, THEN THE System SHALL display a validation error indicating the name requirement and reject the submission.
3. IF a User submits a Task with a point value that is zero, negative, or greater than 10,000, THEN THE System SHALL display a validation error indicating the allowed point range and reject the submission.
4. WHEN a User edits a Task's name, description, point value, or Recurrence Rule, THE System SHALL apply the same name and point value validation rules as Task creation, save the updated values only if validation passes, and retain all existing Transaction records that reference the original Task unchanged.
5. WHEN a User deletes a Task, THE System SHALL remove the Task from the catalog and retain all existing Transaction records that reference it.
6. THE System SHALL allow a Task to carry an optional free-text description of up to 500 characters.
7. THE System SHALL display all Tasks in the active Profile's task catalog sorted alphabetically by name, showing each Task's name, point value, and Recurrence Rule.

---

### Requirement 3: Reward Catalog Management

**User Story:** As a User, I want to create, edit, and delete rewards in my personal catalog, so that I can define the incentives I want to work toward.

#### Acceptance Criteria

1. WHEN a User submits a new Reward with a name of 1–100 characters and a redemption cost between 1 and 99,999 (inclusive), THE System SHALL save the Reward to the active Profile's reward catalog.
2. IF a User submits a Reward without a name or with a name exceeding 100 characters, THEN THE System SHALL display a validation error and reject the submission.
3. IF a User submits a Reward with a redemption cost less than 1 or greater than 99,999, THEN THE System SHALL display a validation error and reject the submission.
4. WHEN a User edits a Reward's name, description, or redemption cost, THE System SHALL save the updated values without altering existing Transaction records that reference the original Reward.
5. WHEN a User deletes a Reward, THE System SHALL remove the Reward from the catalog and retain all existing Transaction records that reference it.
6. THE System SHALL allow a Reward to carry an optional free-text description of up to 500 characters.
7. THE System SHALL display all Rewards in the active Profile's catalog sorted alphabetically by name, showing each Reward's name and redemption cost.

---

### Requirement 4: Task Completion and Point Awarding

**User Story:** As a User, I want to mark a task as complete and receive the points I set for it, so that I can build up my balance toward a reward.

#### Acceptance Criteria

1. WHEN a User marks a Task as complete, THE System SHALL credit the Task's saved point value to the active Profile's Balance and record a Transaction.
2. WHEN a User marks a Task as complete, THE System SHALL display the updated Balance within 2 seconds.
3. WHILE a Task has a Recurrence Rule of "daily", THE System SHALL allow the User to complete that Task at most once per calendar day per Profile, where a calendar day resets at midnight in the device's local timezone.
4. WHILE a Task has a Recurrence Rule of "weekly", THE System SHALL allow the User to complete that Task at most once per calendar week per Profile, where a calendar week spans Monday through Sunday in the device's local timezone.
5. IF a User attempts to complete a Task that has reached its Recurrence Rule limit for the current period, THEN THE System SHALL reject the completion and display a message indicating the date and time when the Task next becomes available, expressed in the device's local timezone.
6. THE System SHALL record each Transaction with the Task name, point amount credited, a timestamp in the device's local timezone, and the resulting Balance.
7. IF crediting points or recording the Transaction fails, THEN THE System SHALL display an error message indicating the completion could not be saved, leave the Profile's Balance unchanged, and not record a partial Transaction.

---

### Requirement 5: Reward Redemption and Point Deduction

**User Story:** As a User, I want to redeem a reward by spending my points, so that I can enjoy the incentive I worked toward.

#### Acceptance Criteria

1. WHEN a User initiates Redemption of a Reward and the active Profile's Balance is greater than or equal to the Reward's redemption cost, THE System SHALL deduct the redemption cost from the Balance and record a Transaction.
2. IF a User initiates Redemption and the active Profile's Balance is less than the Reward's redemption cost, THEN THE System SHALL display the shortfall in points and reject the Redemption without modifying the Balance.
3. WHEN a Redemption is successfully completed, THE System SHALL display the updated Balance within 1 second.
4. WHEN a User initiates Redemption, THE System SHALL present a confirmation prompt displaying the Reward name, cost, and resulting Balance before executing the deduction.
5. IF a User cancels the confirmation prompt, THEN THE System SHALL make no changes to the Balance or Transaction history.
6. THE System SHALL record each Redemption Transaction with the Reward name, point amount deducted, timestamp, and resulting Balance.
7. IF a User confirms the Redemption prompt and the Reward is no longer available at the time of deduction, THEN THE System SHALL reject the Redemption, display an error message indicating the Reward is unavailable, and make no changes to the Balance or Transaction history.
8. IF a User confirms the Redemption prompt and the active Profile's Balance is insufficient at the time of deduction, THEN THE System SHALL reject the Redemption, display an error message indicating insufficient points, and make no changes to the Balance or Transaction history.

---

### Requirement 6: AI-Assisted Point Suggestion for Tasks

**User Story:** As a User, I want the AI to suggest a point value for a task based on my personal context, so that my point economy reflects my own goals and situation.

#### Acceptance Criteria

1. WHEN a User provides a task name and optional Context (including goals, estimated task duration, difficulty, and reward preferences up to 500 characters) and clicks "Suggest Points", THE System SHALL return a proposed point value in the range of 1 to 100 inclusive and a non-empty plain-language explanation of the reasoning.
2. THE System SHALL send to the Gemini Suggester only the task name, optional Context, and any existing Profile-level preference hints stored in the User's own Profile; THE System SHALL never send passwords, authentication tokens, or data belonging to other Profiles.
3. WHEN a User accepts a Suggestion, THE System SHALL populate the point value field with the suggested value; the User may edit the value before saving.
4. WHEN a User dismisses the suggestion panel or navigates away from the task form without accepting, THE System SHALL leave the point value field unchanged.
5. THE System SHALL not automatically save a Task or modify the Balance based on a Suggestion alone.
6. IF GEMINI_API_KEY is not configured in the environment, THEN THE System SHALL use the Rule-Based Engine for all suggestions without attempting to contact the Gemini API.
7. WHILE the Gemini API is unavailable, THE System SHALL invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate" to inform the User that the suggestion did not originate from the Gemini Suggester.
8. IF the Gemini API returns an error response, THEN THE System SHALL invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate" without exposing raw API error details to the User.
9. IF the Gemini API request times out or returns a quota-exceeded error, THEN THE System SHALL automatically invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate".
10. THE Gemini Suggester SHALL accept GEMINI_API_KEY exclusively from environment variables or the local .env file and SHALL never embed the key in source code or database records.
11. IF the Gemini Suggester returns a proposed point value outside the range of 1 to 100 inclusive, THEN THE System SHALL reject the suggestion, invoke the Rule-Based Engine, and display a Suggestion Source Label of "Rule-based Estimate" to the User.
12. WHEN the Gemini Suggester produces a suggestion, THE System SHALL display a Suggestion Source Label of "Gemini AI" adjacent to the displayed value in the UI.

---

### Requirement 7: AI-Assisted Cost Suggestion for Rewards

**User Story:** As a User, I want the AI to suggest a fair redemption cost for a reward based on my personal context, so that rewards feel appropriately earned without being out of reach.

#### Acceptance Criteria

1. WHEN a User provides a reward name and clicks "Suggest Cost", THE System SHALL return a proposed redemption cost between 1 and 10,000 points and an explanation of the reasoning no longer than 300 characters.
2. WHEN a User accepts a Suggestion, THE System SHALL populate the redemption cost field with the suggested point value.
3. WHEN a User accepts a Suggestion, THE System SHALL allow the User to edit the populated redemption cost field before saving.
4. WHEN a User declines a Suggestion, THE System SHALL leave the redemption cost field unchanged.
5. THE System SHALL not automatically save a Reward or modify the Balance based on a Suggestion alone.
6. IF GEMINI_API_KEY is not configured in the environment, THEN THE System SHALL use the Rule-Based Engine for all cost suggestions without attempting to contact the Gemini API.
7. IF the Gemini API is unreachable when a cost suggestion is requested, THEN THE System SHALL invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate".
8. IF the Gemini API returns an error response for a reward cost request, THEN THE System SHALL invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate" without exposing raw API error details to the User.
9. IF the Gemini API request times out or returns a quota-exceeded error for a reward cost request, THEN THE System SHALL automatically invoke the Rule-Based Engine and display a Suggestion Source Label of "Rule-based Estimate".
10. IF a User clicks "Suggest Cost" without providing a reward name, THEN THE System SHALL display a validation message indicating that a reward name is required and SHALL NOT invoke the Gemini Suggester or the Rule-Based Engine.
11. WHEN the Gemini Suggester produces a cost suggestion, THE System SHALL display a Suggestion Source Label of "Gemini AI" adjacent to the displayed value in the UI.

---

### Requirement 8: Rule-Based Recommendation Engine

**User Story:** As a User, I want the app to always provide point and cost suggestions without requiring any external API or internet connection, so that I can use the system regardless of API availability or whether I have configured a Gemini API key.

#### Acceptance Criteria

1. THE Rule-Based Engine SHALL produce a point suggestion for any task using the active Profile's goals, the task's estimated duration, and difficulty rating, returning an integer value between 1 and 100 inclusive, without making any network calls.
2. THE Rule-Based Engine SHALL produce a cost suggestion for any reward using the active Profile's reward preferences and the reward's description, returning an integer value between 1 and 10,000 inclusive, without making any network calls.
3. WHEN the Rule-Based Engine produces a suggestion, THE System SHALL display a Suggestion Source Label of "Rule-based Estimate" adjacent to the displayed value in the UI.
4. THE Rule-Based Engine SHALL return the same suggestion for the same input on every invocation, regardless of the number of prior invocations or elapsed time.
5. IF the task name or reward name supplied to the Rule-Based Engine is empty or exceeds 200 characters, THEN THE Rule-Based Engine SHALL return an error indicating the input is invalid without producing a suggestion.
6. THE Rule-Based Engine SHALL be available even when GEMINI_API_KEY is not configured, without displaying any error or degraded-state message to the User.

---

### Requirement 9: Transaction History

**User Story:** As a User, I want to see a full history of my point transactions, so that I can understand how my balance changed over time.

#### Acceptance Criteria

1. THE System SHALL display the currently selected Profile's Transaction history in reverse-chronological order (most recent Transaction first).
2. THE System SHALL show for each Transaction: the type (task completion or redemption), the source name (task or reward name), the point amount with its direction (positive for earned points, negative for redeemed points), the timestamp in local time formatted as YYYY-MM-DD HH:MM, and the running Balance after the Transaction.
3. THE System SHALL persist all Transactions in SQLite such that, after a restart, each Transaction is reloaded with the same type, source name, point amount, timestamp, and post-transaction Balance as before the restart.
4. THE System SHALL display the 50 most recent Transactions per Profile in a single scrollable view, and IF the Profile has more than 50 Transactions, THEN THE System SHALL provide a way to load older Transactions in batches of 50.
5. IF the active Profile has no Transactions, THEN THE System SHALL display a message indicating that no transaction history is available.

---

### Requirement 10: Personalized Reward Economy Demo

**User Story:** As a demo presenter, I want two pre-configured example profiles to be available at first launch, so that I can illustrate how the same task receives different point suggestions for users with different goals and constraints.

#### Acceptance Criteria

1. WHEN the System is launched for the first time on a fresh database, THE System SHALL create exactly two example Profiles, each containing at least 3 pre-populated tasks, at least 2 pre-populated rewards, and at least 1 populated set of profile context fields (`goals`, `goal_category`, `constraints`, `reward_preferences`), where the two Profiles differ in at least one goal category and at least one constraint type (such as time or budget).
2. THE System SHALL include example Context text of at least 10 characters on at least one task in each demo Profile so that a presenter can demonstrate a suggestion call without entering any text.
3. THE System SHALL allow the presenter to interact with the demo Profiles exactly as a regular User, including completing tasks, redeeming rewards, and requesting suggestions.
4. THE System SHALL not overwrite or reset demo Profile data on subsequent launches.
5. IF a suggestion is requested for the same task in both demo Profiles, THEN THE Rule-Based Engine SHALL return point suggestions that differ by at least 1 point, reflecting the distinct profile contexts (goals, durations, difficulties).
6. THE System SHALL make the "Create My Own Profile" action available alongside the two example Profiles, without requiring a demo Profile to be selected first.

---

### Requirement 11: Safety and Wellbeing Guardrails

**User Story:** As a User, I want the system to avoid reinforcing unhealthy behavior, so that the reward economy supports my wellbeing rather than undermining it.

#### Acceptance Criteria

1. BEFORE invoking either suggestion provider, THE System SHALL check the task name and description for clearly harmful activities, including explicit encouragement of food restriction, sleep deprivation, unsafe overwork, or physical harm.
2. IF a task clearly promotes a harmful activity, THEN THE System SHALL refuse to generate or display a point suggestion from either provider and SHALL show a brief, supportive explanation without assigning even a minimum point value.
3. WHEN constructing a prompt for the Gemini Suggester, THE System SHALL instruct Gemini not to reward clearly harmful activities and to return a refusal indication rather than a numeric point suggestion for such requests.
4. IF the Gemini Suggester returns a suggestion or reasoning that promotes a clearly harmful activity, THEN THE System SHALL suppress the suggestion and show the same supportive explanation, without displaying the unsafe output.
5. THE Rule-Based Engine SHALL apply the same safety check before calculating points. A keyword match alone SHALL NOT automatically classify a task as harmful when it describes a healthy or protective action (for example, "avoid sleep deprivation").
6. WHEN a task is ambiguous, THE System SHALL ask the User to clarify or rephrase it rather than awarding points for a potentially harmful interpretation.

---

### Requirement 12: Data Persistence

**User Story:** As a User, I want all my tasks, rewards, balances, and history to be saved between sessions, so that I do not lose progress when I close and reopen the app.

#### Acceptance Criteria

1. THE System SHALL store all Profile data, Task catalog data, Reward catalog data, Balance data, and Transaction data in a single SQLite database file.
2. WHEN the System starts, THE System SHALL load all data from the SQLite database file such that every previously persisted record is retrievable and no field value differs from the value at the time of last write.
3. WHEN a Transaction is recorded, THE System SHALL write the Transaction record to the database before updating the displayed Balance.
4. WHEN the System creates the database for the first time, THE System SHALL initialize tables for Profile, Task catalog, Reward catalog, Balance, and Transaction data before accepting any User input.
5. THE System SHALL persist each Transaction such that when read back the type, source name, point amount (exact integer), timestamp (to the nearest second), and resulting Balance are identical to the values at write time.
6. IF the SQLite database file is missing or cannot be opened on startup, THEN THE System SHALL display an error message indicating the data cannot be loaded and prevent further User interaction until the issue is resolved.
7. THE System SHALL read GEMINI_API_KEY exclusively from the environment or a local .env file and SHALL NOT persist the key in the SQLite database or any other file tracked by version control.

---

### Requirement 13: Provider Modularity

**User Story:** As a developer, I want the suggestion provider to be interchangeable, so that additional AI providers can be added in the future without changing the rest of the application.

#### Acceptance Criteria

1. THE System SHALL define a single suggestion provider interface that both the Gemini Suggester and the Rule-Based Engine implement, such that substituting one for the other requires no changes outside the provider module.
2. THE System SHALL select the active suggestion provider at startup based on whether GEMINI_API_KEY is present in the environment, defaulting to the Rule-Based Engine if the key is absent.
3. WHEN GEMINI_API_KEY is present and the Gemini Suggester is active, THE System SHALL fall back to the Rule-Based Engine if the Gemini API is unreachable, times out, or returns a quota-exceeded error, without requiring a restart.
4. THE System SHALL use a configurable Gemini request timeout with a default of 8 seconds; when the timeout is reached, THE System SHALL return a Rule-based Estimate without waiting indefinitely.
