import { Calculator } from "./Calculator";
import { Comparison } from "./Comparison";
import { percent, results, semantic, usd } from "./data";
import { Prompts } from "./Prompts";
import { TryRouter } from "./TryRouter";

const REPO = "https://github.com/jayAInth/llm-cost-gateway";
const { about } = results;
const limited = results.views.with_gateway_limits.all;
const gap = limited.router_escalation.versus_small_first;
const semanticRows = semantic.table.filter((row) => row.split === "test" && row.threshold >= 0.9);

export function App() {
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="page">
        <nav aria-label="Sections">
          <strong>LLM cost gateway</strong>
          <a href="#compare">Results</a>
          <a href="#calculator">Calculator</a>
          <a href="#try">Try the rules</a>
          <a href="#prompts">All tasks</a>
          <a href={REPO}>Source</a>
        </nav>
        <h1>Guessing the right model from the prompt lost to simply starting small.</h1>
        <p className="lead">
          The gateway can choose a model tier in two ways: score the prompt with rules, or start
          with the cheapest model and move up when its answer is unusable. On {about.tasks} tasks
          with checkable answers and the gateway's output limits, both solved everything. Starting
          small cost an estimated{" "}
          {usd(limited.small_first_escalation.usd_per_1000)} per 1,000 prompts, the prompt rules{" "}
          {usd(limited.router_escalation.usd_per_1000)} and always using the large model{" "}
          {usd(limited.always_large.usd_per_1000)}.
        </p>
      </header>
      <main id="main" className="page">
        <section id="compare">
          <h2>Quality and cost</h2>
          <Comparison />
          <p className="prose">
            Task by task, the prompt rules cost {usd(gap.usd_per_1000)} more per 1,000 prompts than
            starting small (95% interval {usd(gap.ci95[0])} to {usd(gap.ci95[1])}).
          </p>
          <h3>How far this goes</h3>
          <ul className="prose">
            <li>
              The tasks were too easy to separate the models. All {about.requests} answers were
              correct, so the test cannot show where a small model starts to fail.
            </li>
            <li>
              With 48 solved out of 48, the true success rate can still be as low as{" "}
              {percent(limited.always_large.pass_rate_ci95[0])}.
            </li>
            <li>
              Escalation only notices answers that are visibly unusable: empty, cut off, broken JSON
              or missing required text. It does not notice a wrong answer that looks fine.
            </li>
            <li>
              The same person wrote the tasks and the rules, which favours the rules. They lost
              anyway.
            </li>
          </ul>
        </section>

        <section id="calculator">
          <h2>What it would cost at your volume</h2>
          <Calculator />
        </section>

        <section id="try">
          <h2>Try the prompt rules</h2>
          <TryRouter />
        </section>

        <section id="prompts">
          <h2>Every task, decision and answer</h2>
          <Prompts />
        </section>

        <section id="cache">
          <h2>Why the semantic cache is off by default</h2>
          <p className="prose">
            A semantic cache reuses an answer for a similar question. Similar is not the same:
            “tenants” and “landlords” look alike to an embedding model. The table counts hits on 10
            pairs that share an answer and 10 look-alike pairs that do not. The pairs are difficult
            on purpose, so this is not an error rate for real traffic. The gateway uses 0.97 with
            the wording check, a value chosen after seeing this table.
          </p>
          <div className="scroll">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Similarity needed</th>
                  <th scope="col">Extra wording check</th>
                  <th scope="col">Useful hits</th>
                  <th scope="col">Wrong hits</th>
                </tr>
              </thead>
              <tbody>
                {semanticRows.map((row) => (
                  <tr key={`${row.threshold}${row.detail_check}`}>
                    <td>{row.threshold.toFixed(2)}</td>
                    <td>{row.detail_check ? "yes" : "no"}</td>
                    <td>
                      {row.useful_hits} of {row.same_pairs}
                    </td>
                    <td>
                      {row.wrong_hits} of {row.different_pairs}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
      <footer className="page">
        <p>
          Measured on {about.dates.join(", ")} with {Object.values(about.models).join(", ")}, one
          answer per task and model, {about.requests} requests in total. Costs are estimates: output
          tokens as reported, input tokens counted as four characters each, times the{" "}
          <a href={about.price_source}>list prices of {about.price_date}</a>. All tasks are
          synthetic.
        </p>
        <p>
          This page shows saved results and calculates in your browser. It does not call a model.{" "}
          <a href={`${REPO}/blob/main/README.md`}>How to reproduce it</a>
        </p>
      </footer>
    </>
  );
}
