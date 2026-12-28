# Tech stack

- `backend/`: FastAPI and SQLite, with queries in SQLAlchemy Core. Live updates go to the dashboard as Server-Sent Events, with FastAPI's built-in `EventSourceResponse`. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: LangChain's `create_agent` on OpenRouter, for two agents: the queue agent, which runs the queue, and the claim agent, a fresh one for each claim, whose entry point takes a claim id and a thread id. No other agent framework: the harness is our own tools and LangChain's built-in middleware (`ModelRetryMiddleware`, `ToolRetryMiddleware`, `ModelCallLimitMiddleware` and an `after_agent` hook). The agents reach claims, documents and their instructions only through the backend's API. They use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, sent through OpenRouter's `provider` setting to Alibaba then DeepInfra with no fallback, so the calls stay on one provider's cache; or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`, with OpenRouter choosing the provider.
- `dashboard/`: React, Vite and TypeScript, with React Router (data routers), MUI themed from `docs/BRAND.md`, Motion for animation, and react-markdown (with remark-gfm) to show Markdown as formatted text.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
