import { useState } from "react";
import { Choice } from "./Choice";
import { type Prompt, results, usd } from "./data";
import { TIERS } from "./router";

type Level = "any" | Prompt["level"];
type Half = "any" | Prompt["split"];

export function Prompts() {
  const [level, setLevel] = useState<Level>("any");
  const [split, setSplit] = useState<Half>("any");
  const shown = results.prompts.filter(
    (p) => (level === "any" || p.level === level) && (split === "any" || p.split === split),
  );
  return (
    <>
      <div className="controls">
        <Choice
          legend="Expected difficulty"
          name="level"
          value={level}
          onChange={setLevel}
          options={[
            { value: "any", label: "Any" },
            { value: "easy", label: "Easy" },
            { value: "medium", label: "Medium" },
            { value: "hard", label: "Hard" },
          ]}
        />
        <Choice
          legend="Half"
          name="half"
          value={split}
          onChange={setSplit}
          options={[
            { value: "any", label: "Both" },
            { value: "dev", label: "Development" },
            { value: "test", label: "Held out" },
          ]}
        />
      </div>
      <p className="note" aria-live="polite">
        {shown.length} of {results.prompts.length} tasks. Open one to see the reasons and all three
        saved answers.
      </p>
      <div className="prompts">
        {shown.map((prompt) => (
          <PromptRow key={prompt.id} prompt={prompt} />
        ))}
      </div>
    </>
  );
}

function PromptRow({ prompt }: { prompt: Prompt }) {
  const [open, setOpen] = useState(false);
  const { decision, answers } = prompt;
  const small = prompt.strategies.with_gateway_limits.small_first_escalation;
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        <span className="id">{prompt.id}</span>
        <span className="excerpt">{prompt.prompt}</span>
        <span className={`tier ${decision.tier}`}>{decision.tier}</span>
      </summary>
      {open && (
        <div className="detail">
          <pre>{prompt.prompt}</pre>
          <p>
            <strong>Prompt rules chose {decision.tier}</strong> with {decision.score} points:{" "}
            {decision.reasons.length
              ? decision.reasons
                  .map((r) => `${r.text} (${r.points > 0 ? "+" : ""}${r.points})`)
                  .join(", ")
              : "no rule matched"}
            . Small first used {small.path.join(", then ")}
            {small.path.length > 1 && " because the first answer exceeded the output limit"}.
          </p>
          <p>
            Checked by: {prompt.check}
            {prompt.expected !== null && typeof prompt.expected !== "object" && (
              <>
                , expected <code>{String(prompt.expected)}</code>
              </>
            )}
          </p>
          <div className="answers">
            {TIERS.map((tier) => {
              const answer = answers[tier];
              const [input, output] = results.about.prices_usd_per_million[tier];
              const cost = (answer.input_tokens * input + answer.output_tokens * output) / 1e6;
              return (
                <section key={tier}>
                  <h4>
                    {tier}: {answer.passed ? "solved" : "not solved"}
                  </h4>
                  <p className="figures">
                    {answer.output_tokens.toLocaleString("en-US")} output tokens, {usd(cost)}
                  </p>
                  <pre tabIndex={0} aria-label={`Saved answer of the ${tier} model`}>
                    {answer.output}
                  </pre>
                </section>
              );
            })}
          </div>
        </div>
      )}
    </details>
  );
}
