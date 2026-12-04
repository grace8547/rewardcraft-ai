# Product Backlog

Items recorded after Phase 1 manual acceptance testing (tag v0.1.0).
None of these are implemented. They are candidates for later phases and need requirements review before any work starts.

| # | Item | Notes |
|---|---|---|
| 1 | Custom recurrence limits | Let a task allow N completions per day or week, instead of only once per period. |
| 2 | Opening balance migration | Let a profile start with an existing points balance, recorded as its own transaction so history still reconciles. |
| 3 | Completed task status | Show whether a task is done for the current period. |
| 4 | Insufficient balance indicators | Show on each reward whether the current balance covers its cost, and by how much it falls short. |
| 5 | Task categories | Group tasks by category in the catalog and on the dashboard. |
| 6 | Compact dashboard | A denser dashboard layout for profiles with many tasks and rewards. |
| 7 | Undo task completion | Reverse a completion without breaking transaction history. Needs a design decision, for example a compensating transaction rather than deleting a row. |
| 8 | One-time vs repeatable tasks | Make the difference between one-time and repeatable tasks clear in the UI. |

## Existing follow-ups tracked in tasks.md

- Concurrent task completion test (task 12).
- Atomic transaction history read (task 12).