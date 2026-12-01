# Status

The claims pilot is being built from `docs/PLAN.md`.

## Built so far

- `backend/`: UnderCover's records in SQLite through SQLAlchemy Core, filled from `data/` the first time the backend starts (never from `data/evals/` or `data/security/`), and the read API: claims, policies with their plans, customers, handlers, the policy wording and the agent's instructions (`backend/instructions.md`)
- `agent/`: the hello-world skeleton
- `dashboard/`: one page that shows whether the backend is up
- `e2e/`: one test of that page

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on port 5173
- The database is `undercover.db` at the repo root, or the file in `UNDERCOVER_DB`. Delete it to start again from `data/`
