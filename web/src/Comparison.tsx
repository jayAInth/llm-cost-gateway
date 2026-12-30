import { useState } from "react";
import { Choice } from "./Choice";
import { percent, results, type Split, STRATEGIES, usd, type View } from "./data";

const MAX = 10; // dollars per 1,000 prompts, wide enough for every interval except the noted ones
const position = (value: number) => `${Math.min(100, (value / MAX) * 100)}%`;

export function Comparison() {
  const [view, setView] = useState<View>("with_gateway_limits");
  const [split, setSplit] = useState<Split>("all");
  const rows = results.views[view][split];
  const limits = results.about.output_limits;

  return (
    <>
      <div className="controls">
        <Choice
          legend="Output limit"
          name="view"
          value={view}
          onChange={setView}
          options={[
            { value: "with_gateway_limits", label: "Gateway default" },
            { value: "as_answered", label: "None" },
          ]}
        />
        <Choice
          legend="Tasks"
          name="split"
          value={split}
          onChange={setSplit}
          options={[
            { value: "all", label: "All 48" },
            { value: "dev", label: "Development 24" },
            { value: "test", label: "Held out 24" },
          ]}
        />
      </div>
      <div className="chart" role="table" aria-label="Quality and cost by strategy">
        <div className="chart-row chart-head" role="row">
          <span role="columnheader">Strategy</span>
          <span role="columnheader">Solved (95% interval)</span>
          <span role="columnheader">Estimated cost per 1,000 prompts, with 95% interval</span>
        </div>
        {STRATEGIES.map(({ id, name, note }) => {
          const row = rows[id];
          const [low, high] = row.usd_per_1000_ci95;
          return (
            <div className="chart-row" role="row" key={id}>
              <span role="cell">
                <strong>{name}</strong>
                <small>{note}</small>
              </span>
              <span role="cell" className="figures">
                {row.passed} of {row.tasks}
                <small>
                  {percent(row.pass_rate_ci95[0])} to {percent(row.pass_rate_ci95[1])}
                </small>
              </span>
              <span
                role="cell"
                className="plot"
                title={`${name}: ${usd(row.usd_per_1000)} (${usd(low)} to ${usd(high)})`}
              >
                <span className="track" aria-hidden="true">
                  <i
                    className="interval"
                    style={{ left: position(low), right: `calc(100% - ${position(high)})` }}
                  />
                  <i
                    className={id === "small_first_escalation" ? "dot ours" : "dot"}
                    style={{ left: position(row.usd_per_1000) }}
                  />
                </span>
                <span className="figures">
                  {usd(row.usd_per_1000)}
                  <small>
                    {usd(low)} to {usd(high)}
                  </small>
                </span>
              </span>
            </div>
          );
        })}
        <div className="chart-row axis" aria-hidden="true">
          <span />
          <span />
          <span className="plot">
            <span className="ticks">
              {[0, 2, 4, 6, 8, 10].map((tick) => (
                <i key={tick} style={{ left: position(tick) }}>
                  ${tick}
                </i>
              ))}
            </span>
            <span />
          </span>
        </div>
      </div>
      <p className="note">
        {view === "with_gateway_limits"
          ? `Derived from the saved answers: an answer longer than its tier's limit (${limits.small.toLocaleString("en-US")} tokens for small and medium, ${limits.large.toLocaleString("en-US")} for large) counts as cut off. This hits one task, where the small model used 22,270 tokens.`
          : "The answers exactly as the models gave them. No answer was wrong and none was visibly unusable, so no strategy had to escalate."}
        {split === "dev" && " One interval ends beyond the axis."}
      </p>
    </>
  );
}
