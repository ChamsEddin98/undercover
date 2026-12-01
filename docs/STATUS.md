# Status

The claims pilot is being built from `docs/PLAN.md`.

## Built so far

- `backend/`: UnderCover's records in SQLite through SQLAlchemy Core, filled from `data/` the first time the backend starts (never from `data/evals/` or `data/security/`), and the read API: claims, policies with their plans, customers, handlers, the policy wording and the agent's instructions (`backend/instructions.md`)
- The claim workflow: start, steps, decisions, payment and sign-off. A payout over $1,000 waits in `awaiting_signoff`, and `pay_claim` refuses it until a handler signs off, which releases the payment
- Live events at `GET /api/events` (Server-Sent Events), with numbered ids so a reconnecting client gets what it missed
- `agent/`: the UnderCover Agent, `create_agent` with six tools that reach the backend's API only: `get_claim`, `get_policy`, `get_customer`, `get_policy_wording`, `record_decision` and `pay_claim`. The tools are bound to the one claim being worked, so the model names no ids. It fetches its instructions from the API, and a callback posts each tool call, tool result and message to the claim as it happens. Refusals from the backend go back to the model as text
- `dashboard/`: React Router routes `/` (the queue with counts for each state), `/claims/:claimId` (the claim in full: story, items, documents, policy, customer history, the agent's steps and its decision) and `/instructions` (read only), on MUI themed from `docs/BRAND.md`, in light and dark mode from the system setting
- `e2e/`: one test of that page

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on port 5173
- `uv run -m agent CLM-1001` works one claim; `uv run -m agent` works every waiting claim in turn. The backend must be running
- The database is `undercover.db` at the repo root, or the file in `UNDERCOVER_DB`. Delete it to start again from `data/`
