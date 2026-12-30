import { useState } from "react";
import { Choice } from "./Choice";
import { estimateTokens, route, thresholds, TIERS } from "./router";

const EXAMPLES = [
  { name: "Lookup", text: "Translate 'good morning' into Italian." },
  {
    name: "Code",
    text: "Write a Python function that merges overlapping intervals. It must not modify its input.",
  },
  {
    name: "Search",
    text: "A van carries at most 41 kg. Which parcels give the maximum total value? Parcels (kg, value): 12/24, 7/13, 11/23, 8/15, 9/16.",
  },
  {
    name: "Misjudged",
    text: "Write a sentence in which the first letters of the words spell 'gateway'. Every word needs four letters.",
  },
];

type Policy = "rules" | "small_first";

export function TryRouter() {
  const [text, setText] = useState(EXAMPLES[2]?.text ?? "");
  const [policy, setPolicy] = useState<Policy>("rules");
  const [tools, setTools] = useState(false);
  const [images, setImages] = useState(false);
  const decision = route(
    { text, input_tokens: estimateTokens(text), has_tools: tools, has_images: images },
    policy === "small_first",
  );

  return (
    <div className="try">
      <div>
        <label className="field" htmlFor="prompt">
          Your prompt
        </label>
        <textarea id="prompt" rows={6} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="examples">
          {EXAMPLES.map((example) => (
            <button type="button" key={example.name} onClick={() => setText(example.text)}>
              {example.name}
            </button>
          ))}
        </div>
        <Choice
          legend="Policy"
          name="policy"
          value={policy}
          onChange={setPolicy}
          options={[
            { value: "rules", label: "Prompt rules" },
            { value: "small_first", label: "Small first (default)" },
          ]}
        />
        <label className="check">
          <input type="checkbox" checked={tools} onChange={(e) => setTools(e.target.checked)} />
          Request offers tools
        </label>
        <label className="check">
          <input type="checkbox" checked={images} onChange={(e) => setImages(e.target.checked)} />
          Request contains an image
        </label>
      </div>
      <div aria-live="polite" className="verdict">
        <ol className="tiers">
          {TIERS.map((tier) => (
            <li key={tier} className={tier === decision.tier ? `chosen ${tier}` : ""}>
              {tier}
              {tier === decision.tier && <span className="hidden"> (chosen)</span>}
            </li>
          ))}
        </ol>
        <table>
          <caption>Why</caption>
          <tbody>
            {decision.reasons.map((reason) => (
              <tr key={reason.id}>
                <td>{reason.text}</td>
                <td className="figures">
                  {reason.points > 0 ? `+${reason.points}` : reason.points || "rule"}
                </td>
              </tr>
            ))}
            {decision.reasons.length === 0 && (
              <tr>
                <td>No rule matched, so the cheapest tier is used.</td>
                <td className="figures">0</td>
              </tr>
            )}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Points</th>
              <td className="figures">{decision.score}</td>
            </tr>
          </tfoot>
        </table>
        <p className="note">
          {policy === "rules"
            ? `Medium starts at ${thresholds.medium} points and large at ${thresholds.large}. `
            : "Points are shown for comparison only. "}
          This runs in your browser. No model is called and nothing is sent.
        </p>
      </div>
    </div>
  );
}
