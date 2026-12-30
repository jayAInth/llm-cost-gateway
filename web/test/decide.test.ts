import { expect, test } from "vitest";
import benchmark from "@/data/benchmark.json";
import { advise, costOf, costsOf, listed, monthlySaving, parsePrice, type SavedTask, tableRows, toCsv, toTsv, usd } from "@/lib/decide";
import type { Answers } from "@/lib/sizes";

const answer = (model: string, inputTokens = 1_000, outputTokens = 1_000) => ({ model, text: "x", cut: false, inputTokens, outputTokens });
const answers: Answers = { small: answer("s"), medium: answer("m"), large: answer("l") };
const prices = { s: { input: "0,1", output: "0.5" }, m: { input: "2", output: "10" }, l: { input: "4", output: "20" } };

test("cost is tokens times price", () => {
  expect(costOf(answers, "large", prices)).toBeCloseTo(0.024);
});
test("no price, half a price, a bad price or no token count gives no cost instead of zero", () => {
  expect(costOf(answers, "small", {})).toBeUndefined();
  expect(costOf(answers, "small", { s: { input: "1", output: "" } })).toBeUndefined();
  expect(costOf(answers, "small", { s: { input: "1", output: "-2" } })).toBeUndefined();
  expect(costOf({ small: answer("s", 0, 0) }, "small", prices)).toBeUndefined();
  expect(costOf({ small: { ...answer("s"), problem: "down" } }, "small", prices)).toBeUndefined();
});
test("a typed price replaces the list price, also with zero", () => {
  const a: Answers = { small: answer("claude-haiku-5-5") };
  expect(costOf(a, "small", {})).toBeCloseTo(0.0006);
  expect(costOf(a, "small", { "claude-haiku-5-5": { input: "0", output: "0" } })).toBe(0);
});
test("list prices are the ones the benchmark used", () => {
  for (const size of ["small", "medium", "large"] as const) {
    const p = listed(benchmark.about.models[size])!;
    expect([p.input, p.output]).toEqual(benchmark.about.prices_usd_per_million[size]);
    expect([p.source, p.date]).toEqual([benchmark.about.price_source, benchmark.about.price_date]);
  }
});
test("waits for a verdict, then takes the cheapest accepted answer", () => {
  const costs = costsOf(answers, prices);
  expect(advise(answers, {}, costs)).toEqual({ kind: "judge", open: ["small", "medium", "large"] });
  expect(advise(answers, { small: false }, costs).kind).toBe("judge");
  const all = advise(answers, { small: true, medium: true, large: true }, costs);
  expect(all).toMatchObject({ kind: "pick", size: "small", open: [] });
  expect(all.saving).toBeCloseTo(0.0234);
  expect(advise(answers, { medium: true }, costs)).toMatchObject({ size: "medium", open: ["small"] });
  expect(advise(answers, { small: false, medium: false, large: false }, costs).kind).toBe("none");
});
test("a small model that writes a lot can lose to a bigger one", () => {
  const long: Answers = { ...answers, small: answer("s", 1_000, 100_000) };
  expect(advise(long, { small: true, medium: true }, costsOf(long, prices)).size).toBe("medium");
  expect(advise(long, { small: true, medium: false, large: false }, costsOf(long, prices)).saving).toBeLessThan(0);
});
test("without prices it takes the smallest accepted answer and claims no saving", () => {
  const a = advise(answers, { medium: true, large: true }, {});
  expect(a).toMatchObject({ size: "medium", open: ["small"] });
  expect(a.saving).toBeUndefined();
});
test("a model that failed is never chosen or waited for", () => {
  const broken: Answers = { ...answers, small: { ...answer("s"), problem: "down" } };
  expect(advise(broken, { small: true, medium: false, large: false }, costsOf(broken, prices)).kind).toBe("none");
});
test("the saving equals the difference of the two prices shown", () => {
  const costs = { small: 0.0002457, large: 0.006464 };
  expect(usd(monthlySaving(costs, "small", 1_000)!)).toBe("$6.21");
  expect([usd(costs.small * 1_000), usd(costs.large * 1_000)]).toEqual(["$0.25", "$6.46"]);
});
test("small amounts stay readable", () => {
  expect([0, 0.00000312, 0.00025, 0.046, 0.12, 7.05, 1234.5].map(usd)).toEqual(["$0", "$0.000003", "$0.00025", "$0.046", "$0.12", "$7.05", "$1,235"]);
});
test("prices accept a comma and refuse nonsense", () => {
  expect(["0,5", ".5", "3", "0"].map(parsePrice)).toEqual([0.5, 0.5, 3, 0]);
  expect(["", "-1", "1e3", "abc", "99999"].map(parsePrice)).toEqual([null, null, null, null, null]);
});
test("the table keeps unknown values empty and cannot start a formula", () => {
  const t: SavedTask = { id: "1", task: '=HYPERLINK("http://x")\nline two', volume: 1_000, answers, verdicts: { small: true, medium: false } };
  const rows = tableRows([t], {});
  expect(rows[0]).toHaveLength(rows[1]!.length);
  expect(rows[1]!.slice(1)).toEqual(["1000", "yes", "no", "", "", "", "", "Small", "s", "", "own comparison"]);
  expect(tableRows([{ ...t, verdicts: {}, example: true }], {})[1]!.slice(-4)).toEqual(["", "", "", "saved example"]);
  const csv = toCsv(rows);
  expect(csv).toContain(`"'=HYPERLINK(""http://x"")\nline two"`);
  expect(toTsv(rows).split("\n")).toHaveLength(2);
  expect(toCsv([["-3.5"]])).toContain('"-3.5"');
});
