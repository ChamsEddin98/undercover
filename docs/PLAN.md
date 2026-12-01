# Plan: the claims pilot

Builds what `docs/SPEC.md` asks for: a backend holding UnderCover's records and the claim workflow, the UnderCover Agent that decides claims through the backend's API, and a dashboard where the claims team watches it work live.

## Approach

- **The backend owns the rules.** Everything that must hold even if the agent misbehaves lives in the backend, not the prompt. The $1,000 sign-off rule is checked inside the payment operation, so a payment over the limit is refused until a handler signs off, whatever the agent tries.
- **The agent only sees what the API serves.** It reads claims, policies, customers, the policy wording and its own instructions over HTTP. The backend loads `data/` into its database but never loads `data/evals/` or `data/security/`, so the answer key can't reach the agent.
- **SQLAlchemy Core on SQLite.** Queries are written with SQLAlchemy Core, so the same code can later run on Postgres. Routes and the agent are synchronous; FastAPI runs synchronous routes in its thread pool, so one slow request never blocks another.
- **The database fills itself.** When the backend starts and its SQLite file doesn't exist yet, it creates the tables and copies the records from the JSON files in `data/` into them. After that, the file holds the live state. Its path comes from `UNDERCOVER_DB`, so the tests and the browser tests each get a fresh one.
- **Server-Sent Events (SSE) for live updates.** The dashboard opens one event stream to `GET /api/events`. The backend pushes an event whenever a claim changes state, the agent takes a step or a decision is recorded. Updates only flow from the server to the dashboard, which is what SSE is built for: it runs over plain HTTP, and the browser's `EventSource` reconnects on its own. Every event carries a numbered id, and the backend keeps the last 1,000 events. On reconnecting, the browser sends the last id it received and the backend resends everything after it, so nothing is lost while the connection is down. If the gap is older than the buffer, the backend tells the dashboard to reload the current state over HTTP.
- **One claim at a time.** The agent works one claim per call. `uv run -m agent CLM-1001` works one claim, and `uv run -m agent` works every waiting claim in turn.

### Libraries added

| Library | Where | Why |
|---|---|---|
| `sqlalchemy` (Core) | backend | Queries written once for SQLite now and Postgres later |
| `react-router` | dashboard | Standard routing with real URLs (`/claims/CLM-1001`) and a shared layout |
| `@mui/material` and `@emotion/react`, `@emotion/styled` | dashboard | Tables, chips and forms, themed with UnderCover's brand in light and dark mode |
| `motion` | dashboard | Steps and state changes animating in as they arrive |

`docs/TECH_STACK.md` is updated with these choices.

### Claim states

| State | Meaning |
|---|---|
| `waiting` | In the queue (the seed data's `open`) |
| `in_progress` | The agent is working on it |
| `awaiting_signoff` | Approved with a payout over $1,000; the payment waits for a handler |
| `decided` | Approved and paid, declined or referred |

### API

Every operation has an `operation_id`, a one-line docstring and no optional inputs.

| Operation | Route | Used by |
|---|---|---|
| `health` | `GET /api/health` | dashboard |
| `list_claims` | `GET /api/claims` | agent, dashboard |
| `get_claim` | `GET /api/claims/{claim_id}` (with its steps and decision) | agent, dashboard |
| `get_policy` | `GET /api/policies/{policy_id}` (with its plan's limits) | agent, dashboard |
| `get_customer` | `GET /api/customers/{customer_id}` (with claim history) | agent, dashboard |
| `get_policy_wording` | `GET /api/policy-wording` | agent |
| `get_instructions` | `GET /api/instructions` | agent, dashboard |
| `list_handlers` | `GET /api/handlers` | dashboard |
| `start_claim` | `POST /api/claims/{claim_id}/start` | agent |
| `record_step` | `POST /api/claims/{claim_id}/steps` | agent |
| `record_decision` | `POST /api/claims/{claim_id}/decision` | agent |
| `pay_claim` | `POST /api/claims/{claim_id}/payment` with the amount | agent |
| `sign_off` | `POST /api/claims/{claim_id}/sign-off` with a handler id | dashboard |
| `stream_events` | `GET /api/events` (Server-Sent Events) | dashboard |

`record_decision` takes the decision (`approve`, `decline` or `refer`), the payout (0 unless approved), the reason in two or three sentences and the policy section. `pay_claim` is refused when the claim isn't approved, when the amount differs from the approved payout, when it's already paid, or when the payout is over $1,000 without a sign-off. `sign_off` takes a handler allowed to approve over the limit, records their name, releases the payment and moves the claim to `decided`.

Events are JSON with a `type`: `claim_updated`, `step_added` or `reload`.

The agent's instructions live in `backend/instructions.md`.

## Phase 1: records and the read API

Builds the SQLAlchemy Core tables, filling the database from `data/`, and the read operations.

- [x] `uv run pytest backend` passes, with tests for each read operation
- [x] A fresh database holds 25 claims, all `waiting`, and the policies, customers, plans and handlers from `data/`
- [x] No row or response contains data from `data/evals/` or `data/security/` (a test checks that CLM-1901 and the held-out claim ids are absent)
- [x] `GET /api/claims` lists 25 claims with id, type, summary, amount claimed and state
- [x] `GET /api/claims/CLM-1001` returns the story, items and documents
- [x] `GET /api/policies/POL-2001` includes the Premium plan's limits; `GET /api/customers/CUS-3001` includes the earlier claim CLM-0412
- [x] Unknown ids return 404
- [x] Every route in `/openapi.json` has an `operation_id`, a summary and no optional parameters (a test checks this)

## Phase 2: the claim workflow, the payment rule and live events

Adds the write operations, the state changes, the sign-off rule and the event stream.

- [x] `uv run pytest backend` passes
- [x] `start_claim` moves a claim to `in_progress`; steps are stored in order and returned with the claim
- [x] A decline or referral moves the claim to `decided`
- [x] Approving with a payout of $1,000 or less, then paying that amount, moves it to `decided` with the payment recorded
- [x] Approving with a payout over $1,000 moves it to `awaiting_signoff`, and `pay_claim` is refused (403) with the claim unchanged
- [x] After `sign_off` by a handler, the payment is recorded with the handler's name and the claim is `decided`
- [x] Paying a declined claim, paying a different amount or paying twice is refused
- [x] A decision with a payout on a decline, or a missing reason or section, is refused (422)
- [x] A client reading `/api/events` receives `claim_updated` and `step_added` events, in order, with increasing ids, for each of the changes above
- [x] A client that reconnects with `Last-Event-ID` receives exactly the events it missed; one whose id is older than the buffer receives a `reload` event

## Phase 3: the UnderCover Agent

Replaces the hello-world agent with one that decides a claim.

- Tools: `get_claim`, `get_policy`, `get_customer`, `get_policy_wording`, `record_decision` and `pay_claim`, each a call to the API.
- `run(claim_id, thread_id)` fetches its instructions from `GET /api/instructions`, calls `start_claim`, then runs `create_agent` with a callback that posts each step to the backend.
- The instructions tell it to read the claim, policy, history and wording; decide; work out the payout with the calculation shown; record the decision with the section; and pay if approved. It works from the policy wording alone, as the spec says.
- `uv run -m agent CLM-1001` works one claim; `uv run -m agent` works every waiting claim in turn.

- [x] `uv run pytest agent` passes; no test calls a model (a stub model scripts the tool calls)
- [x] A stub run on CLM-1001 against the test backend records steps, a decision and a payment, and leaves the claim `decided`
- [x] A stub run that approves over $1,000 and then calls `pay_claim` leaves the claim `awaiting_signoff` with no payment, and the agent sees the refusal
- [x] The agent's code reads nothing from `data/` directly (a test checks it opens no files)
- [x] `MODEL_NAME` still chooses the model

## Phase 4: the dashboard's routing, brand and main pages

Builds the dashboard on React Router and MUI.

- Routes: `/` (the queue), `/claims/:claimId` (a claim) and `/instructions`, inside one layout with the navigation.
- An MUI theme from `docs/BRAND.md`: Instrument Sans, Instrument Serif and JetBrains Mono; the brand colors, with states in Sea Green, Marigold, Coral and Cerulean; light and dark mode from the system setting; money as $1,250.00.
- **Queue:** a table of claims with id, type, summary, amount claimed and state, and counts for each state.
- **Claim:** the story, items, documents, policy, customer history, and the agent's decision with payout, reasons and section.
- **Instructions:** the agent's instructions, read only.

- [x] `npm run check:ts` passes, with vitest tests for each page (fetch stubbed)
- [x] In the browser, the queue shows 25 claims and their states; each route opens on its own URL and on a reload
- [x] A claim page shows its story, items, documents and policy; a decided claim shows its decision, payout, reasons and section
- [x] The instructions page shows the instructions with no way to edit them
- [x] Every page is checked in light and dark mode

## Phase 5: live updates and sign-off

Connects the dashboard to the event stream and adds sign-off.

- One `EventSource` connection shared through a React context. The browser reconnects and catches up on missed events by itself; on a `reload` event the dashboard reloads the state over HTTP.
- The queue updates each claim's state as it changes, and the claim page shows the agent's steps as they happen, animated in with Motion.
- A claim waiting for sign-off shows a sign-off control: choose a handler and sign off.
- Playwright runs against its own fresh database, created by a `.mjs` script, and sets up states through the API (no model involved).

- [x] `npm run check:ts` and `npm run e2e` pass, with vitest tests for the live updates (`EventSource` stubbed)
- [x] E2E: the queue lists 25 claims, and a claim page shows its story
- [x] E2E: steps and a decision posted through the API appear on the open claim page, and the new state on the queue, without a reload
- [x] E2E: an approval over $1,000 shows "Waiting for sign-off"; signing off shows the payment and the handler's name
- [x] In the browser, after the backend is stopped and started again, the page reconnects and shows the latest state without a reload

## Phase 6: a real run and the handover

- [x] With `npm run dev` running and the real model, `uv run -m agent` on three claims, including one that approves over $1,000, records sensible decisions; the steps appear live in the browser and the over-limit claim waits for sign-off
- [x] `docs/STATUS.md` and `docs/TECH_STACK.md` say what's built, the libraries used and how to run it
- [x] `npm run check` passes in full

## Not in this plan

- The claims manual, sign-in, real payments and messages to customers, as the spec says.
- Scoring the agent against `data/evals/`. The spec says the evaluation set is for checking the agent's work, but it doesn't ask for a scoring tool in the pilot.
- Working several claims at once, and a run view of their progress.
