# Decisions

## 1. Start small and check the answer, do not predict from the prompt

**Why:** The first plan was a prompt router. In the benchmark it cost $4.06 per 1,000 prompts,
starting small cost $1.25, and both solved all 48 tasks. The prompt says little about whether a
current small model will cope, but a cut-off or malformed answer is a fact.

**Rejected:** Keeping the router as the default because it was the original idea. It remains as an
option, since the benchmark contains no task the small model got wrong and so cannot measure what
the rules might prevent.

**Weak spot:** The check does not notice plausible wrong answers.

## 2. No learned classifier

**Why:** To learn "which prompts need a bigger model" there must be examples of both kinds. The
small model solved every development task, so there is only one class and nothing to learn. A language
model as classifier would add cost and delay to every request to beat a baseline of doing nothing.

**Rejected:** Training on made-up difficulty labels. It would learn my guesses, not model behaviour.

**When to revisit:** With a few hundred of your own prompts where the small model fails on some.

## 3. Rules are data, shared by Python and the browser

**Why:** One JSON file drives the gateway and the website, and 148 recorded decisions fail the tests
of whichever side drifts. Points are whole numbers and patterns run on lower-case text with ASCII
classes, because Python and JavaScript differ in rounding and in Unicode matching.

**Rejected:** Calling the Python service from the website. It would need a server and could go down.

## 4. Reserve the worst case, then book the real cost

**Why:** Checking the budget before a call and adding the cost afterwards lets twenty parallel
requests all pass the same check. A reservation inside one `BEGIN IMMEDIATE` transaction closes that
gap, also between processes. Money is stored in whole billionths of a dollar to avoid drift.

**Cost:** A key close to its limit is refused early, even if the call would have been cheap. Lower
`max_tokens` to reserve less. Status 402 is used and not 429, because clients retry 429.

**Rejected:** Silently switching to a cheaper model when money runs low. The caller should know.

## 5. The cache key contains everything

**Why:** The key hashes the API key id, the configured models and the full request body, including
fields this gateway has never heard of. A forgotten field can then only cause a miss, never a wrong
answer or a leak to another customer.

**Rejected:** A list of relevant fields. It is one new API parameter away from a wrong hit.

## 6. Semantic caching is opt-in twice

**Why:** Similar text is not the same question. In the test, "convert 5 miles to kilometres" and the
reverse reached a similarity of 0.997, as high as true paraphrases, so no threshold separates them. The
operator and the caller must both ask for it, and numbers, negations, directions, names and word
order must match.

**Rejected:** On by default with a threshold, which is what the first version of this project did.

## 7. SQLite and one process instead of Postgres, Redis, Prometheus and Kubernetes

**Why:** The first version shipped all four and could not answer a chat request. A gateway on one
machine needs small transactions and a log that can be queried. SQLite does both without setup.

**Rejected:** An abstraction layer for other databases. `store.py` is one file and can be replaced
when a second server is really needed.

## 8. Tests use real HTTP and break the model endpoint on purpose

**Why:** Streaming, timeouts and lost clients go wrong at the network level. The tests run the
gateway and a stand-in endpoint on real ports, inject faults such as cut streams and invalid JSON,
and use the official OpenAI client. Demo mode uses the same stand-in, so it is covered too.

**Rejected:** Mocking the model client, as the first version did. A mock streams perfectly.
