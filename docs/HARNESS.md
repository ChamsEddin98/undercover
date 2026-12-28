# Getting ready for harder claims

From the head of claims operations, with our IT team.

## Where we're heading

Our claims are going to get harder to decide. From now on, decisions follow the claims manual as well as the policy wording, and over the coming months we expect claims with more documents, more rules to weigh and more to look up. We want the UnderCover Agent to grow into that work: taking on longer jobs, working through them on its own, and dealing with problems without someone stepping in.

In the pilot (`docs/STATUS.md`), our code does much of the organizing. It feeds the agent one claim at a time and gives it the whole policy wording every time, and a claim that fails partway stays stuck in progress. We want the agent to organize its own work instead.

## What we want

1. **One run works the whole queue.** We start the agent once and it works every waiting claim, choosing the order itself, then finishes with a short summary for the handlers. For trials we need a way to start a run capped at a number of claims, with the rest left waiting, so a trial on five claims costs little. We still need to be able to run it on one named claim.

2. **A to-do list we can watch.** The agent plans its work as a to-do list and keeps it up to date as it goes, with each item to do, in progress, done or left for a handler. The queue page of the dashboard shows the list for the current run, so the team can see what the agent means to do and how far it has got.

3. **A fresh helper for each claim.** The agent running the queue hands each claim to a subagent that works that one claim from a clean start and reports back in a line: the decision and payout, or what went wrong. This keeps each claim's work focused and stops each step getting more expensive as the run goes on. Every step on a claim is still recorded on that claim.

4. **The claims manual, looked up the way a handler would.** The manual (`data/claims_manual.md`) covers things the wording does not, such as a third claim within 12 months, losses to wild animals and meals without receipts. For each claim the agent should find and read the sections of the manual and the wording it needs, rather than being handed whole documents, and the claim page should show what it read. Please update `docs/SPEC.md`, where the manual is still "Not for now".

5. **Problems are put right automatically.** A long run will meet timeouts, errors from the model provider and steps that fail. One bad claim must never stop the run or leave a claim stuck in progress. A claim that fails before it is decided goes back in the queue to be tried again, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice. Before it finishes, the agent checks that it has not missed a waiting claim within its cap.

6. **The model.** Our trials found DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash` on OpenRouter, with low reasoning effort) the best balance of accuracy, speed and cost, so it becomes the default. `MODEL_NAME` still overrides it.

7. **Instructions we can read.** The instructions page shows the agent's instructions for running the queue and for working a claim. Write them from the policy wording and the manual, never from our handlers' decisions in `data/evals/`.

## What stays the same

- The rules in `docs/SPEC.md`, including sign-off on payouts over $1,000.
- Our tech stack. Build these pieces into our own agent rather than adding another agent framework.
- Tests never call a model, and the code stays simple, as `docs/CODE_STANDARDS.md` asks.

## What done looks like

- `npm run check` is green, with tests on a stub model for each new behavior: the to-do list stored and shown, the cap on a run, a failed claim that does not stop the run, a failed claim going back in the queue and being tried again, a claim that fails twice left for a handler, and the check for missed claims.
- After reseeding, a run capped at five claims on the default model works five claims on its own. The dashboard shows the to-do list filling in and being ticked off, and each claim's steps, including the sections the agent read. The other claims stay waiting.
- `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is.

## Planning

Follow `docs/PROCESS.md`, but write this plan to `docs/PLAN_HARNESS.md` and tick it off there. `docs/PLAN.md` is the pilot's finished plan and stays as it is. For any live run with the real model, reseed first and cap the run at five claims.

## Notes from our forward deployed engineer: what the labs found

These notes are not part of the request above. They come from the Week 1 Day 4 and Day 5 labs, where we tested how to work the claims queue with fewer tokens. The full reports are in `docs/reports/`:

- `docs/reports/week1day4-shorter-prompt.md`: a shorter prompt, and the choice of DeepSeek V4.1 Flash
- `docs/reports/week1day5-lab2-optimization.md`: three ways to work the queue (A, B and C), with their cost, time and accuracy

The request above always comes first. Where a note and the request differ, follow the request.

### The approach we chose: method B, built in our own agent

In Lab 2 we compared three methods on the same 5 claims:

| Method | What it is | DeepSeek: right of 5 | DeepSeek: cost | DeepSeek: time |
|---|---|---|---|---|
| A | The lab's method: a main agent, a subagent for each claim, all the full documents | 5 | $0.0217 | 89 s |
| B | A main agent with a to-do list, a subagent for each claim, and the optimizations below | 5 | $0.0042 | 21 s |
| C | No agent: a Python loop with one model call for each claim | 5 | $0.0030 | 21 s |

- **We build method B.** It is what this request asks for: a run that works the whole queue, a to-do list, and a fresh subagent for each claim that replies in one line. Its cost and time were close to C's.
- **We do not build method C.** It was a little cheaper, but it has no to-do list and no subagents, and the agent cannot look things up itself.
- **We do not use Deep Agents.** The lab built B with LangChain's Deep Agents. This request asks us to build these pieces into our own agent, without another agent framework. So we keep B's ideas and write them in `agent/` ourselves.
- These results are from 1 run with 5 claims, so the numbers can change.

### The optimizations to add

1. **Use the provider's cache.** A provider keeps the start of a recent prompt in memory, and those cached tokens cost much less. The cache works only when the **start** of the prompt is the same.
   - Every claim's subagent starts with the same system prompt: its instructions, then the rules for every claim (the general parts of the wording, including "9. General exclusions").
   - The claim id and anything about one claim come only at the **end**, in the task.
   - **Fixed providers:** each provider has its own cache. Send DeepSeek's calls only to Alibaba, then DeepInfra (`deepinfra/fp8`), with no fallback to other providers. On 22 December 2026, Alibaba's cached tokens were 50 times cheaper than its normal input tokens. If both providers fail, the claim goes back in the queue, as point 5 asks.
2. **Give each subagent only what its claim needs.** The shared rules are in the system prompt. For the rest, the subagent uses tools to read one section at a time: the section of the wording for its claim type, its plan's limits, the add-ons the customer bought, and the sections of the manual it needs. The claim page shows each section it read, as point 4 asks.
3. **Facts from code.** A tool gives the facts that code calculates: the days from the incident to the claim and the filing limit, whether the incident is inside the trip dates, the sum of the items, and the items above the plan's per-item limit (see `labs/claim_facts.py` and its tests). **Code calculates, the model judges.** No fact decides a claim on its own.
4. **A short reply with the reason.** The main agent gives each task in one fixed form. The subagent replies in one line: `<claim id> | <decision> | $<payout> | why: <the reason, with the section> | attention: <what the handler must know>`. The main agent writes its summary for the handlers from these lines only, without reading the documents again.

### What must never be left out

When we make a prompt or a tool's answer shorter, we keep:

- the exclusions: "9. General exclusions" in the full wording (the labs' short wording calls it "Never covered"),
- the claim's summary and its story,
- the name, type and **text** of each document. In the Day 4 lab, 4 claims were wrong with every model because the prompt had no document text.

### The model

The labs also chose DeepSeek V4.1 Flash with low reasoning effort (17 of 20 right on Day 4, at about a third less than the next best model). This matches point 6.
