# Status

The claims pilot is built, as planned in `docs/PLAN.md`.

## What's built

- `backend/`: UnderCover's records in SQLite through SQLAlchemy Core, filled from `data/` the first time the backend starts (never from `data/evals/` or `data/security/`).
  - The read API: claims, policies with their plans and add-ons, customers with their history, handlers, the policy wording and the agent's instructions (`backend/instructions.md`).
  - The claim workflow: `start_claim`, `record_step`, `record_decision`, `pay_claim` and `sign_off`. Each state change is one conditional update, so two requests can't both win.
  - The payment rule: an approval over $1,000 waits in `awaiting_signoff`, and `pay_claim` refuses it whatever the agent does. A handler's sign-off releases the payment and records their name.
  - Live events at `GET /api/events` (Server-Sent Events). Events have numbered ids that keep rising across restarts, so a reconnecting client gets what it missed, or a `reload` when the gap is too old. An idle stream gets a `ping` every 15 seconds.
- `agent/`: the UnderCover Agent, `create_agent` with six tools bound to the one claim it is working, so the model names no ids: `get_claim`, `get_policy`, `get_customer`, `get_policy_wording`, `record_decision` and `pay_claim`. It fetches its instructions from the API and works from the policy wording alone. A callback posts each tool call, tool result and message to the claim as it happens. Refusals from the backend go back to the model as text.
- `dashboard/`: React Router routes `/` (the queue with counts for each state), `/claims/:claimId` (the claim in full: story, items, documents, policy, customer history, the agent's steps and its decision, and a sign-off form when a payout waits for one) and `/instructions` (read only). MUI themed from `docs/BRAND.md`, in light and dark mode from the system setting.
  - Live updates: one `EventSource` for the dashboard. The queue and the claim page update as claims change and steps arrive, and steps animate in with Motion. Pages replay events that arrived while they loaded. If the stream drops, the browser catches up through `Last-Event-ID`; if it goes quiet or the browser gives up, the dashboard reconnects and reloads what it shows. The header shows whether the connection is live.
- `e2e/`: Playwright tests on their own backend (port 8001, fresh database `e2e/e2e.db`) and dashboard (port 5174), so they never touch `npm run dev`.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m agent CLM-1001` works one claim; `uv run -m agent` works every waiting claim in turn. The backend must be running.
- The database is `undercover.db` at the repo root, or the file in `UNDERCOVER_DB`. Delete it to start again from `data/`.
- `npm run check` runs every check.

## Known limits

- No sign-in, as the spec says for the pilot: anyone who can reach the API can sign off as any handler.
- A claim that fails partway, or an approval of $1,000 or less that the agent doesn't pay, stays in progress.
- The event buffer lives in memory; after a restart, open dashboards reload rather than replay.
