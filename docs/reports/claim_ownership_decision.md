# Who may work a claim: the decision

Decided 29 December 2026, after the harness build (branch `chamseddin-own-path`).

**Decision: we use the lease + fencing token.** Built on 29 December 2026: see "What was built" below. The thread lock is the course's solution, and the queue with idempotent writes is kept for later, when we need to scale.

## The problem

Today the backend checks only **the state of the claim**, never **who is asking**:

```
start:    claim waiting?             → yes → in_progress
decision: in_progress + no decision? → yes → accepted
```

So two runs can end up on the same claim:

```
Run A: start CLM-1001 ──── slow ─────────────────── decision ✔ (accepted!)
Run B:        new run → release CLM-1001 → start → work ─── decision ✘ (refused)
```

Run B thinks run A is dead and releases its claim, but run A is only slow. Run A's late decision still passes the state check.

- No claim is decided twice or paid twice: the backend still blocks that.
- But the claim's steps mix two agents, run B reports a wrong failure, and both runs pay for model calls.
- It happens only when a second run starts while the first is still alive. The limit is in `docs/STATUS.md`.

What already works: `start_claim` changes `waiting` to `in_progress` in one atomic step, so when two runs try to take a claim at the same instant, only one wins.

## Solution 1: the thread lock (the course's solution)

From Week 2 Day 5 the course adds a one-run rule: a `threading.Lock` in `agent/service.py`. Week 3 Day 4 adds that a start is refused while other work is going, and that work silent for 5 minutes counts as dead.

```
Run A: start run → lock ✔ → works CLM-1001
Run B: start run → lock taken → ✘ refused, does nothing
Run A silent 5 min → seen as dead → lock freed → Run B can start
```

- **Good:** simple, and it comes with the course.
- **Weak point 1:** a `threading.Lock` works only inside one program. It works only because every start goes through one service.
- **Weak point 2:** a run that is slow for more than 5 minutes looks dead. Run B starts, and we are back to the problem above, with nothing to refuse run A's late write.
- **Weak point 3:** only one run in the whole system at a time, so it doesn't scale.

## Solution 2: the lease + fencing token (our choice)

This was the student's own idea, and the research shows it is a known best practice (the first result below). Each claim records who works it and until when:

| Column | Meaning |
|---|---|
| `lease_owner` | which run is working the claim |
| `lease_token` | a number that goes up by one each time someone takes the claim |
| `lease_expires_at` | when the lease ends if it is not renewed |

```
take claim → owner A, token 17, expires in 2 min     (one atomic step)
run A alive → renews the lease every 30 s
run B       → sees a live lease → ✘ skips the claim, works others
run A dies  → lease expires → run B takes it, token 18
run A late write with token 17 → ✘ refused by the backend
```

The key rule: **every write (step, decision, payment, release) carries the token, and the backend refuses any token but the current one.**

### Why it is a best practice

- Martin Kleppmann (author of *Designing Data-Intensive Applications*) showed that a lock with a time limit alone is **never** safe: a program can pause (a slow network, a slow model) and lose its lease without knowing. His fix is the fencing token, checked by the storage on every write.
- etcd (the database behind Kubernetes) and Hazelcast (`FencedLock`) build their locks this way, and Redis now recommends fencing tokens for long jobs.

### Why it is better than the thread lock

| | Thread lock | Lease + token |
|---|---|---|
| A slow run that looks dead | Its late write is accepted | Its late write is refused |
| Safe if the guess "it is dead" is wrong | ✘ | ✔ |
| Several runs at the same time | ✘ one at a time | ✔ one owner per claim |
| Where the check happens | in one program's memory | in the database, for everyone |
| Works across programs and machines (AWS) | only through one service | ✔ |

The thread lock tries to stop the problem before it starts, and fails silently in the rare case. The lease + token also protects the data **when the rare case happens**.

### The cost

- New columns on claims, and a token on every write route.
- The agent sends "still alive" with a small timer while it waits for the model.
- Tests: a late write refused, a live lease skipped, an expired lease taken over.

### How it fits the later lessons

- **Week 2 Day 3 (Durable):** a stopped claim is resumed, not released. With leases, "resume" means: the old lease expired, so the new run takes the claim with a new token and carries on. The data moves to Supabase (PostgreSQL), which does the same atomic conditional update.
- **Week 2 Day 4 (Swarm):** up to 25 claim agents at once. One owner per claim is exactly what a swarm needs.
- **Week 2 Day 5 and Week 3 Day 4:** the one-run rule can sit on top. The lock then stops the normal case, and the token catches the rare one.

### What was built

- `claims` has `lease_token` and `lease_expires_at`. We left out `lease_owner`: the token already names the owner, since only one worker gets each number.
- `start_claim` raises the token and gives a lease of 120 seconds (`LEASE_SECONDS`). `release` raises the token too, so the worker that held the claim is fenced off.
- `hold()` in `backend/main.py` checks the token and renews the lease in one `UPDATE`. `record_step`, `record_decision`, `pay_claim`, `release_claim` and the new `renew_lease` all call it, with the token in a `Lease-Token` header. A wrong token gets a 409; a missing one gets a 422.
- A new run releases only undecided claims whose lease ran out, from any run, so a live worker keeps its claim, and a crashed one doesn't leave its claim stuck in progress.
- In the agent, `Lease` (in `agent/main.py`) takes the claim, adds the token to every write, and renews the lease every 30 seconds (`RENEW_SECONDS`) in a thread while the claim agent works. The model never sees the token.
- Tests: a late worker refused on every write, a live lease left alone by a new run, the renewal thread, a lease taken over while the model thinks, and a renewal that can't reach the backend.

## Solution 3: queue + timeout + idempotent writes (for later, when we scale)

```
worker: claim the next free job in one step (SKIP LOCKED) → only one worker wins
worker dies → timeout passes → the job is free again
the job runs twice anyway → the payment has a unique key → the second one does nothing
```

- **PostgreSQL / Supabase:** `SELECT ... FOR UPDATE SKIP LOCKED`. Many workers take jobs from one table, and each skips rows another worker holds. No extra service is needed.
- **AWS SQS:** the "visibility timeout" hides a job while a worker has it. AWS says it is **not a lock**: a job can run twice, so every write must be idempotent (doing it twice gives the same result as once).
- **Good:** the standard design for many workers, and it scales the best.
- **Cost:** every write must be safe to repeat, and an extra service if we use SQS.
- **When we may need it:** if UnderCover grows past what one dispatcher can handle, or when the work moves to Supabase and AWS in Week 2 Day 3 and Week 3. It works together with the lease + token: the queue hands out work, and the token protects the writes.

Tools like **Temporal** do all of this for you: only one running workflow per ID, such as the claim ID. LangGraph's thread for each claim, from Week 2 Day 3, is a lighter version of the same idea.

## Comparison

| | Prevents double work | Prevents a stale write | Scales to many workers | Effort |
|---|---|---|---|---|
| Today | ✘ | ✘ | ✘ | none |
| 1. Thread lock | ✔ except a slow run | ✘ | ✘ | small (comes with the course) |
| **2. Lease + token (chosen)** | ✔ | ✔ | ✔ | medium |
| 3. Queue + timeout + idempotent writes | mostly (a job can repeat) | ✔ through idempotent writes | ✔✔ | medium to large |

What every source agrees on:

1. Take work in one atomic step. We already do.
2. A lock or a timeout alone is never enough, because a slow worker can come back late.
3. So protect the final write: with a token, or with a write that is safe to repeat. For money, both: one decision, one payment. `pay_claim` already refuses a second payment.

## Sources

- [Martin Kleppmann: How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)
- [etcd lock example (fencing tokens)](https://pkg.go.dev/go.etcd.io/etcd/v3@v3.5.5/contrib/lock)
- [Hazelcast: Long live distributed locks](https://hazelcast.com/blog/long-live-distributed-locks/)
- [HackerNoon: Distributed leases with heartbeats and fencing tokens](https://hackernoon.com/building-distributed-leases-with-consensus-heartbeats-and-fencing-tokens)
- [Prisma: Postgres already has SKIP LOCKED](https://www.prisma.io/blog/you-dont-need-a-job-queue-postgres-already-has-skip-locked)
- [Encore: Postgres job queue with SKIP LOCKED](https://encore.dev/articles/postgres-job-queue-skip-locked)
- [DBOS: Postgres queues actually scale](https://dbos.dev/blog/making-postgres-queues-scale)
- [DEV: claim/unclaim workers with stale recovery](https://dev.to/romiteld/the-queue-was-a-table-how-i-built-claimunclaim-workers-with-skip-locked-stale-recovery-and-1ojm)
- [AWS SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)
- [AWS Builder: Retries are not free, idempotency](https://builder.aws.com/content/3Ji328z9wRwnaTnEpUXB7UZEKG7/retries-are-not-free-idempotency-in-event-driven-systems)
- [Temporal: Workflow ID and Run ID](https://docs.temporal.io/workflow-execution/workflowid-runid)
- [Temporal: Why idempotent activities don't make the workflow idempotent](https://temporal.io/blog/idempotent-workflows-temporal)
