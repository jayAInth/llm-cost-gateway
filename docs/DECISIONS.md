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

## 3. The website asks the visitor for the verdict, not a model

**Why:** Whether a reply is good enough depends on the visitor's customers and risk. A model as judge
would add cost, prefer some styles and turn an opinion into a number that looks measured. The page
does the part that is certain: it adds up costs and applies the visitor's own choice.

**Rejected:** An automatic quality score, and any claim that one good answer proves a model fits.

**Shared with the gateway:** The mechanical checks (empty, invalid JSON, missing text) exist in Python
and TypeScript. `tests/fixtures/check_cases.json` fails the tests of whichever side drifts.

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

## 9. One request for all answers, with almost nothing for the caller to choose

**Why:** Free text plus a paid model invites abuse. The route takes `task`, up to 4,000
characters, and optionally `sizes`, which can leave out one of the three fixed models. It refuses every
other field. Instruction, model names and output limit are fixed on the server. The calls run inside one counted request that streams each answer when it is ready.

**Rejected:** One request per model. Each follow-up would need a signed token to prove that the run was
counted, and a token without server-side memory can be replayed until it expires.

**Cost:** All answers must fit in the 60 seconds the host allows for a request.

## 10. Plain text instead of structured output for the comparison

**Why:** The cost estimate uses the reported token counts, and a JSON wrapper would change them. An
answer that hits the length limit is also a result worth showing ("cut off here"), while a cut-off
JSON object can only be thrown away.

**Rejected:** The JSON helper that the other parts of the shared server code use.

## 11. No price is better than a guessed price

**Why:** Prices for the same open model differ between hosts and on third-party lists. A wrong default
would silently decide the recommendation. Only prices read on the provider's own page are filled in.

**Rejected:** Average or "typical" prices, and prices from comparison sites.

## 12. The interface is a familiar kind of tool, not a designed page

**Why:** The first two versions explained the project first and looked like a poster. People who compare
models know rooms with several models side by side, a shared prompt box and a dense request log. Following
that layout means nobody has to learn the page. Costs sit in a foot of equal height, so three numbers can
be compared in one look, and every comparison lands in the results without a "save" step.

**Rejected:** A separate table that the visitor had to fill by hand. It was forgotten, and it held five
tasks. Also rejected: a recommendation before the visitor has judged anything. The price alone cannot
say whether an answer is good enough.

**Cost:** On a small laptop the answers scroll inside their columns, because numbers and prompt box stay
in view.

## 13. Time is shown only when it was measured

**Why:** The server measures each call of a live run and the page shows it under the answer. The saved
examples were recorded through an endpoint with start-up time of its own, so they say "Not recorded".

**Rejected:** Tokens per second and speed rankings. One call says little about how fast a model is.

## 14. Another model takes over when one is full

The public site runs on free plans, which allow few requests a day and a minute. The server therefore has an ordered list of models. When one is full, down, too slow or refuses a text, the next one gets the same request, and a full model is skipped until it says it has room again. If all are full for only a few seconds, the server waits. If they are full for hours, the visitor reads that today's free requests are used up, and the saved examples still work.

Rejected: a paid plan, because this is a demo without a budget; and a gateway service in between, because the rule is about 60 lines and needs no further account.
