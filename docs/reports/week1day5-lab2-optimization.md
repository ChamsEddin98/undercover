# Week 1 Day 5 Lab 2: fewer tokens for the subagents

Date: 22 December 2026
Pull request: https://github.com/ed-donner/undercover/pull/286
Working notebook: `undercover/labs/week1day5_lab2.ipynb`, Part 5
Results chart: `results/week1day5_lab2_results.png`

## Result

- I compared three methods to work the same queue of 5 claims, with two models: DeepSeek V4.1 Flash and GPT-6 Luna Pro.
- **The optimized methods (B and C) are much cheaper and faster than the lab's method (A), and they are as accurate.** With DeepSeek, method B costs 5 times less than A and is 4 times faster.
- **Between B and C, C won this run:** it was the cheapest with both models, and it was as fast as B or faster. B and C were equally accurate.
- **My choice is B, the optimized method with subagents.** With DeepSeek, its cost is close to C's ($0.0042 against $0.0030) and its total time is the same (21 s). It also keeps the agent's features: the main agent plans with a to-do list, each subagent has a clean context, and the work runs in parallel.
- This was **1 run with 5 claims**, so the numbers can change. The next step is `runs=3`.

![Results](results/week1day5_lab2_results.png)

## The problem

In Lab 2, a main agent gives each claim to a `claim-handler` subagent. Each subagent starts with an empty context, so each one:

1. reads the same big files again: the full policy wording and the full claims manual,
2. sends its whole conversation again at every step (each tool call is a new model call),
3. does the arithmetic itself (dates, totals, limits), where a model can make mistakes,
4. replies to the main agent in free text, so the main agent may read the files again to write the handover note.

So most of the tokens are the same text, sent many times.

## The four suggestions

I chose these from published advice by Anthropic, LangChain, OpenAI and others (sources at the end).

### 1. Use the cache (KV cache), and keep the start of the prompt the same

- **What it is:** a provider keeps in memory the start of a prompt that it saw recently. When the next call starts with the same text, the provider reads it from memory. These tokens are the **cached tokens**. They cost much less and they are faster.
- **The rule:** the cache works only for the same **start** of the prompt. If one word changes near the start, everything after it is new again.
- **What I did:**
  - Every subagent gets the same system prompt: the instructions, then the rules for every claim (`SHARED_RULES`: the general parts of the wording, sections 9 to 12 with "General exclusions", the whole claims manual and `company.json`). This is about 3,300 words, and it is the same for every claim.
  - The claim id comes only in the task description, at the **end**.
  - **Fixed providers:** each provider has its own cache, so a call to a different provider has no cache. I send the calls only to a short list of providers, in a fixed order, with `allow_fallbacks: False`.
- **Why these providers:** the cache discount is very different between providers. On 22 December 2026, for DeepSeek V4.1 Flash, Alibaba charged $0.0018 per million cached tokens against $0.09 without the cache (50 times less), but Relace charged $0.0285 against $0.03 (almost no discount). So DeepSeek uses Alibaba, then DeepInfra. Luna Pro uses OpenAI, then Azure (both 10 times less).

### 2. Give each subagent only what its claim needs

- **What I did:** before the run, code writes one file for each claim: `packs/<claim id>.md`. The subagent reads this one file only. It has:
  - the claim, **with the text of each document** (the Day 4 report showed that 4 claims were wrong with every model because the prompt had no document text),
  - the policy record,
  - the customer's earlier claims (without the name and contact details: the decision does not need them),
  - the limits for the customer's plan only,
  - the section of the wording for this claim type only,
  - only the add-ons that the customer bought,
  - the facts from code (suggestion 3).
- A pack is about 650 words, against the full wording and manual in method A.
- **Safety check:** `check_pack` stops the run **before any paid call** if a pack loses the claim's summary, its story, or the name, type or text of a document. The shared rules always keep "General exclusions". (These are my rules for shorter prompts: never remove them.)

### 3. Facts from code

- **What I did:** the pack includes the facts that `claim_facts.py` calculates: the days from the incident to the claim and the filing limit, whether the incident is in the trip dates, the sum of the items, and the items above the plan's per-item limit.
- **The rule:** code calculates, the model judges. No fact decides the claim. Where the wording needs judgment (for example, which electronics Electronics Plus covers), the code gives the numbers and the model decides.

### 4. A short reply that says why

- **What I did:** the main agent writes each task in one fixed form: "Decide the claim, and reply with one line: decision, payout, why and attention. Claim: <claim id>".
- The subagent replies with one line: `<claim id> | <decision> | $<payout> | why: <the rationale> | attention: <the attention note>`.
- **Why "why":** the rationale is 1 or 2 sentences with the section of the wording or the manual. The handler sees the reason, not only the decision.
- **Why "attention":** one sentence on what the handler must know: a likely complaint, a document to request, or a sign-off.
- The main agent writes `handover.md` from these lines only, without reading the files again.

## The three methods

| Method | What it does | Suggestions used |
|---|---|---|
| **A. The lab's method, with subagents** | As in Parts 2 and 3 of the lab: the lab's instructions, the full claims desk (all claims, policies and customers, the full wording and manual), a subagent for each claim, and OpenRouter's normal choice of provider | None |
| **B. Optimized, with subagents** | The same Deep Agents setup (main agent, to-do list, a subagent for each claim), but with the packs, the shared rules, the fixed providers and the one-line reply | 1, 2, 3 and 4 |
| **C. Optimized, without subagents** | No agent. A Python loop makes one model call for each claim (the shared rules as the system prompt, the pack as the user message), with structured output. Then one more call writes the handover note | 1, 2, 3 and 4 |

## What each part of the code does

All of it is in Part 5 of the notebook. Part 5 needs the cells above it (the claims, `load`, the lab's instructions, and `is_right` from Part 4).

### Cell 1: the packs (`opt5packs`)

| Name | What it does |
|---|---|
| `WORDING`, `MANUAL`, `COMPANY`, `POLICIES`, `CUSTOMERS` | Read the data files once |
| `split_sections` | Cuts the wording into its numbered sections (`## 1.`, `## 2.` ...) |
| `BENEFIT_SECTION` | For each claim type, the section of the wording that covers it (for example, baggage → section 5) |
| `LIMIT_ROWS`, `PLAN_COLUMNS` | Which rows of the Limits table each claim type needs, and which column each plan uses |
| `ADD_ON_NAMES` | The names of the three add-ons |
| `SHARED_RULES` | The rules for every claim: the opening of the wording, sections 9 to 12, the whole manual and the company's limits. The same text for every claim, so it can be cached |
| `make_limits` | The limits table with only the customer's plan and the rows for this claim type |
| `make_add_ons` | The text of only the add-ons that the customer bought |
| `make_pack` | Builds the pack for one claim (see suggestion 2) |
| `check_pack` | Stops the run if a pack loses the summary, the story or a document |

### Cell 2: the methods (`opt5methods`)

| Name | What it does |
|---|---|
| `OPT_INSTRUCTIONS` | Method B's main agent: do not read the packs, give each claim to the subagent with the fixed task, write the handover from the replies |
| `DECISION_RULES` | Approve, decline or refer, and what the rationale and the attention note must say |
| `OPT_HANDLER_INSTRUCTIONS` | Method B's subagent: read the pack once, write `decisions/<claim id>.json`, reply with one line. The shared rules are at the end of this prompt, and they are the same for every claim |
| `LOOP_INSTRUCTIONS` | Method C's system prompt: the decision rules and the shared rules |
| `HANDOVER_INSTRUCTIONS` | Method C's last call: write the handover note from the decision lines |
| `PackDecision` | The answer form for method C: rationale, decision, payout, attention |
| `make_llm` | The model on OpenRouter. With `providers`, only those providers in that order, with no fallback, so the calls reach the same cache |
| `new_usage`, `add_usage` | Count the model calls, the input, cached and output tokens, and the cost that OpenRouter gives |
| `CallTimer` | Measures the time of **each** model call, the subagents' calls too (it starts a clock when a call starts and stops it when the response comes back) |
| `work_queue` | Runs a Deep Agents agent on the queue and counts its calls (methods A and B) |
| `run_lab` | Method A: builds the full desk and runs the lab's agent |
| `write_packs` | Writes and checks the pack of each claim (methods B and C) |
| `run_optimized` | Method B |
| `run_no_subagents` | Method C |
| `METHODS` | The three methods and the folder of each one |
| `score` | Checks the decision files with the lab's test (`is_right`). A missing file counts as wrong |
| `for_model` | Gets the setting for one model, when `effort` or `providers` is a value for each model |
| `compare_methods` | The main function. It takes one model or a list, the effort, the providers and the number of runs. For each model and run, it runs A, B and C and returns the table. If a method fails, it prints the error and goes on |
| `summarize_comparison` | One row for each model and method: the averages over the runs and the total cost |

### Cell 3: the run (`opt5run`)

```python
MODELS = ["deepseek/deepseek-v4.1-flash", "openai/gpt-6-luna-pro"]
EFFORT = {"deepseek/deepseek-v4.1-flash": "low", "openai/gpt-6-luna-pro": "low"}
PROVIDERS = {"deepseek/deepseek-v4.1-flash": ["alibaba", "deepinfra/fp8"], "openai/gpt-6-luna-pro": ["openai", "azure"]}

comparison = compare_methods(MODELS, effort=EFFORT, providers=PROVIDERS, runs=1)
display(comparison)
summarize_comparison(comparison)
```

Each model and method keeps its decisions and its `handover.md` in its own folder: `lab2_compare_desk/<model>/<method>/`.

## What the columns mean

| Column | Meaning |
|---|---|
| `right, with the payout (of 5)` | The decision is right **and** the payout is right |
| `decisions right` | Only the decision (approve, decline or refer) is right |
| `seconds a call` | The average time for one model call to return its response |
| `slowest call (s)` | The longest model call |
| `seconds in all` | The time to work the whole queue. **This is the time the handler waits** |
| `cost ($)` | The cost of the run, from OpenRouter |
| `model calls` | How many times the model was called |
| `input tokens`, `output tokens` | The tokens sent to the model and the tokens it wrote |
| `cached tokens` | The input tokens read from the provider's cache, at a lower price |
| `cached (%)` | `cached tokens ÷ input tokens × 100`. 87% means 87 of each 100 input tokens came from the cache |

## The results

One run of each method, 22 December 2026, the 5 claims of the lab: CLM-1007, CLM-1015, CLM-1017, CLM-1020 and CLM-1021.

| Model | Method | Right with payout | Decisions right | Seconds a call | Slowest call (s) | Seconds in all | Cost ($) | Model calls | Input tokens | Cached tokens | Output tokens | Cached (%) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | A | 5 | 5 | 3.6 | 24.2 | 89 | 0.0217 | 34 | 383,888 | 283,136 | 21,261 | 74 |
| DeepSeek V4.1 Flash | B | 5 | 5 | 1.8 | 3.5 | 21 | 0.0042 | 25 | 176,211 | 153,536 | 5,366 | 87 |
| DeepSeek V4.1 Flash | C | 5 | 5 | 3.5 | 5.0 | 21 | 0.0030 | 6 | 28,066 | 16,896 | 3,438 | 60 |
| GPT-6 Luna Pro | A | 4 | 5 | 3.6 | 6.3 | 77 | 0.0217 | 45 | 749,174 | 668,508 | 12,560 | 89 |
| GPT-6 Luna Pro | B | 5 | 5 | 4.2 | 7.6 | 57 | 0.0149 | 33 | 584,220 | 541,050 | 10,198 | 93 |
| GPT-6 Luna Pro | C | 5 | 5 | 4.4 | 7.4 | 27 | 0.0053 | 6 | 96,841 | 67,709 | 2,956 | 70 |

## What the results show

### 1. The optimization works: B and C are much better than A

| | A → B | A → C |
|---|---|---|
| DeepSeek cost | $0.0217 → $0.0042 (**5 times less**) | $0.0217 → $0.0030 (**7 times less**) |
| DeepSeek time | 89 s → 21 s (**4 times faster**) | 89 s → 21 s (**4 times faster**) |
| Luna Pro cost | $0.0217 → $0.0149 (31% less) | $0.0217 → $0.0053 (**4 times less**) |
| Luna Pro time | 77 s → 57 s | 77 s → 27 s (**almost 3 times faster**) |

### 2. The packs and the facts help accuracy

- All 30 decisions were right.
- The one wrong payout was **Luna Pro with method A**, on CLM-1021 (stolen electronics). It paid $1,053, but the right payout is $825. It applied the Electronics Plus limit to the headphones and the game console, but Electronics Plus does not cover them.
- With B and C, Luna Pro paid $825, and it wrote in the attention note: "Electronics Plus does not cover headphones or game consoles". The pack gave it the add-on text and the per-item limit from code, so it did not need to search the full wording.

### 3. A high "cached (%)" does not mean a low cost

Method A has a high cached % (74% to 89%), but it is still the most expensive, because it sends so many tokens. The tokens without the cache are the ones you pay the full price for:

| DeepSeek | Input | Cached | **Without the cache (full price)** |
|---|---|---|---|
| A | 383,888 | 283,136 | **100,752** |
| B | 176,211 | 153,536 | **22,675** |
| C | 28,066 | 16,896 | **11,170** |

Method B has the highest cached % (87% and 93%): this shows that suggestion 1 works. All subagents start with the same prompt, so most of their input comes from the cache.

### 4. B or C?

- **Cost:** C is cheaper with both models: 30% less with DeepSeek, almost 3 times less with Luna Pro. C makes only 6 calls (5 claims + 1 handover). B makes 25 to 33, because each subagent uses tools: it reads the pack, writes the decision file, and replies; the main agent also writes its to-do list and the handover file.
- **Time:** B's calls are shorter (1.8 s a call against 3.5 s with DeepSeek), but there are more of them. B's subagents run **in parallel**, so the total time is the same as C with DeepSeek (21 s). With Luna Pro, B took 57 s and C 27 s.
- **"Seconds a call" is not the time the handler waits.** "Seconds in all" is.
- **Accuracy:** the same: 5 of 5 with both.

### My decision

**I choose B, the optimized method with subagents.** With DeepSeek, the model I use, B costs about the same as C and takes the same time. B also keeps what an agent gives:

- the main agent plans and tracks the work with a to-do list,
- each subagent has its own clean context, so one claim does not fill the context of the next one,
- the subagents run in parallel, so a longer queue does not take much longer.

C is the best choice when the task is always the same and simple: it is the cheapest, and it is easy to test. With Luna Pro, C is the better choice: B costs almost 3 times more.

## Limits of this test

- **1 run, 5 claims.** Models are not the same each time, so the next step is `runs=3`, and then more claims.
- C runs the claims **one after the other**. If it ran them in parallel, it would probably be faster than B too.
- The prices and the providers' cache discounts are from 22 December 2026. They change.

## Sources

- Anthropic, [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- Anthropic, [How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- LangChain, [Context management for Deep Agents](https://blog.langchain.com/context-management-for-deepagents)
- Manus, [Context engineering for AI agents](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)
- Cognition, [Don't Build Multi-Agents](https://cognition.ai/blog/dont-build-multi-agents)
- OpenRouter, [Prompt caching](https://openrouter.ai/docs/guides/features/prompt-caching)

## The pull request

The PR adds, in `community_contributions/chamseddin_bouagga/`:

- `week1day5_lab2_optimization.ipynb`: Lab 2 with Part 5 and a results section, outputs cleared
- `claim_facts.py`: the facts from code, which Part 5 imports
- `week1day5_lab2_results.png`: the chart above

## Next steps

1. Run with `runs=3` to see if the numbers stay the same.
2. Run C with the claims in parallel, and compare the time with B.
3. Try more claims, for example the 20 claims of Day 4.
