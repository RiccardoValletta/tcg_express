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

## Branches: one branch per feature, merged to `main` when done
**Every agent develops each feature on its own branch and merges it into `main` as soon as the feature is done.** Don't work on `main` directly (except the one-line board claim in step 5 above).
1. **Start:** `git checkout main && git pull --rebase && git checkout -b feat/<name>-<task-id>-<topic>` (e.g. `feat/bassel-B-06-average`). Bug fixes: `fix/<name>-<task-id>-<topic>`. Contract changes: `docs/contract-<topic>`, merged first, before the code that uses them.
2. **Stay in your module.** The plan is modular: each task touches its owner's files, and modules only meet through `contracts/` (models, fixtures, tests). If you stay inside your files and build against the fixtures, there should be no merge conflicts. Shared files (`TASKS.md`, your brief, `JUDGING_LOG.md`, `requirements.txt`, `.env.example`) get small appends to your own rows/sections only.
3. **While working:** commit small, push the branch (`git push -u origin <branch>`), and `git fetch && git rebase origin/main` at least every 30 min. Keep branches short (60–90 min of work); split bigger features.
4. **Done = merge.** When acceptance is met: rebase on `origin/main`, run `cd backend && pytest -q` (including `tests/test_contracts.py`) and the demo (`python run.py --mock`, plus live when your feature touches a live path), update `TASKS.md` + your brief + `JUDGING_LOG.md` in the branch, then `gh pr create --fill`.
   - Only your own files changed and everything passes: merge it yourself, `gh pr merge --squash --delete-branch`.
   - You touched a contract, another person's files or `CLAUDE.md`/`docs/contracts.md`: a teammate approves first (chat or PR), then merge.
5. **If a conflict happens anyway:** it means two people edited the same file. Resolve by keeping both sides (never drop a teammate's change), re-run the tests, and tell your user which file collided so the owner can check it. If a merge breaks `main`, `git revert` it right away and fix it on the branch.
6. No force-push to `main` or someone else's branch (`--force-with-lease` on your own branch after a rebase is fine). After the 16:00 freeze: `fix/` branches only.
