# Hackathon kickoff playbook (for the lead agent)

> **How to use:** after the track reveal, Riccardo gives his agent (the **lead agent**) this file plus the official assignment. That is everything it gets.
> **Hard rule: no code reuse.** Build everything from scratch in a **new, empty repository**. Ignore every other folder or repo on this machine, including earlier practice projects: don't read, copy or import from them. This file is self-contained. All templates are below, and they contain no code.

The lead agent's job: create the new repo, set up the team scaffolding (§3, from the templates in §10), verify the sponsor APIs, and build a **first-draft end-to-end pipeline** (§5). After that the team only tests, tweaks and adds features: on `main` until the first green run, then on feature branches (§7).

---

## 0. Inputs (Riccardo fills these in; the agent asks only for what's missing)
- **Assignment:** the official track text, rules and judging criteria (pasted in full)
- **Chosen idea in one sentence:** For [user], turn [input] into [outcome]
- **Sponsor APIs the demo must call:** [names]
- **Team:** Bassel, Jaime, Riccardo. **Riccardo is the lead** and owns the shared docs. Absent: [names]
- **Repo:** a new empty GitHub repo URL, or "create one" (then run `gh repo create <name> --private --source . --push` if `gh auth status` is OK; otherwise ask Riccardo to create it)
- **Where on disk:** a new empty folder, e.g. `~/hackathon/<project-name>`
- **Must or must not use:** [stack, hosting, data rules from the assignment]

The agent decides everything else itself and records each decision in the project brief's **Decisions log**.

---

## 1. Before 09:00 (each person; ideally the night before)
- [ ] Python 3.11+, git and `gh` installed; `gh auth status` OK; teammates can be added to the new repo.
- [ ] Claude API credits claimed. `ANTHROPIC_API_KEY` exists (platform.claude.com → Settings → API Keys). A Claude subscription is **not** an API key.
- [ ] An account for each sponsor that needs one, and **any Early Access requests already sent**. Some features need manual approval that can take hours.
- [ ] Keys are typed by each human into `.env` in their own terminal. Never paste them into an agent chat or the group chat; share by direct message. **Claim tokens and owner secrets are never shared.**

---

## 2. Order of work and timing
| Time | Step | Section |
|---|---|---|
| 09:30–09:40 | New repo + scaffolding files (from the templates) + first push | §3 |
| 09:40–10:00 | Verify every sponsor API live; write `docs/sponsors.md` + the sponsor-check script | §4 |
| 10:00–10:15 | Fill the brief, contracts and 3 personal briefs (`docs(shared):` commit) | §3 + §10 |
| 10:15–11:00 | Backbone + first draft of every module, honest mocks, self-checks | §5 |
| 11:00 | Riccardo runs it in the browser → push → hand-off message → each owner takes over their module | §5, §8 |
| ≈12:00 | First green end-to-end run → tag `e2e-green` → branch mode | §6, §7 |
| 16:00 | Feature freeze: only `fix/` branches from here | §7 |

---

## 3. Create the repo and scaffolding (lead agent)
1. Create the new folder and run `git init -b main`. Set the remote to the new repo.
2. Create these files from §10, filling in what the inputs already tell you:
   `CLAUDE.md`, `AGENTS.md`, `CLAUDE.local.md.example`, `CLAUDE.local.md` (for Riccardo, gitignored), `.gitignore`, `.env.example`, `README.md`, `docs/project_brief.md`, `docs/contracts.md`, `docs/team/bassel.md`, `docs/team/jaime.md`, `docs/team/riccardo.md`, `docs/sponsors.md`, `docs/pitch.md`. Also add this playbook as `docs/kickoff.md`.
3. First commit: `chore: team scaffolding`. Push it so teammates can clone right away and start reading.
4. **Split the work by pipeline stage**, so each person owns one sponsor integration and one directory:

| Role | Owner (default) | Owns | Content |
|---|---|---|---|
| A1 | Bassel | `<stage-1 dir>/` | sponsor #1 integration: getting data in |
| A2 | Jaime | `<stage-2 dir>/` | the LLM decision + sponsor #2 integration: acting on the data |
| B+C | Riccardo | `server/`, `web/`, `mocks/`, `scripts/`, `README.md`, all of `docs/` except other people's briefs | orchestration, UI, mocks, sponsor checks, README, pitch, video, contracts |

Adapt to the track: with one sponsor, split it into its "read" half and its "act" half. Swap people if their skills fit better.

---

## 4. Verify the sponsors live FIRST (before writing contracts)
Contracts written from memory turned out wrong in practice: wrong parameter names, a feature that turned out to be MCP-only, and a missed keyless sandbox. So:
1. Fetch each sponsor's machine-readable docs: try `https://<docs-site>/llms.txt` first, then the specific pages (many docs sites serve `<page>.md`). Look for these things:
   - keyless, sandbox or agent-signup options
   - the auth header and base URL
   - rate limits
   - a required or refused `User-Agent`
   - Early Access gates
   - test or sandbox modes, and test cards
   - redirect and webhook parameters and how their signatures work
   - MCP-only features
2. Write `scripts/sponsor_check.py` from scratch:
   - **Standard library only**, so it runs before the venv exists.
   - One subcommand per sponsor, plus `all`.
   - It reads `.env` itself and **never prints a secret**.
   - It prints ✓/✗ for each feature, with timing and the first useful result.
   - If a sponsor offers a keyless sandbox that creates a key, the script creates it **once** and writes the key into `.env` without printing it.
3. Fill `docs/sponsors.md` (template in §10) with what was **actually observed**: real response shapes, real gotchas.
4. Anything not accessible yet goes into the brief's **Open questions** with an owner, a next step and a fallback.

> The agent's sandbox **cannot read `.env`**. For checks that need a key, the human runs `python3 scripts/sponsor_check.py <sponsor>` in their own terminal and pastes the output. Payment-style flows: make one real test payment, then read the server log for the exact return parameters before writing verification code.

---

## 5. Backbone + first draft of every part (lead agent)
The goal is a **v0 of every module with real sponsor calls**, not empty placeholders, so that owners iterate instead of starting from zero.

### Default architecture (use it unless the assignment demands otherwise)
- **One process:** Python 3.11+, FastAPI and uvicorn. It serves a static frontend from `web/` (plain HTML/CSS/JS, no build step, libraries only from a CDN) and the API under `/api`.
- **Pipeline:** `server/orchestrator.py` calls the module functions in order. For each step it streams an event over **Server-Sent Events** (`GET /api/run/stream?input=…`): `{run_id, step, status: started|done|error, message, data, mocked, ts}`. The UI shows a live step log and renders each section as soon as its step is done. The last event is `done`, carrying the full result.
- **Module contract:**
  - Plain functions; plain JSON-serializable dicts and lists in and out.
  - `snake_case` keys, money in integer cents, ISO dates, `null` for unknown values (never omit a key).
  - Functions **raise on failure**: no silent empty results.
- **Honest mocks:**
  - Every step has realistic mock data for the demo input in `mocks/*.json`.
  - If a step raises, the orchestrator emits `error`, uses that step's mock, sets `mocked: true` and continues. The UI shows a "mock" badge on that step, and a final banner says "N of M steps live".
  - **Unfinished functions must `raise NotImplementedError`, never return mock data themselves.** Otherwise the UI shows mock data as live.
  - `USE_MOCKS=true` makes every module return its mock without making any network call.
- **Demo safety:**
  - Save the last good run to `cache/last_run.json` (gitignored) and add a **Load last run** button.
  - Mock-mode links (e.g. mock checkout URLs) point at our own routes, so the whole flow can be clicked through offline.
  - Any success claim (payment, booking, …) is verified server-side before the UI shows it.
- **Safety with sponsor APIs:**
  - Read secrets from the environment (`python-dotenv`).
  - Use sandbox or test modes only, and **refuse to run against production hosts**.
  - Send a custom `User-Agent` on every outgoing request.
- **LLM calls:**
  - Use the Claude Messages API with structured output (`output_config.format` with a JSON schema).
  - Check the output in code (types, ranges, and that every cited source exists in the input), and retry once if it fails.
  - Model from `ANTHROPIC_MODEL`, defaulting to the latest capable model listed in the official model docs.

### Build order
1. `requirements.txt` → `server/` (routes + orchestrator) → `mocks/` → `web/` → the v0 of each owner's module, following the plan in their brief and what §4 verified.
2. **Checks the agent runs itself:**
   - `python3 -m py_compile` on every `.py` file
   - `node --check` on every `.js` file
   - `python3 -m json.tool` on every mock
   - a pipeline dry run in a plain Python process with `USE_MOCKS=true` (the orchestrator shouldn't need FastAPI to import)
3. **Checks only the human can run:**
   - **The agent sandbox may block these:** `pip install`, and running servers the browser can reach.
   - Give Riccardo these exact commands for his own terminal:
     ```bash
     python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
     USE_MOCKS=true uvicorn server.main:app --host 0.0.0.0 --port 8000     # then without USE_MOCKS
     ```
   - On WSL, if the browser can't connect, keep `--host 0.0.0.0`; if it still fails, open `http://<first IP of hostname -I>:8000`.
4. After Riccardo confirms that the mock run works in the browser: commit, push, and send the hand-off message (§8). **From then on each module belongs to its owner, and the lead agent no longer edits it.**

---

## 6. Phase 1: everyone on `main` until the first green run
- Everyone commits **directly to `main`** in small commits, running `git pull --rebase` before every push.
- **Sync at every :00 and :30:** pull, run the demo with `USE_MOCKS=false`, and read every brief's Blocked and Requests.
- **Green means:** a fresh clone → the README commands → the demo input gives the expected output, with **real sponsor calls and no mock badge on any must-have step**. Then Riccardo's agent runs:
  ```bash
  git tag -a e2e-green -m "first green end-to-end run" && git push origin e2e-green
  ```
  and announces **"Branch mode is on"** (§8).

## 7. Phase 2: feature branches (after `e2e-green`, until 16:00)
These rules are also in `CLAUDE.md` (§10), so every agent follows them:
- **Branch names:** start a branch from the latest `main`: `feat/<name>-<topic>`, `fix/<name>-<topic>`, or `docs/contract-<topic>` (contract owner only, merged first).
- **Keep them short:** merge within 60–90 minutes, split anything bigger, and run `git fetch && git rebase origin/main` at least every 30 minutes.
- **Before merging:**
  1. Rebase on `origin/main`.
  2. Run the demo with mocks and live.
  3. Update the brief (Done + a Log line that names the branch).
  4. Run `gh pr create --fill`.
- **Who merges:**
  - **Only your own dirs changed and the demo passes:** merge it yourself with `gh pr merge --squash --delete-branch`.
  - **Shared files, contracts or someone else's dir changed:** a teammate approves first.
- **If `main` breaks after a merge:** `git revert` the merge immediately, then fix it on the branch.
- **Force-push:** only `--force-with-lease`, only on your own branch.
- **After 16:00:** `fix/` branches only.

---

## 8. Messages to send (copy and paste)
**After the scaffolding push (09:40):**
> The repo is up: <url>. Clone it, copy `CLAUDE.local.md.example` → `CLAUDE.local.md` with your name and brief file, then start a **fresh** agent session in that folder. Read your brief. Your module's first draft lands around 11:00; until then, check your sponsor's access and docs.

**After the backbone + first drafts are pushed (≈11:00):**
> The first-draft pipeline is on `main`. Pull, then run `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`. Run with `USE_MOCKS=true uvicorn server.main:app --host 0.0.0.0 --port 8000`. Your module is yours now: keep the function signatures in `docs/contracts.md`. Sponsor facts are in `docs/sponsors.md`. Sync at :00 and :30.

**Whenever `CLAUDE.md` changes:**
> `CLAUDE.md` changed (<what>). Pull and **restart your agent**: it only loads that file when a session starts.

**At `e2e-green`:**
> Tagged `e2e-green`. **Branch mode is on:** work on `feat/<you>-<topic>` from `main` and merge within 90 minutes with `gh pr create --fill`. See `CLAUDE.md` → Git workflow.

---

## 9. Known environment issues (this machine: WSL + agent sandbox)
- **What the agent can't do:**
  - It can't read `.env`, and may be refused `pip install` or running project code. Don't retry a denied command: give the human the command to run.
  - A server started inside the agent's sandbox isn't reachable from the browser, so the human runs servers in their own terminal.
  - Each agent command must declare the network hosts it needs: GitHub, the sponsor APIs, docs sites.
- **Agents load `CLAUDE.md` only at session start**, so they must restart after it changes.
- **Some APIs refuse Python's default `User-Agent`** with a 403.
- **Sponsor facts observed in the practice run** (these are hints to re-verify in §4, not code to copy):
  - **Keenable:** search and fetch work keyless via `/public` paths + an `X-Keenable-Title` header. Time Machine needs a key + Early Access. SELECT is MCP-only.
  - **CREEM:** an account-free sandbox comes from `POST https://test-api.creem.io/v1/sandboxes`. Payment redirects carry a SHA-256 signature.

---

## 10. Templates (create these files; replace `<…>`)

### `CLAUDE.md`
~~~~markdown
# Team rules for all agents (<hackathon name>)

Three people build one project in about 6.5 hours (build starts 09:30, feature freeze 16:00, submit by 18:00).
Each person runs their own agent. You are one of those agents. Your job is to move **your user's** part forward
without breaking anyone else's, and to keep the team informed through the docs below.

## Who you work for
- `CLAUDE.local.md` (on this machine only, not in git) names your user and their brief file. Read it first.
- If it is missing, ask your user who they are, then copy `CLAUDE.local.md.example` to `CLAUDE.local.md` and fill it in.
- Your user's brief is `docs/team/<name>.md`. It lists the directories they own.

## Session start and after every `git pull`
1. Re-read `docs/project_brief.md`, `docs/contracts.md`, `docs/sponsors.md` and **all** files in `docs/team/`.
   The imports at the bottom load only once per session, so they go stale when teammates push.
2. Check every teammate's **Blocked** and **Requests** sections for anything aimed at your user. Tell your user about each one.
3. Tell your user in 2 or 3 lines what changed since last time.

## DO
- Work **only** inside your user's owned directories, as listed in their brief.
- Build against `docs/contracts.md`. If a teammate's part isn't ready, use the mocks listed there, never a private guess at the format.
- Make small commits with clear messages, and push at least every 30–45 minutes. Follow **Git workflow** below for where to commit.
- After each task, update your user's brief (Now / Done / Next / Blocked) **in the same commit** as the work.
- In that same commit, add one line to **Log** in your user's brief (newest first) and set **Last updated** to the same time:
  `- HH:MM <branch if any> — <what changed and why, 1 line> (files: <main paths>)`. Use the real local time (`date +%H:%M`).
- Keep `main` runnable at all times. The demo command in `README.md` must always work from a fresh clone.
- Put a new env var in `.env.example` (name only, no value) and a new dependency in `requirements.txt`. Note either one in your user's brief.
- Unfinished functions `raise NotImplementedError`. Never return mock data from real code paths: the orchestrator handles mock fallback and labels it.
- If something needs a teammate, tell your user plainly: "Tell <name>: …". Also add it to **Requests** in your user's brief.
- Prioritize the end-to-end demo path (the one input → expected output in the project brief) over polish and extra features.
- Credit open-source libraries, APIs and models you add, in the Credits section of `README.md`.

## DON'T
- Don't edit another person's brief or anything in their owned directories.
- Don't edit `docs/project_brief.md`, `docs/contracts.md` or this file unless your user owns them. Raise a Request instead.
- Don't change a contract on your own. Propose the change to your user. The contract owner updates `contracts.md` and logs it in the changelog.
- Shared files (`requirements.txt`, `.env.example`, the README Credits section) are **append-only** for everyone.
- When the owner changes `project_brief.md`, `contracts.md` or this file, they push it as a separate commit starting with `docs(shared):` and tell the team immediately. Everyone pulls, re-reads, and restarts their agent after `CLAUDE.md` changes.
- Never commit secrets, API keys or real customer data. Keys go in `.env` (gitignored). Never ask your user to paste a key into the chat. Use synthetic or consented data only.
- Don't force-push `main`, tags or anyone else's branch, don't rewrite shared history, and don't do large refactors or renames of shared code. (`--force-with-lease` on your own feature branch after a rebase is fine.)
- Don't add new features after **16:00**. After the freeze, fix bugs only.
- Don't stay stuck for more than 20 minutes. Write the problem in **Blocked** and tell your user.

## Git workflow (two phases)
Check which phase you're in: `git tag -l e2e-green`. If it prints nothing, it's phase 1.
**Phase 1: trunk, until the first green end-to-end run.**
- Commit directly to `main`. Run `git pull --rebase` before every push.
- The lead tags `e2e-green` once a fresh clone runs the demo input with real sponsor calls and no mock badge on any must-have step.

**Phase 2: feature branches, after `e2e-green`.**
- **Branch names:** start every change on a branch from the latest `main`: `feat/<name>-<topic>`, `fix/<name>-<topic>`, or `docs/contract-<topic>` (contract owner only, merged first).
- **Keep branches short:** merge within 60–90 minutes, and split anything bigger. Run `git fetch && git rebase origin/main` at least every 30 minutes.
- **Before merging:**
  1. Rebase on `origin/main`.
  2. Run the demo with `USE_MOCKS=true` and with `USE_MOCKS=false`.
  3. Update your brief, with a Log line that names the branch.
  4. Run `gh pr create --fill`.
- **Who merges:**
  - **Only your own dirs changed and the demo passes:** merge it yourself with `gh pr merge --squash --delete-branch`.
  - **Shared files, contracts or another person's dir changed:** a teammate approves first, in chat or on the PR.
- **If a merge breaks `main`:** `git revert` the merge immediately and fix it on the branch. `main` must always demo.
- **After the 16:00 freeze:** `fix/` branches only.

## Judging
<criteria from the assignment>. The demo must include a real sponsor API call.

## Shared context (auto-loaded at session start)
@docs/project_brief.md
@docs/contracts.md
@docs/sponsors.md
@docs/team/bassel.md
@docs/team/jaime.md
@docs/team/riccardo.md
~~~~

### `AGENTS.md`
~~~~markdown
# Agent instructions
Read and follow `CLAUDE.md` in this folder. It holds the team rules for every coding agent, not only Claude Code.
Then read `CLAUDE.local.md` (who you work for), `docs/project_brief.md`, `docs/contracts.md`, `docs/sponsors.md` and all of `docs/team/`.
~~~~

### `CLAUDE.local.md.example` (copy to `CLAUDE.local.md`, which is gitignored)
~~~~markdown
# This machine's user
You work for **<NAME>**. Their brief is `docs/team/<name>.md`. Update only that brief.
Their role is **<role>**. They own: `<dir1>/`, `<dir2>/`.
~~~~

### `.gitignore`
~~~~text
CLAUDE.local.md
.env
.env.*
!.env.example
.venv/
venv/
__pycache__/
*.pyc
node_modules/
dist/
build/
cache/
.DS_Store
Thumbs.db
.vscode/
.idea/
~~~~

### `.env.example`
~~~~text
# Every env var the project uses: name only, never a value. Copy to .env and fill in. Append-only.
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=
USE_MOCKS=
PUBLIC_BASE_URL=
# <SPONSOR>_API_KEY=
~~~~

### `README.md`
~~~~markdown
# <Project name>
<One sentence: who it's for and what it does.>

**Track:** <name> · **Demo video:** <link>

## Run it (fresh clone → demo)
```bash
git clone <repo-url> && cd <repo>
cp .env.example .env   # fill in the keys
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
uvicorn server.main:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000, enter **<demo input>**, and you should see **<expected output>**.
No keys? `USE_MOCKS=true uvicorn server.main:app --port 8000` runs the full flow on mock data.

## How it works
<diagram: web ──SSE──> server (orchestrator) → module A → sponsor 1 …; module B → LLM → sponsor 2 …>

## Team
- Bassel: <role> · Jaime: <role> · Riccardo: <role>

## Credits
- <sponsor API / library / model>: <what for>
~~~~

### `docs/project_brief.md`
~~~~markdown
# Project brief: <name>
> **Owner:** Riccardo. Only the owner edits this file; others raise a Request in their own brief. Last updated: <time>

## Challenge
- **Track / sponsor:** … · **Official brief, summarized:** <2–3 lines> · **Required sponsor APIs:** <name> (tool owner: <person>)

## Problem and solution
- **Problem:** <who has it, why it hurts> · **Our solution:** <2–3 lines> · **Why it's interesting:** <1 line>

## The demo path (build this first)
- **Sample input:** `<exact input>`
- **Expected output:** <numbered, concrete, checkable list>
- **Steps the judge sees:** 1. … 2. … 3. …

## Scope
- **Must have (by 12:00 e2e-green):** … · **Should have (by 16:00):** … · **Won't do:** …

## Roles and ownership
| Person | Role | Owns | Brief |
|---|---|---|---|
| Bassel | A1: … | `<dir>/` | `docs/team/bassel.md` |
| Jaime | A2: … | `<dir>/` | `docs/team/jaime.md` |
| Riccardo | B+C: server, UI, mocks, scripts, README, pitch, video, shared docs | `server/`, `web/`, `mocks/`, `scripts/`, `README.md`, `docs/` (except others' briefs) | `docs/team/riccardo.md` |
`docs/contracts.md` owner: Riccardo. Append-only shared files: `requirements.txt`, `.env.example`, README Credits.

## Architecture
<one diagram + 2 lines; which sponsor is called in which step>

## Judging fit
| Criterion | How we score |
|---|---|

## Schedule
| Time | Milestone |
|---|---|
| 09:40 | scaffolding pushed · 10:00 sponsors verified · 11:00 first-draft pipeline · ≈12:00 e2e-green → branch mode · 16:00 freeze, video · 17:30 submit · 18:00 deadline |

## Open questions
- <item> (owner: <name>, next step: …, fallback: …)

## Status
- **Done:** … · **In progress:** … · **Cut:** …

## Decisions log (newest first)
- <time>: <decision> (why)
~~~~

### `docs/contracts.md`
~~~~markdown
# Contracts (the integration source of truth)
> **Owner:** Riccardo. Only the owner edits this file. Want a change? Add a Request in your brief and tell the owner. Every part builds against this, using the mocks until the real thing exists.

**Conventions:** Python 3.11+. Module functions take and return plain JSON-serializable dicts/lists. `snake_case`, money in integer cents, ISO 8601 dates, `null` for unknown (never omit a key). Functions **raise** on failure; unfinished ones raise `NotImplementedError`.

## Services and ports
| Service | Owner | Run command | URL |
|---|---|---|---|
| API + UI (one process) | Riccardo | `uvicorn server.main:app --host 0.0.0.0 --port 8000` | `http://localhost:8000` |

## Repository layout
<tree with the owner of each dir>

## Module functions (called by `server/orchestrator.py`)
### `<dir>/` (<owner>)
```python
def <name>(<args>) -> <type>
    # what it does, which sponsor call, what it returns (type name below), time budget
```

## HTTP endpoints
- `GET /api/health` → `{ "ok": true, "use_mocks": bool }`
- `GET /api/run/stream?input=…` → SSE of `RunEvent`; steps: `<step1>` → … → `done`
- `GET /api/last-run` → last `RunResult` or `404 { "error": "no cached run" }`
- <sponsor return routes, e.g. `/api/<callback>`, with the exact params observed in §4>

## Shared data types
```ts
type RunEvent = { run_id: string; step: string; status: "started" | "done" | "error"; message: string; data: object | null; mocked: boolean; ts: string };
// + one type per step output, and RunResult
```
| Step | `data` on `done` |
|---|---|

## Environment variables
| Var | Used by | Owner |
|---|---|---|

## Mocks
- `mocks/<file>.json` per step, all for the demo input. `USE_MOCKS=true` = no network. Changing a mock's **shape** is a contract change.

## Changelog (newest first)
- <time>: <what changed>. Affects: <who>
~~~~

### `docs/team/<name>.md` (one per person)
~~~~markdown
# <Name>
> Only <Name> (or their agent) edits this file. Update it with every commit.

- **Role:** <role> · **Sponsor tool owner:** <sponsor or —>
- **Owns directories:** `<dir>/`
- **Last updated:** <time>

## Context: what my part does
- **Input:** … · **Output:** the functions in `docs/contracts.md` → `<dir>/`, matching their types exactly
- **Who calls me / who uses my output:** …
- **Mocks:** with `USE_MOCKS=true` I return `mocks/<file>.json`

## Plan per function
1. `<function>`: <sponsor endpoint (from docs/sponsors.md)> → <processing> → <output>. Fallback: …

## Definition of done
- <a concrete command or demo observation that proves it works with real calls>

## Milestones
- 11:00 first draft live · 12:00 e2e-green · 14:00 … · 16:00 freeze

## Now
- …
## Done
- …
## Log
<!-- Newest first: - HH:MM <branch if any> — <what changed and why> (files: <paths>) -->
- (none yet)
## Next
- …
## Blocked
- (none)
## Requests to others
<!-- Format: [open|done] To <name>: <what you need> (why, by when) -->
- (none)
~~~~

### `docs/sponsors.md`
~~~~markdown
# Sponsor API runbook
> **Owner:** Riccardo. Verified live at <time>. Smoke test: `python3 scripts/sponsor_check.py all`.

## Summary
| Sponsor / feature | Access (keyless / key / account / Early Access) | Verified ✓/✗ + timing | Used in step |
|---|---|---|---|

## <Sponsor>
- **Base URL, auth header, required User-Agent, rate limits, test/sandbox mode:** …
### <Feature>
```bash
curl … # a call that worked
```
- **Response shape (observed):** …
- **Gotchas:** …

## Taking over a role
1. Read their brief (plan, Now/Done/Log, Blocked). 2. Tell the team and log it. 3. Run `python3 scripts/sponsor_check.py <sponsor>`. 4. Work against `docs/contracts.md`; mock fallback keeps the demo alive.
~~~~

### `docs/pitch.md`
~~~~markdown
# Pitch, demo script and video
> **Owner:** Riccardo. Format: <pitch + live demo + Q&A lengths>. Video: <max length>.

## Pitch (<length>)
**Problem** … **Solution** … **How it works (sponsors by name)** … **Why it matters** …

## Live demo
| Time | Do | Say |
|---|---|---|

**Before stage:** fresh real run < 10 min before · `.env` live keys + `USE_MOCKS=false` · zoom 125% · test inputs on the clipboard.
**If something breaks:** don't debug on stage; say it once, press **Load last run**, continue.

## Video plan
1. Problem · 2. Real run (cut the waiting) · 3. Architecture + sponsors · 4. Closing line + team

## Likely Q&A
- …
~~~~

---

## 11. Done checklist for the lead agent (report this back)
- [ ] New repo created and pushed; teammates added; scaffolding commit is first.
- [ ] `docs/sponsors.md` + `scripts/sponsor_check.py`: every must-have sponsor feature ✓, or in Open questions with owner + fallback.
- [ ] Brief, contracts, 3 personal briefs, pitch committed (`docs(shared):`).
- [ ] First-draft pipeline: the agent's self-checks pass; Riccardo confirmed a mock run and a live run in the browser.
- [ ] Hand-off message sent; each owner has started a fresh agent session.

**Report format:** what passed (and which check proved it), what's still unverified, assumptions made, files created, keys or actions the humans still owe, and the next step for each person.
