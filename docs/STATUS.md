# Status

The claims pilot is built, as planned in `docs/PLAN.md`, and the agent's harness, as planned in `docs/PLAN_HARNESS.md`: one run works the queue with a to-do list, a fresh claim agent for each claim, the claims manual looked up section by section, and failures put right by themselves.

## What's built

- `backend/`: UnderCover's records in SQLite through SQLAlchemy Core, filled from `data/` the first time the backend starts (never from `data/evals/` or `data/security/`).
  - The read API: claims, policies with their plans and add-ons, customers with their history, handlers, the policy wording and the agent's two sets of instructions (`backend/instructions/queue.md` and `claim.md`).
  - Looking things up: `list_sections` and `read_section` serve the numbered sections of the policy wording and the claims manual. `get_claim_facts` gives what code calculates for a claim (days to filing, trip dates, item totals, items over the per-item limit, the customer's claims in 12 months, the pre-existing look-back), with a note that the facts don't decide it.
  - The claim workflow: `start_claim`, `record_step`, `record_decision`, `pay_claim` and `sign_off`. Each state change is one conditional update, so two requests can't both win.
  - The payment rule: an approval over $1,000 waits in `awaiting_signoff`, and `pay_claim` refuses it whatever the agent does. A handler's sign-off releases the payment and records their name.
  - Runs of the queue: `start_run` with a cap, `update_todos` (the run's to-do list), `finish_run` with a summary and `get_current_run`, with `run_updated` events. A new run stops one left running and releases the undecided claims whose lease ran out.
  - Failures: `release_claim` puts an undecided claim back in the queue and records an `error` step; on its second failure the claim is `needs_handler`, left for a handler.
  - Leases: taking a claim with `start_claim` gives it a new `lease_token` and a lease of 120 seconds. Every write about the claim (`record_step`, `record_decision`, `pay_claim`, `release_claim` and `renew_lease`) must send the current token in a `Lease-Token` header, or it is refused with a 409; each such write also renews the lease. Releasing a claim raises the token too, so a worker that was slow, taken over or released can never write about the claim again. A new run releases only claims whose lease ran out, never one a live worker holds. The decision and its reasons are in `docs/reports/claim_ownership_decision.md`.
  - Live events at `GET /api/events` (Server-Sent Events). Events have numbered ids that keep rising across restarts, so a reconnecting client gets what it missed, or a `reload` when the gap is too old. An idle stream gets a `ping` every 15 seconds.
- `agent/`: the UnderCover Agent.
  - The claim agent (`agent/main.py`): `create_agent` with eight tools bound to the one claim it is working, so the model names no ids: `get_claim`, `get_policy`, `get_customer`, `get_claim_facts`, `list_sections`, `read_section`, `record_decision` and `pay_claim`. Its system prompt is the claim instructions and the wording's general sections (1, 9, 10, 11 and 12), the same text for every claim so the provider can cache it; the claim id comes only in the user message. It reads the other sections of the wording and the manual one at a time, and ends with a one-line reply. A callback posts each tool call, tool result and message to the claim as it happens. Refusals from the backend go back to the model as text.
  - The queue agent (`agent/queue_agent.py`): `create_agent` with `list_waiting_claims`, `write_todos`, `work_claim` and `finish_run`. It plans the run as a to-do list stored on the run, gives each claim to a fresh claim agent (up to 3 at the same time), and finishes the run. Code holds the cap and writes the summary from the claims' records: the counts, the total paid and each claim that needs a handler. The claim agents' own replies never reach the queue agent: `work_claim` returns a line built from the claim's record (such as `CLM-1001 | decided | decline | $0.00`), so text inside one claim can't steer the run. `work_claim` keeps the claim's to-do item up to date (the model can't change the status of a claim it worked), works a claim only if this run started it and holds its lease, puts a claim that fails before its decision back in the queue (left for a handler on its second failure), and pays an approval within the limit that went unpaid. An `after_agent` middleware sends the agent back, up to 3 times, when claims within the cap are still waiting or it has not finished the run.
  - Middleware retries a failing model or tool call twice, and stops a claim agent after 20 model calls.
  - Failures are logged in full, with secrets hidden, to `logs/agent.log` (kept on this computer, rotated at about 1 MB, not in git) when the agent runs from the command line. The claim's error step and the queue agent get only a short note: the error's type, its HTTP status if any, and a ref to the log line, such as `ConnectionError (ref 3f2a9c1b in logs/agent.log)`. Until UnderCover has monitoring, the log is where the details live; see `docs/reports/agent_security_fixes.md`.
  - A `Lease` holds the claim's token: the claim agent's writes and its steps carry it, the model never sees it, and a thread renews the lease every 30 seconds while the agent works. A worker that has lost its lease stops at its next write, and `work_claim` reports that another worker holds the claim.
  - The model is `deepseek/deepseek-v4.1-flash` with low reasoning effort, sent to Alibaba then DeepInfra with no fallback, or the model in `MODEL_NAME`.
- `dashboard/`: React Router routes `/` (the queue with counts for each state, including "Left for a handler", and a panel for the latest run: its to-do list with each item's status, its progress, and the summary as plain text when it ends), `/claims/:claimId` (the claim in full: story, items, documents, policy, customer history, the sections of the wording and the manual the agent read, the agent's steps with failures in Raspberry, its decision, and a sign-off form when a payout waits for one) and `/instructions` (both sets of instructions, read only). MUI themed from `docs/BRAND.md`, in light and dark mode from the system setting. The instructions show as formatted Markdown. Each of the agent's steps is a card that folds, coloured by kind (the agent's words, a tool call, a result, a refusal), with JSON shown as a coloured tree whose objects fold.
  - Live updates: one `EventSource` for the dashboard. The queue and the claim page update as claims change, steps arrive and the run's to-do list changes, and steps animate in with Motion. Pages replay events that arrived while they loaded. If the stream drops, the browser catches up through `Last-Event-ID`; if it goes quiet or the browser gives up, the dashboard reconnects and reloads what it shows. The header shows whether the connection is live.
- `e2e/`: Playwright tests on their own backend (port 8001, fresh database `e2e/e2e.db`) and dashboard (port 5174), so they never touch `npm run dev`.

## Running it

Run each command from the repo root.

| To | Run | Notes |
|---|---|---|
| Start the backend and the dashboard together | `npm run dev` | Backend on http://127.0.0.1:8000, dashboard on http://localhost:5173. Stop both with Ctrl+C |
| Start only the backend | `npm run dev:backend` | Port 8000; reloads when `backend/` changes |
| Start only the dashboard | `npm run dev:dashboard` | Port 5173; it needs the backend for its data |
| Work a trial run of the queue | `uv run -m agent --cap 5` | In a second terminal, with the backend running. Works at most 5 claims; the rest stay waiting. Watch the to-do list on the queue page |
| Work every waiting claim | `uv run -m agent` | The queue agent works the whole queue. Each run calls the model in `MODEL_NAME` (default `deepseek/deepseek-v4.1-flash`); `openrouter/free` costs nothing |
| Work one claim | `uv run -m agent CLM-1005` | The claim agent alone. Open the claim's page to watch its steps arrive |
| Put every claim back in the queue | `uv run -m backend.reset` | Refills the database from `data/`, so decisions, steps and payments are gone. Works while the backend runs; reload the dashboard afterwards |
| Run every check | `npm run check` | Python, TypeScript and the end-to-end tests |

The database is `undercover.db` at the repo root, or the file in `UNDERCOVER_DB`. Deleting it also starts again from `data/`, the next time the backend starts. A database from before the harness or the leases lacks their tables and columns: run `uv run -m backend.reset` once.

## Known limits

- No sign-in, as the spec says for the pilot: anyone who can reach the API can sign off as any handler.
- One run of the queue at a time: a new run stops one left running. A named claim worked with `uv run -m agent CLM-1005` while a run goes is not part of that run.
- Runs and their to-do lists live in SQLite with the claims, but the agents keep no state of their own: a run that stops halfway is not resumed, and its undecided claims whose lease ran out go back in the queue when the next run starts.
- The lease token is not a password: anyone who can reach the API can read it from the claim. It stops a stale worker of ours, not an attacker; sign-in comes later.
- The event buffer lives in memory; after a restart, open dashboards reload rather than replay.
