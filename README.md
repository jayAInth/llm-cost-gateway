# LLM cost gateway

Find out whether a cheaper AI model is good enough for your task, then use the gateway to run it
that way in your own systems.

**[Open the app](https://llm-cost-gateway.amplify.app)**: paste one typical task, compare the answers
and prices of a small, a medium and a large model, and see what the cheaper one would save. No login.

![Three columns with an answer, its cost a month and a verdict each. The small model is recommended.](docs/screens/desktop-result.png)

This repository holds two things:

- **the web app** in [`web/`](web/) for the decision (see [Web app](#web-app)),
- **the gateway**, a Python server for developers. It answers each prompt with the cheapest model
  that is good enough, keeps every API key inside a budget and records why it chose a model.

## Gateway quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 if necessary.

```bash
uv sync
uv run llm-gateway serve --demo
```

Demo mode needs no key and calls no model. Answers are placeholders that start with `[demo]`, but
routing, budgets, cache, streaming and the decision log are the real code. In a second terminal:

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer demo-key" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "What is the capital of Peru?"}]}'

curl http://127.0.0.1:8000/v1/gateway/decisions -H "Authorization: Bearer demo-key"
```

### With real models

```bash
export LLM_BASE_URL=https://api.example.com/v1   # any OpenAI-compatible endpoint
export LLM_API_KEY=...
export LLM_MODEL_SMALL=... LLM_MODEL_MEDIUM=... LLM_MODEL_LARGE=...

uv run llm-gateway keys create my-app --monthly-budget-usd 5
uv run llm-gateway serve
```

`LLM_MODEL` sets one model for all tiers. Prices, timeouts and output limits are in
[`default_config.toml`](src/llm_gateway/default_config.toml). Copy it, set the prices of your
models (budgets depend on them) and start with `--config my-gateway.toml`. Tiers can use different
providers.

Existing OpenAI clients only need a new base URL:

```python
client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="gw_...")
client.chat.completions.create(
    model="auto",  # or "small", "medium", "large" to pin a tier
    messages=[{"role": "user", "content": "..."}],
    extra_body={"gateway": {"min_tier": "medium", "must_include": ["ANSWER:"]}},  # optional
)
```

### With Docker

```bash
docker build -t llm-gateway .
docker run -p 127.0.0.1:8000:8000 llm-gateway serve --demo --host 0.0.0.0
```

For live mode, pass the `LLM_*` variables with `-e` and mount a volume on `/data` for the database.

## How it works

```mermaid
flowchart LR
    A[Request] --> B[Check key] --> C[Choose tier<br/>and note why] --> D{In cache?}
    D -- yes --> Z[Answer]
    D -- no --> E[Reserve the<br/>worst-case cost] --> F[Call the model]
    F -- error or timeout --> G[Next tier]
    F --> H{Usable?}
    H -- no --> G
    G --> E
    H -- yes --> I[Book the real cost,<br/>log the decision] --> Z
```

- **Choosing.** The default policy, `small_first`, starts at the small tier. The other one,
  `rules`, scores the prompt text with [weighted rules](src/llm_gateway/router_rules.json).
  Requests with tools, images or very long input start higher under both.
- **Escalation.** An answer is unusable if it is empty, cut off by the gateway's own limit, broken
  JSON when JSON was asked for, a malformed tool call or missing a required text. Refusals are not
  escalated. Timeouts, rate limits and server errors move on to another tier as well.
- **Budgets.** Before each call the gateway reserves the most it could cost, in one SQLite
  transaction, so parallel requests cannot overspend together. Without enough budget the answer is
  status 402 and no model is called.
- **Cache.** The key covers the API key, the configured models and the whole request body. Answers
  are never shared between API keys.
- **Streaming and tools** pass through. A stream can change tiers only before its first event.
- **Records.** `GET /v1/gateway/decisions` shows reasons, attempts, tokens and cost without the
  prompt text. `POST /v1/gateway/route` explains a choice without calling a model. Traces use the
  OpenTelemetry GenAI names once `OTEL_EXPORTER_OTLP_ENDPOINT` is set.

## Measured results

48 synthetic tasks with answers that code can check (exact values, JSON, SQL results, unit tests),
each sent once to three models on 2026-12-30: `claude-haiku-5-5` (small), `claude-sonnet-5-6`
(medium) and `claude-opus-5-6` (large), through an OpenAI-compatible endpoint. 144 requests.

| Strategy | Solved (95% interval) | Estimated cost per 1,000 prompts (95% interval) |
|---|---|---|
| **Small first, then check (default)** | 48 of 48 (92.6-100%) | $1.25 ($0.29-3.05) |
| Always small | 47 of 48 (89.1-99.6%) | $0.48 ($0.29-0.71) |
| Always medium | 48 of 48 (92.6-100%) | $3.74 ($2.34-5.69) |
| Prompt rules, then check | 48 of 48 (92.6-100%) | $4.06 ($2.10-6.42) |
| Always large | 48 of 48 (92.6-100%) | $7.05 ($4.89-9.58) |
| Oracle (hindsight) | 48 of 48 (92.6-100%) | $1.17 ($0.29-2.80) |

**The prompt router lost.** It cost $2.80 more per 1,000 prompts than starting small (95% interval
$1.35-4.48) and more than always using the medium model, with the same quality. On the 24 held-out
tasks the gap was $3.36 ($1.11-6.36). That is why it is not the default.

What this does not show:

- **The tasks were too easy.** Every one of the 144 answers was correct. The test cannot say where
  the small model starts to fail, only that it did not fail here.
- The table applies the gateway's default output limits to the saved answers afterwards. That
  affects one task: the small model used 22,270 tokens for it, above its limit of 8,000. Without
  limits, always small and small first are the same: 48 of 48 for $0.63.
- Escalation cannot see a wrong answer that looks normal. If your small model makes such mistakes,
  use `rules`, `min_tier` or a pinned tier, and measure it.
- Tasks and rules have the same author, which should favour the rules.
- Costs are estimates: reported output tokens, and input tokens counted as 4 characters each because
  the endpoint adds about 600 tokens of its own, times the
  [list prices](https://platform.claude.com/docs/en/about-claude/pricing) of 2026-12-30.

```bash
uv run python bench/analyse.py                       # recompute from saved answers, no key needed
rm bench/results/raw.jsonl && uv run python bench/run.py   # ask the models again (144 requests)
```

The benchmark runs model-written Python in a separate process with a time limit. That is not a
sandbox, so use a container for models you do not trust. To test your own workload, replace the
tasks in [`bench/tasks.py`](bench/tasks.py).

### Semantic cache

It is off, and I would leave it off. Embeddings rate "before surgery" and "after surgery" as almost
the same question. On 20 difficult hand-written pairs that were not used to build the check, a
similarity of 0.95 plus a check for changed numbers, negations and names gave 6 of 10 useful hits and
1 of 10 wrong ones. At 0.97 it was 4 useful and 0 wrong, and that is the setting, chosen after seeing
these numbers. Reproduce with `uv run --extra semantic python bench/semantic.py` (downloads an
open embedding model). To use it, set `semantic = true` and send `"gateway": {"cache": "semantic"}`.

## Web app

One task in, two or three answers side by side. The visitor marks which are good enough. The page
recommends the cheapest accepted one and works out the monthly saving. Every comparison appears under
Results, in tables to sort, filter, copy or download as CSV, next to the saved examples and the benchmark. An optional check (required text, valid JSON, maximum length) runs in code. No model
grades another model.

It is a Next.js app and needs Node 24 and any OpenAI-compatible endpoint with three different models:

```bash
cd web && npm ci
cp .env.example .env.local     # fill in the endpoint, the key and the three models
npm run dev
```

Without these settings the app still runs and offers the saved examples.

- **It is not a chat proxy.** The server fixes the instruction, the models and the length limits. The page
  can send a task and leave out one model, nothing else. One comparison is two or three calls and counts once: 10 per visitor and 150 in
  total per day by default. If the counter cannot be reached, live comparisons stop.
- **Nothing is stored on the server.** Text, answers and results stay in the browser tab.
- **Prices** come from [`web/data/prices.json`](web/data/prices.json), with source and date. A model
  without an official price there shows "Price not set" and asks for one.
- **Saved examples** all come from `claude-haiku-5-5`, `claude-sonnet-5-6` and `claude-opus-5-6` on
  2026-12-30, one answer each. Three are answers from the benchmark below. Three were recorded once,
  without selection, through this app and an OpenAI-compatible endpoint. Their input is counted from the
  text at 4 characters per token, as in the benchmark, because that endpoint adds about 600 tokens of its own.
  Output is as reported. They show how the page works, not which model is better. To record your own, remove
  one from `web/data/recorded.json` and run `node scripts/record-examples.mjs http://localhost:3000` in `web/`.

**Hosting on AWS Amplify:** app root `web`, install `npm ci`, build `npm run build`, framework
Next.js with server code (no static output folder). Set the variables of
[`web/.env.example`](web/.env.example) for the server and create the DynamoDB table for the limits.

**Limits:** one answer is one sample. An answer is capped at 3,000 output tokens including hidden
reasoning, so a model that thinks for long may show no answer (`LLM_EXTRA_BODY` can turn that down). A
comparison ends after 54 seconds. A repeated run can give other answers and other costs.

## Gateway limits

- One machine, one SQLite file. Several processes can share it, several servers cannot.
- Budgets use the prices in your config and ignore provider cache discounts and price steps for long
  prompts. A call that fails or times out is booked as free, although a provider may still charge it.
- If the provider reports more input tokens than estimated, the last call can slightly exceed a
  budget.
- There is no rate limiting and no user interface for keys.
- Streaming and tool calls are tested against the local stand-in in `demo.py`, not a real provider.

## Development

```bash
uv run ruff check . && uv run mypy && uv run pytest
cd web && npm run lint && npm run typecheck && npm test
npm run build && npx playwright install chromium && npm run test:e2e   # uses a local stand-in, no key
```

The main choices and what was rejected are in [docs/DECISIONS.md](docs/DECISIONS.md).

[MIT licence](LICENSE)
