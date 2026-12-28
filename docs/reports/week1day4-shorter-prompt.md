# Week 1 Day 4: a shorter prompt for the claims agent

Date: 18 December 2026
Pull request: https://github.com/ed-donner/undercover/pull/274
Working notebook: `undercover/labs/week1day4.ipynb`

## Result

- The new prompt (version 2) is **17% shorter** than the lab's prompt, and **66% shorter** than the Day 2 prompt.
- DeepSeek V4.1 Flash kept its accuracy with it: 17 of 20 decisions right in all 3 runs.
- **My choice is DeepSeek V4.1 Flash.** It has the best score, together with Muse Ember 1.1, and it costs about a third less.
- **4 claims are wrong with every model**, because the prompt does not send the text of the documents. This is the best thing to improve next.

## How I made the prompt shorter

| Prompt | Average input tokens for each claim | What it sends |
|---|---|---|
| Day 2 | 2,640 | The full policy wording, and the full claim and policy record |
| Version 1 (the lab) | 1,071 | The short wording, only the sections for the claim type, and compact JSON without the IDs and the document text |
| Version 2 (mine) | 888 | Version 1, with only the limits and add-ons that the claim needs |

These numbers are estimates from a tokenizer. The real numbers from the provider are a little higher, because they include the answer format. For claim CLM-1001, OpenRouter counted 2,893 tokens for Day 2 and 1,079 for version 2.

### The 3 changes in version 2

1. **One plan column.** The Limits table has 3 columns: Economy, Premium and First. I send only the customer's plan.
2. **Only the necessary limit rows.** A trip delay claim gets 2 rows, not all 10.
3. **Only the add-ons that the customer has.** Before, the prompt sent all 3 add-ons if the customer had one.

Changes 1 and 2 save about 177 tokens for each claim. Change 3 saves about 6 on average, because only 2 of the 20 policies have add-ons.

### Example: a trip delay claim on the Premium plan

Before, the full table:

```
| Benefit | Economy | Premium | First |
|---|---|---|---|
| Cancellation and Interruption maximum | 1,500 | 5,000 | 10,000 |
| Trip Delay waiting period, hours | 12 | 6 | 3 |
| Trip Delay maximum | 300 | 800 | 1,500 |
... 7 more rows
```

After:

```
## Limits for the Premium plan

- Trip Delay waiting period, hours: 6
- Trip Delay maximum: 800
```

### What I never remove

- The "Never covered" section. The model needs it to find exclusions.
- The summary and the story of the claim.
- The name and the type of each document. The model needs them to find a missing document.

The function `check_prompt` stops the run before a paid call if one of these is missing.

## The results of the models

I ran the full notebook on 18 December 2026: 16 runs of 20 claims, so 320 answers, for $0.30. Cerebras (no API key) and Gemma (not installed) did not run.

### All the models with version 2

![Accuracy, cost and speed](results/week1day4_results.png)

| Model | Decisions right | With the payout too | Cost of 1,000 claims | Seconds a claim |
|---|---|---|---|---|
| DeepSeek V4.1 Flash | 17 | 15 | $0.76 | 8.9 |
| Muse Ember 1.1 | 17 | 15 | $1.19 | 8.1 |
| GLM 5.3 free | 16 | 14 | Free | 5.5 |
| Mistral 5 Nano | 15 | 14 | $0.20 | 4.2 |
| Hy4 Flash | 16 | 14 | $0.28 | 15.5 |
| MiMo V2.6 Pro | 16 | 14 | $0.85 | 15.4 |
| Nemotron 3 Ultra | 16 | 14 | $3.08 | 5.4 |
| Kimi K3 | 16 | 14 | $4.25 | 1.7 |
| GPT-6 Luna | 14 | 13 | $0.12 | 1.9 |
| GLM 5.3 Flash | 14 | 12 | $0.18 | 2.0 |
| Qwen 3.5 4B, local | 15 | 11 | Free | 6.5 |
| Mistral Medium 3.5 | 14 | 11 | $2.23 | 1.5 |

### The same model with both prompts

Each pair is one run: decisions right / right with the payout too.

| Model | Lab's prompt | Shorter prompt |
|---|---|---|
| DeepSeek V4.1 Flash, `low` | 17/15, 17/15, 17/15* | 17/16, 17/15, 17/16* |
| Muse Ember 1.1, `max` | 17/15 | 17/16, 17/15 |
| GPT-6 Luna, `low` | 17/15, 15/14, 15/14, 15/13 | 15/14, 14/13, 14/13 |
| Qwen 3.5 4B, on my computer | 15/7 | 14/8, 16/12, 15/11 |

\* These two runs ask for a rationale of 1-2 sentences, not 2-3.

### Versions 1, 2 and 3 on DeepSeek, with the shorter rationale

| Version | Decisions right | With the payout too | Cost of the run |
|---|---|---|---|
| 1, the lab | 17 | 15 | $0.0135 |
| 2, shorter | 17 | 16 | $0.0089 |
| 3, with facts from code | 17 | 15 | $0.0111 |

The only difference in accuracy is one claim, CLM-1014. Version 3 was not better than version 2 in this run.

## What the runs show

- **DeepSeek and Muse kept their accuracy with the shorter prompt.** Luna was a little lower, but the runs are too few to say if the prompt is the cause.
- **Four claims limit every score.** CLM-1011, CLM-1016, CLM-1023 and CLM-1025 were wrong in all 16 of my latest runs. The facts that decide them are in the text of the documents, and neither prompt sends that text: both send only each document's name and type. For CLM-1016, the hospital's summary shows the kidney stone was known before the customer bought the policy. So 16 of 20 is the practical maximum, and DeepSeek reached it in two of its three runs with the shorter prompt.
- **Fewer input tokens do not always mean a lower bill.** The cost of the same model moved a lot between runs. OpenRouter sends the calls to different providers, and output tokens also count.
- **My choice is DeepSeek V4.1 Flash.** It ties with Muse for the best score and costs about a third less. Mistral 5 Nano is one claim behind at about a quarter of DeepSeek's cost.

### The 4 claims that every model gets wrong

| Claim | Right answer | What the models say | The fact that is only in the document text |
|---|---|---|---|
| CLM-1011 | Approve $1,150 | Approve $1,500 (13 of 16 runs) | The receipt shows that the jacket and trousers are one tuxedo, so they are one item |
| CLM-1016 | Decline | Approve $6,100 (15 of 16 runs) | The doctor saw the kidney stone before the customer bought the policy |
| CLM-1023 | Refer | Approve $61 (all runs) | The airline's certificate does not give the cause of the delay |
| CLM-1025 | Refer | Approve $71 (all runs) | The airline's certificate does not give the cause of the delay |

## Other work in the notebook

- **Facts from code (version 3):** `labs/claim_facts.py` calculates dates, totals and limits in Python, and the model uses these facts to decide. It has 33 unit tests in `labs/test_claim_facts.py`. Its result with DeepSeek is above. It is not in the PR.
- **A shorter rationale:** the model writes 1-2 sentences, not 2-3. The table of versions 1, 2 and 3 uses it. It is not in the PR.
- **Prompt caching:** not now. The idea for later is one main provider and one fallback.
- **Jev and ScaleDown:** not used, because this task needs a rationale and a payout.

## The pull request

- It adds one new notebook, `community_contributions/chamseddin_bouagga/week1day4_shorter_prompt.ipynb`, and one image with the results.
- The cleaned notebook has only the prompt work and the model comparison: 17 cells, and not the 101 of the working notebook. Its outputs are cleared, as the course asks.
- It runs 5 models on OpenRouter: DeepSeek V4.1 Flash, Muse Ember 1.1, GPT-6 Luna, Mistral 5 Nano and GLM 5.3 free.
- It runs only one local model: Qwen 3.5 4B (`qwen3.5:4b`).
- The working notebook in `labs/` is not in the PR. It has all the outputs, the summary table and the charts.
- The PR notebook's code was tested with a fake model. The results come from the working notebook.

## Next steps

1. Send the text of the documents to the model, and measure again. This can fix the 4 claims, but the prompt gets longer.
2. Run the best models 3 times or more. A difference of 1 claim can be chance.
3. Compare Mistral 5 Nano with DeepSeek again, because it is much cheaper.
