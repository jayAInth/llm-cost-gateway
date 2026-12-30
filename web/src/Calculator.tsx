import { useState } from "react";
import { monthlyCost, results, STRATEGIES, usd } from "./data";
import { type Tier, TIERS } from "./router";

const summaries = results.views.with_gateway_limits.all;
const listPrices = results.about.prices_usd_per_million;

type PriceText = Record<Tier, [string, string]>;
const asText = Object.fromEntries(TIERS.map((t) => [t, listPrices[t].map(String)])) as PriceText;

function parse(text: string, maximum: number): number | null {
  const value = Number(text);
  return text.trim() !== "" && value >= 0 && value <= maximum ? value : null;
}

export function Calculator() {
  const [volume, setVolume] = useState("100000");
  const [prices, setPrices] = useState(asText);
  const [mistake, setMistake] = useState("1");

  const prompts = parse(volume, 1e10);
  const mistakeCost = parse(mistake, 1e7);
  const parsed = TIERS.map((t) => prices[t].map((p) => parse(p, 1e5)));
  const valid = prompts !== null && parsed.every((pair) => pair.every((p) => p !== null));
  const numeric = Object.fromEntries(TIERS.map((t, i) => [t, parsed[i]])) as Record<
    Tier,
    [number, number]
  >;

  const costs = valid
    ? STRATEGIES.map((s) => ({
        ...s,
        cost: monthlyCost(summaries[s.id].mean_tokens, numeric, prompts),
      }))
    : [];
  const highest = Math.max(...costs.map((c) => c.cost), 1e-9);
  const costOf = (id: string) => costs.find((c) => c.id === id)?.cost ?? 0;
  const premium = costOf("router_escalation") - costOf("small_first_escalation");

  const setPrice = (tier: Tier, index: 0 | 1, text: string) =>
    setPrices((old) => {
      const pair: [string, string] = [...old[tier]];
      pair[index] = text;
      return { ...old, [tier]: pair };
    });

  return (
    <div className="calculator">
      <form onSubmit={(event) => event.preventDefault()}>
        <label className="field">
          Prompts per month
          <input inputMode="numeric" value={volume} onChange={(e) => setVolume(e.target.value)} />
        </label>
        <table>
          <caption>Price in US dollars per million tokens</caption>
          <thead>
            <tr>
              <th scope="col">Tier</th>
              <th scope="col">Input</th>
              <th scope="col">Output</th>
            </tr>
          </thead>
          <tbody>
            {TIERS.map((tier) => (
              <tr key={tier}>
                <th scope="row">{tier}</th>
                {([0, 1] as const).map((i) => (
                  <td key={i}>
                    <input
                      inputMode="decimal"
                      aria-label={`${tier} ${i === 0 ? "input" : "output"} price`}
                      value={prices[tier][i]}
                      onChange={(e) => setPrice(tier, i, e.target.value)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <button
          type="button"
          onClick={() => {
            setPrices(asText);
            setVolume("100000");
            setMistake("1");
          }}
        >
          Reset to list prices
        </button>
      </form>
      <div aria-live="polite">
        {valid ? (
          <>
            <ul className="bars">
              {costs.map(({ id, name, cost }) => (
                <li key={id}>
                  <span>{name}</span>
                  <span className="bar" aria-hidden="true">
                    <i
                      className={id === "small_first_escalation" ? "ours" : ""}
                      style={{ width: `${(cost / highest) * 100}%` }}
                    />
                  </span>
                  <span className="figures">{usd(cost)}</span>
                </li>
              ))}
            </ul>
            <label className="field inline">
              A wrong answer costs me, in dollars
              <input
                inputMode="decimal"
                value={mistake}
                onChange={(e) => setMistake(e.target.value)}
              />
            </label>
            <p>
              {premium <= 0
                ? "At these prices the prompt rules cost no more than starting small."
                : mistakeCost
                  ? `The prompt rules cost ${usd(premium)} more per month than starting small. They pay off if they prevent more than ${(premium / mistakeCost).toLocaleString("en-US", { maximumSignificantDigits: 3 })} wrong answers a month. This benchmark found none to prevent.`
                  : "Enter what a wrong answer costs to see when the prompt rules would pay off."}
            </p>
          </>
        ) : (
          <p role="alert">Enter numbers of zero or more in every field.</p>
        )}
        <p className="note">
          Assumes your prompts use as many tokens as the 48 benchmark tasks on average. Real
          workloads differ, often by a lot. No caching or batch discounts.
        </p>
      </div>
    </div>
  );
}
