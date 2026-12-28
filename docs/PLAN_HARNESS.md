# Plan: the agent's harness

Builds what `docs/HARNESS.md` asks for. One run works the whole queue, the team can watch its to-do list, a fresh subagent works each claim, and the agent looks up the claims manual and the wording itself. It also fixes its own problems and uses DeepSeek V4.1 Flash. The notes at the end of `docs/HARNESS.md` add the optimizations from our labs (method B, the cache, facts from code and the one-line reply), and this plan uses them.

## Approach

### Two agents, both built with `create_agent`

- **The queue agent** runs the queue. It gets the list of waiting claims, writes its to-do list, gives each claim to a subagent, keeps the list up to date and ends with a short summary for the handlers.
- **The claim agent** is the subagent. The queue agent's `work_claim` tool starts a new one for each claim, so each claim starts from a clean context. It reads the claim, looks up what it needs, decides, pays if allowed and replies in one line.
- **Why two agents:** each tool call sends the whole conversation again. With one agent for the whole queue, every claim would make the next one more expensive. With a subagent for each claim, the cost of a claim stays the same however long the run is. This is method B from our Lab 2 (`docs/reports/week1day5-lab2-optimization.md`).
- **No new framework.** The lab built method B with Deep Agents. The brief says not to add another agent framework, so we build it with what we already use: LangChain's `create_agent`, our own tools and LangChain's built-in middleware.

### The harness: tools, middleware and instructions

| Part | Queue agent | Claim agent |
|---|---|---|
| Tools | `list_waiting_claims`, `write_todos`, `work_claim`, `finish_run` | `get_claim`, `get_policy`, `get_customer`, `get_claim_facts`, `list_sections`, `read_section`, `record_decision`, `pay_claim` |
| Middleware | Model retries, a limit on model calls, and **the check for missed claims** before it can finish | Model retries, tool retries, a limit on model calls |
| Instructions | `backend/instructions/queue.md` | `backend/instructions/claim.md`, then the shared rules |

- **Middleware** is code that runs around each model call or tool call. LangChain 1.4 has `ModelRetryMiddleware`, `ToolRetryMiddleware` and `ModelCallLimitMiddleware`, and an `after_agent` hook. We use these and write no retry loops ourselves.
- **The check for missed claims** is an `after_agent` hook. When the queue agent wants to finish, code checks for claims within the cap that it has not worked yet. If there are any, the hook sends the agent back with a message that names them. It does this at most 3 times.

### The cap and one named claim

- `uv run -m agent --cap 5` works at most 5 claims, and the rest stay waiting. `uv run -m agent` works the whole queue. `uv run -m agent CLM-1005` works one claim with the claim agent alone.
- **Code holds the cap, not the model.** `work_claim` refuses a sixth new claim. A retry of the same claim does not count as a new claim.

### Fixing problems by itself

| Problem | What happens |
|---|---|
| A timeout or an error from the model provider | `ModelRetryMiddleware` tries again, 2 times, with a pause that gets longer each time |
| A failed call to the backend | `ToolRetryMiddleware` tries again, 2 times |
| A claim agent that keeps going around in circles | `ModelCallLimitMiddleware` stops it after 20 model calls, and this counts as a failure |
| A claim that fails before it is decided | `work_claim` catches the error and calls the new `release_claim`. The claim goes back to `waiting`, and the error is recorded as a step on the claim |
| A claim that fails a second time | `release_claim` moves it to the new state `needs_handler`, "Left for a handler" |
| A claim that fails after an approval of $1,000 or less, before it is paid | `work_claim` pays the recorded payout. This also fixes a known limit in `docs/STATUS.md` |
| The run itself stops halfway, for example after Ctrl+C | The next `start_run` closes the old run and releases its claims that are in progress and not decided. This counts as one failure for each claim |

**No claim is decided or paid twice.** The backend already makes sure: a decision needs a claim `in_progress` with no decision, and a claim is paid once. `release_claim` refuses a claim that has a decision. Only one run works at a time.

### The to-do list

- The queue agent writes the list with `write_todos`. Each item has a text, a claim id and a status: `todo`, `in_progress`, `done` or `left_for_handler`. The backend stores it on the run and sends a `run_updated` event.
- `work_claim` also updates its own claim's item, to in progress when it starts and to done or left for a handler when it ends. So the list stays true even when the model forgets to update it.
- The queue page shows the current run: its to-do list, how many items are done, and the summary when the run ends.

### Looking things up like a handler (point 4 and our optimizations 1 to 3)

- **The shared rules, cached.** Every claim agent starts with the same system prompt: `claim.md`, then the wording sections that every claim needs. These are the opening, `1. Your plan`, `9. General exclusions`, `10. How we work out your payment`, `11. How to claim` and `12. Definitions`. The claim id comes only in the user message, at the end. So the start of the prompt never changes, and the provider can read it from its cache.
- **The rest, one section at a time.** `list_sections` gives the numbered sections of the wording and of the manual. `read_section("wording", 5)` or `read_section("manual", 9)` returns one section. Each read is a step on the claim, and the claim page lists the sections the agent read.
- **Facts from code.** `get_claim_facts` calls a new backend operation. It calculates the days from the incident to the claim and whether that is within 90 days, whether the incident falls inside the trip dates (or, for a cancellation, the days from purchase to incident and from incident to departure), the sum of the items, the items above the plan's per-item limit, and the number of the customer's claims in the last 12 months (manual section 9). **Code calculates, the model judges:** the answer says that no fact decides the claim. It is a port of `labs/claim_facts.py`, but it takes the per-item limit from the plan's record and does not hard-code it.
- **Document text.** `get_claim` already returns each document's name, type and text. The instructions tell the agent to read every document in full (manual section 4, step 7). In our Day 4 lab, 4 claims were wrong because the model never saw this text.
- **Why the backend serves the sections:** the agent reads nothing from `data/` itself (a pilot test checks this). The backend already serves the wording, so it also serves the manual and the facts.

### The one-line reply (optimization 4)

- The queue agent gives each task in one fixed form, through `work_claim(claim_id)`.
- The claim agent ends with one line: `<claim id> | <decision> | $<payout> | why: <the reason, with the section> | attention: <what the handler must know>`. On a failure, `work_claim` returns `<claim id> | failed: <error> | back in the queue` or `| left for a handler`.
- The queue agent writes its summary from these lines only.

### The model and the cache

- The default becomes `deepseek/deepseek-v4.1-flash` with low reasoning effort. `MODEL_NAME` still overrides it.
- With the default model only, the calls go to Alibaba, then DeepInfra (`deepinfra/fp8`), with `allow_fallbacks: false`, through OpenRouter's `provider` setting. Each provider has its own cache, so this keeps the calls on the same cache. With `MODEL_NAME` set, OpenRouter chooses the provider, because these providers may not serve that model. If both providers fail, the retries and then `release_claim` handle it.

### Working claims at the same time

The queue agent may call `work_claim` for several claims in one turn, and LangGraph runs these calls at the same time. We set `max_concurrency` to 3, so at most 3 claims are worked at the same time. In Lab 2 this kept method B as fast as method C. The backend's conditional updates already keep claims safe when requests come together.

### New API operations

| Operation | Route | Used by |
|---|---|---|
| `list_sections` | `GET /api/documents` (the numbered sections of the wording and the manual) | agent |
| `read_section` | `GET /api/documents/{document}/sections/{number}` | agent |
| `get_claim_facts` | `GET /api/claims/{claim_id}/facts` | agent |
| `release_claim` | `POST /api/claims/{claim_id}/release` with the error | agent |
| `start_run` | `POST /api/runs` with the cap | agent |
| `update_todos` | `PUT /api/runs/{run_id}/todos` with the items | agent |
| `finish_run` | `POST /api/runs/{run_id}/finish` with the summary | agent |
| `get_current_run` | `GET /api/runs/current` (the latest run, or 404 if none) | dashboard |

- `get_instructions` returns both sets of instructions: `{"queue": ..., "claim": ...}`.
- A step can also be of the kind `error`.
- New event: `run_updated`.
- The new state `needs_handler` is added to the claim states. The claims table gets an `attempts` column.

### Instructions

`queue.md` and `claim.md` are written from the policy wording and the manual, never from `data/evals/`. We do not open `data/evals/` at all. `claim.md` keeps the pilot's rules and adds what the manual adds. These are refer on a third claim in 12 months, wild animals, meals without receipts at $35 a day, documents required for each benefit, and when to refer to Special Investigations. It says where to look these up, but does not copy whole sections.

### Libraries

None added. Middleware comes with `langchain`, which we already use.

## Phase 1: the backend for runs and failures

Adds the run, its to-do list, the release of a failed claim and the new state.

- `runs` table: id, cap, started and finished times, to-do list (JSON), summary and state (`running`, `finished` or `stopped`).
- `start_run`, `update_todos`, `finish_run`, `get_current_run`, and the `run_updated` event.
- `release_claim`, the `attempts` column, the `needs_handler` state, and the `error` kind of step.

- [x] `uv run pytest backend` passes, with tests for each new operation
- [x] `start_run` with a cap of 5 returns a run that is `running`. `get_current_run` returns it, and `update_todos` stores the items in order and publishes `run_updated`
- [x] A to-do item with an unknown status is refused (422)
- [x] `finish_run` stores the summary and marks the run `finished`
- [x] `start_run` while a run is `running` marks the old run `stopped`. Its in-progress claims with no decision go back to `waiting` (or to `needs_handler` on their second failure)
- [x] `release_claim` on an in-progress claim with no decision moves it to `waiting` with `attempts` = 1. A second release moves it to `needs_handler`. Each release records an `error` step
- [x] `release_claim` on a claim with a decision is refused (409), and the claim does not change
- [x] `uv run -m backend.reset` clears the runs and the attempts
- [x] The test for `operation_id`, summary and no optional inputs still passes for every new route

## Phase 2: looking things up, and the instructions

Adds the sections, the facts and the two sets of instructions. Updates `docs/SPEC.md`.

- [x] `uv run pytest backend` passes
- [x] `GET /api/documents` lists the 12 sections of the wording and the 14 sections of the manual, each with its number and title
- [x] `GET /api/documents/manual/sections/9` returns "9. Repeat claims" in full. An unknown document or section returns 404
- [x] `GET /api/claims/{claim_id}/facts` returns the right facts for a baggage claim (items above the per-item limit), a trip cancellation (days before departure) and a customer with earlier claims (claims in the last 12 months). Tests use the claim records, never `data/evals/`
- [x] Each fact answer carries the note that the facts do not decide the claim
- [x] `GET /api/instructions` returns `queue` and `claim`. `claim` names `read_section`, `get_claim_facts` and the one-line reply
- [x] `docs/SPEC.md` no longer has the manual under "Not for now", and it says decisions follow the wording and the manual

## Phase 3: the claim agent

Rebuilds the claim agent from the pilot's agent: new tools, the cached system prompt, the new model, middleware and the one-line reply.

- [x] `uv run pytest agent` passes. No test calls a model
- [x] The default model is `deepseek/deepseek-v4.1-flash` with low effort, and its calls ask for Alibaba, then DeepInfra, with no fallback. With `MODEL_NAME` set, there is no provider setting (a test checks both)
- [x] The system prompt is the same text for two different claims, and it does not contain either claim id (a test checks this)
- [x] A stub run on CLM-1001 reads two sections and the facts, then decides and pays. These steps are recorded on the claim, and the run returns the one-line reply
- [x] A stub model that raises an error on every call: the retries run, then the run raises. A stub that never stops calling tools is stopped by the call limit
- [x] The agent still reads nothing from `data/` directly (the pilot's test)
- [x] `uv run -m agent CLM-1005` still works one claim

## Phase 4: the queue agent

Adds the queue agent, the cap, the to-do list, the failure handling and the check for missed claims.

- [x] `uv run pytest agent` passes, with stub models for the queue agent and the claim agent, and tests for these:
- [x] **The to-do list stored:** a stub run writes its to-do list, and the backend's run has it. Each claim's item ends `done`
- [x] **The cap:** with a cap of 2 on a queue of 25, two claims are decided, `work_claim` refuses a third, and 23 stay `waiting`
- [x] **A failed claim does not stop the run:** the claim agent fails on one claim, and the next claims are still decided
- [x] **A failed claim goes back in the queue and is tried again:** the claim fails once and is `waiting` with 1 attempt, then the queue agent works it again and it is `decided`
- [x] **A claim that fails twice is left for a handler:** it ends `needs_handler`, and its to-do item is `left_for_handler`
- [x] **The check for missed claims:** a stub queue agent that tries to finish early is sent back with the missed claim ids, and it then works them. The run ends `finished` with a summary
- [x] An approval of $1,000 or less where the claim agent fails before paying is paid by `work_claim`, once
- [x] `uv run -m agent --cap 5`, `uv run -m agent` and `uv run -m agent CLM-1005` all start the right kind of run

## Phase 5: the dashboard

Shows the run and its to-do list, the sections read, the new state, error steps and both sets of instructions.

- **Queue page:** a panel for the current run, with its cap, its to-do list and each item's status (to do, in progress, done, left for a handler), the count done, and the summary when it ends. It updates live from `run_updated`. The summary is shown as plain text, not Markdown, because it comes from the model.
- **Claim page:** "Sections read", a list of each section the agent read, from its `read_section` steps. Error steps get their own color (Raspberry). The state "Left for a handler" is shown, with its count on the queue.
- **Instructions page:** two parts, "Running the queue" and "Working a claim".

- [x] `npm run check:ts` passes, with vitest tests for the run panel, its live updates, the sections read and the new state
- [x] E2E: a run, to-do list and status changes posted through the API appear on the open queue page without a reload
- [x] E2E: a claim with `read_section` steps shows them under "Sections read"
- [x] E2E: a claim released twice shows "Left for a handler" on the queue and on its page
- [x] In the browser, the queue page, a claim page and the instructions page are checked in light and dark mode

## Phase 6: a real run and the handover

- [ ] After `uv run -m backend.reset`, with `npm run dev` running, `uv run -m agent --cap 5` on the default model works 5 claims on its own. The other 20 stay waiting
- [ ] In the browser, the to-do list fills in and is ticked off as the run goes. Each of the 5 claims shows its steps, including the sections it read
- [ ] The run ends with a summary, and the OpenRouter usage shows cached tokens for the claim agents' calls
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is
- [ ] `npm run check` passes in full

## Not in this plan

- Scoring the agent against `data/evals/`. The brief does not ask for it, and we do not open that folder.
- Counting the tokens and the cost of each run in the dashboard. It would help us compare with the labs, but the brief does not ask for it.
- Durable state for the agent (Week 2) and sign-in.
- The safer Markdown fix (not loading images from model text) from the security review. The new summary avoids the problem because it is plain text, but the fix itself is a separate change.
