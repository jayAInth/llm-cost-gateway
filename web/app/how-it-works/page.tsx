import type { Metadata } from "next";
import Link from "next/link";
import { Doc } from "@/components/doc";
import benchmark from "@/data/benchmark.json";
import { usd } from "@/lib/decide";
import { longDate } from "@/lib/examples";
import { REPO } from "@/lib/site";

export const metadata: Metadata = { title: "How it works", description: "What the comparison does, how cost is estimated, the benchmark in which starting small won, and how to run the gateway yourself." };

const { about, strategies } = benchmark;
const first = strategies.small_first_escalation;
const guess = strategies.router_escalation;
const gap = strategies.router_escalation.versus_small_first;

export default function Page() {
  return (
    <Doc
      title="How it works"
      contents={[
        ["comparison", "What the comparison does"],
        ["cost", "How the cost is estimated"],
        ["benchmark", "Our benchmark"],
        ["own-systems", "Use it in your own systems"],
      ]}
    >
        <section id="comparison">
          <h2>What the comparison does</h2>
          <ol>
            <li>Your text goes once to each of the models in the columns, all with the same short instruction from us: finish this one task in plain text, under 200 words.</li>
            <li>Each answer appears as soon as it is there. One comparison counts as one, although it asks two or three models.</li>
            <li>You decide which answers are good enough. The page only does the sums: it recommends the cheapest answer you accepted and compares it with the large model.</li>
          </ol>
          <p>
            We do not let another model grade the answers. Whether a reply suits your customers is your call, and one automatic score would look more certain than it is. The optional check tests only facts that code can test: a required
            text, valid JSON, a maximum length.
          </p>
          <p>
            <strong>What it cannot tell you:</strong> one answer is one sample, and the same model can answer differently next time. Try several real tasks, include difficult ones, and check samples again after a switch. An answer can also
            look good and be wrong.
          </p>
        </section>

        <section id="cost">
          <h2>How the cost is estimated</h2>
          <p>
            Models are priced by tokens, which are pieces of words. Providers publish one price for input tokens (what the model reads) and a higher one for output tokens (what it writes). The page multiplies both prices by the token counts
            that the AI service reports for your answer. Many models first write hidden notes to themselves. These are part of the output count, so a small model that thinks for long can cost more than you expect.
          </p>
          <p>
            It is an estimate. Discounts, minimum fees, taxes and currency are not included, and longer or shorter tasks change it. List prices are filled in only where we read them on the provider's own price page. Otherwise the page says
            "Price not set" and asks you.
          </p>
          <p>
            The time under an answer runs from our request to the complete answer, once. It says little about how fast a model is in general, and the saved examples have none.
          </p>
          <p>
            In the saved examples, the input is counted from the text at 4 characters per token, because the endpoint used for them adds about 600 tokens of its own to every request. The output is as reported.
          </p>
        </section>

        <section id="benchmark">
          <h2>Our benchmark: starting small won</h2>
          <p>
            On {longDate(about.dates[0]!)} we gave {about.tasks} made-up tasks with answers that code can check to three models: {about.models.small}, {about.models.medium} and {about.models.large}. This was done with the Python gateway, not
            with this web page. Then we compared ways to choose a model.
          </p>
          <p>
            Starting small and checking the answer solved {first.passed} of {first.tasks} for an estimated {usd(first.usd_per_1000)} per 1,000 requests. Guessing the right size from the text, the clever idea, solved {guess.passed} of{" "}
            {guess.tasks} for {usd(guess.usd_per_1000)}, so it lost by {usd(gap.usd_per_1000)}. <Link href="/results?view=benchmark">See all strategies in Results</Link>
          </p>
          <h3>What this does not show</h3>
          <ul>
            <li>The tasks were too easy: all {about.requests} answers were correct. The test cannot say where the small model starts to fail.</li>
            <li>"Always small" misses one task only because the gateway's default length limit would have cut that answer off.</li>
            <li>A check cannot notice a wrong answer that looks normal.</li>
            <li>The same person wrote the tasks and the rules. The tasks are not your tasks.</li>
          </ul>
          <p>
            <a href={`${REPO}/tree/main/bench`}>All tasks, answers and scripts</a>
          </p>
        </section>

        <section id="own-systems">
          <h2>Use it in your own systems</h2>
          <p>
            The gateway is a small open-source server in Python. Your software talks to it instead of to the model provider. It starts with the small model, moves up when an answer is unusable, keeps every key inside a monthly budget and
            records why it chose a model. It works with any endpoint that follows the OpenAI format.
          </p>
          <h3>Try it without a key</h3>
          <pre tabIndex={0} aria-label="Commands to try it">
            <code>{`git clone ${REPO}
cd llm-cost-gateway
uv sync
uv run llm-gateway serve --demo`}</code>
          </pre>
          <h3>With real models</h3>
          <pre tabIndex={0} aria-label="Commands for real models">
            <code>{`export LLM_BASE_URL=https://api.example.com/v1
export LLM_API_KEY=...
export LLM_MODEL_SMALL=... LLM_MODEL_MEDIUM=... LLM_MODEL_LARGE=...

uv run llm-gateway keys create my-app --monthly-budget-usd 5
uv run llm-gateway serve`}</code>
          </pre>
          <h3>In your code, change only the address</h3>
          <pre tabIndex={0} aria-label="Python example">
            <code>{`client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="gw_...")
client.chat.completions.create(
    model="auto",  # or "small", "medium", "large"
    messages=[{"role": "user", "content": "..."}],
)`}</code>
          </pre>
          <p>
            Budgets need the prices of your models, which you set in a config file. It runs on one machine with one database file. <a href={`${REPO}#readme`}>Full instructions and limits</a>
          </p>
        </section>
    </Doc>
  );
}
