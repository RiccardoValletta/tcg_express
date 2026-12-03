# Agent instructions
Read and follow `CLAUDE.md` in this folder. It holds the team rules for every coding agent, not only Claude Code (Kiro included: see also `.kiro/steering/`).
Then read `CLAUDE.local.md` (who you work for), `docs/project_brief.md`, `docs/contracts.md`, `docs/sponsors.md`, `JUDGING_LOG.md` and all of `docs/team/`.
**Also read `TASKS.md` (the canonical task board) and `contracts/README.md` (module hand-off contracts) before choosing or doing any work.**
Requirements and strategy: `CardScout_Agent_Task_Planning_Brief.md` (it supersedes older strategy where they conflict; open conflicts are in `TASKS.md` → Decision Log).

## Keep judging evidence current
Update JUDGING_LOG.md in the same change whenever you add or
modify a relevant integration, make a decision that affects a
judging criterion, or deploy a build that changes the judge demo.

Append what changed, why, which criteria it supports, where it
lives in the app and repo, and what you verified. For deployments,
record the environment, URL, and revision when available.

When CREEM or Keenable changes, refresh its row with the user-facing
flow, implementation location, user benefit, and a reproducible demo
step. Label simulated or unverified behavior and keep credentials
out of the log.

## Who is who
| Brief name | Repo name | Task prefix | Module | Brief file |
|---|---|---|---|---|
| Ricardo | Riccardo | `R-` | card catalog/search + deck (basket) selection; lead, API, frontend | `docs/team/riccardo.md` |
| Basil | Bassel | `B-` | Keenable research, normalization, average + best listing | `docs/team/bassel.md` |
| James | Jaime | `J-` | CREEM, checkout quote, orders, confirmation | `docs/team/jaime.md` |

File ownership still follows `CLAUDE.md` until the lead updates it (`TASKS.md` D-12). If a task needs a file owned by someone else, keep the change minimal, say so in the PR and in your brief's Requests, and get their approval before merging.

## "What should I do next?" protocol
When your user asks "What should I do next?" (or names themselves, e.g. "I am Basil"):

1. **Identify the owner** from the request or `CLAUDE.local.md`; map brief names with the table above. If unknown, ask once.
2. **Sync:** `git pull --rebase` (or `git fetch && git rebase origin/main` on a branch), then read `TASKS.md`, `contracts/README.md` and the files the candidate task touches. Treat board status as provisional until the code confirms it.
3. **Select** the highest-priority `TODO` task for that owner whose `Depends On` tasks are all `DONE` (a `D-xx` dependency must be DECIDED) and whose gate is satisfied. P0 before P1; no P1 while the owner has an eligible P0 unless the user approves. Ties: the task that unblocks a teammate or the MVP path (G6) first, then ID order. Contract tasks may proceed against `contracts/fixtures/` when the counterpart isn't built.
4. **No eligible task?** Report the exact blockers (task IDs, decisions) and propose a small mock/contract task inside the owner's area.
5. **Claim it:** set `IN_PROGRESS`, put `(<name>: <one-line plan>)` in the Task cell, update `Last Updated`, and commit/push that board change on its own **before coding** (so teammates' agents see the claim). Never take a task another person has `IN_PROGRESS`.
6. **Implement only that task** (plus essential prerequisite fixes), follow existing conventions, and add focused tests. If you change a payload in `contracts/`, follow `contracts/README.md` → "Changing a contract".
7. **Verify:** run the task's acceptance checks and `cd backend && pytest -q` (or `python run.py --test`). Mark `DONE` only when acceptance is met and checks pass, with evidence in the Deliverable cell (commit, test names). Otherwise leave `IN_PROGRESS` or set `BLOCKED` with the concrete reason.
8. **Record:** in the same commit as the work, update `TASKS.md` (status, evidence, gates, Decision Log, Handoff notes), your brief (Now/Done/Log), and `JUDGING_LOG.md` when judging-relevant. Re-read `TASKS.md` right before editing and edit only your rows/sections; resolve rebase conflicts by keeping both sides' updates, never by overwriting.
9. **Never invent** sponsor API capabilities, successful transactions, vendor orders, prices, historical data or test results. Fixture data stays labeled `mocked`/`fixture`.

### Response format: task selection
```text
Selected task: <ID> — <short title>
Owner: <name>
Why now: <dependencies met / unblocks whom>
Scope: <exact work>
Acceptance: <specific observable tests>
Files/interfaces: <expected touchpoints>
Blockers: <none or explicit reason>
```

### Response format: after implementation
```text
Task: <ID> — <DONE | IN_PROGRESS | BLOCKED>
Implemented: <summary>
Files changed: <paths>
Validation: <commands and actual results>
Interface/handoff notes: <changes>
Next eligible task: <ID or blocker>
```

## Branches
- Before `e2e-green` (`git tag -l e2e-green` empty) small commits to `main` are allowed (CLAUDE.md phase 1), but **prefer a branch per task** so modules develop independently: `feat/<name>-<task-id>-<topic>` (e.g. `feat/bassel-B-06-average`), `fix/<name>-<task-id>-<topic>`, contract changes `docs/contract-<topic>` (merged first).
- Keep branches short (merge within 60–90 min), rebase on `origin/main` at least every 30 min, and keep `tests/test_contracts.py` green: it is what lets the three branches meet.
