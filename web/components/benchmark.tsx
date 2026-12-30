"use client";
import { Info } from "lucide-react";
import { useState } from "react";
import benchmark from "@/data/benchmark.json";
import { wholeNumber } from "@/lib/checks";
import { usd } from "@/lib/decide";
import { longDate } from "@/lib/examples";
import { type ColumnDef, DataTable } from "./data-table";
import { Bar } from "./ui";

const { about, strategies } = benchmark;
const NAMES = [
  ["small_first_escalation", "Small first, then check", "Moves up only when an answer is unusable"],
  ["always_small", "Always small", "One model for everything"],
  ["always_medium", "Always medium", "One model for everything"],
  ["router_escalation", "Prompt rules, then check", "Guesses the size from the text"],
  ["always_large", "Always large", "One model for everything"],
  ["oracle", "Perfect choice", "Only known afterwards"],
] as const;
const percent = (n: number) => `${(n * 100).toFixed(1).replace(".0", "")}%`;
const rows = NAMES.map(([id, name, note]) => {
  const s = strategies[id];
  const [low, high] = s.pass_rate_ci95 as [number, number];
  const [from, to] = s.usd_per_1000_ci95 as [number, number];
  return { id, name, note, passed: s.passed, tasks: s.tasks, interval: `${percent(low)} to ${percent(high)}`, cost: s.usd_per_1000, range: `${usd(from)} to ${usd(to)}` };
});
type Row = (typeof rows)[number];
const max = Math.max(...rows.map((r) => r.cost));

/** The saved benchmark: ways to choose a model, with a volume of your own. */
export function Benchmark() {
  const [text, setText] = useState("100,000");
  const volume = wholeNumber(text);
  const columns: ColumnDef<Row>[] = [
    { id: "name", label: "Way to choose", sort: (r) => r.name, cell: (r) => (<span className="stack">{r.name}<small>{r.note}</small></span>) },
    { id: "passed", label: "Solved", number: true, sort: (r) => r.passed, cell: (r) => (<span className="stack">{`${r.passed} of ${r.tasks}`}<small>{r.interval}</small></span>) },
    { id: "cost", label: "Per 1,000 requests", number: true, sort: (r) => r.cost, cell: (r) => (<span className="stack">{usd(r.cost)}<small>{r.range}</small></span>) },
    {
      id: "month",
      label: "Per month",
      number: true,
      sort: (r) => r.cost,
      cell: (r) => (
        <span className="with-bar">
          <Bar value={r.cost} max={max} strong={r.id === "small_first_escalation"} />
          <b>{volume === null ? "Unknown" : usd((r.cost * volume) / 1_000)}</b>
        </span>
      ),
    },
  ];
  return (
    <>
      <div className="filters">
        <div className="times">
          <label htmlFor="requests">Requests a month</label>
          <input id="requests" inputMode="numeric" value={text} onChange={(e) => setText(e.target.value)} aria-invalid={volume === null} aria-describedby={volume === null ? "requests-error" : undefined} />
          {volume === null && (
            <p id="requests-error" className="error">
              Enter a whole number, such as 100,000.
            </p>
          )}
        </div>
      </div>
      <DataTable label="Ways to choose a model" rows={rows} columns={columns} start={{ id: "cost", down: false }} rowKey={(r) => r.id} />
      <p className="table-note">
        <Info size={16} />
        <span>
          {about.tasks} made-up tasks, {about.requests} requests on {longDate(about.dates[0]!)} with {Object.values(about.models).join(", ")}, through the Python gateway and not through this page. Ranges are 95% intervals. Costs are
          estimates from <a href={about.price_source}>list prices</a>. The tasks were too easy to show where a small model fails. <a href="/how-it-works#benchmark">What this does not show</a>
        </span>
      </p>
    </>
  );
}
