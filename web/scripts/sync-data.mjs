// Copies what the site shows from the saved benchmark: npm run data
// "--check" only compares and fails if the copy is out of date.
import { readFileSync, writeFileSync } from "node:fs";

const root = new URL("../../bench/results/results.json", import.meta.url);
const target = new URL("../data/benchmark.json", import.meta.url);
const EXAMPLES = {
  "medium-15": { slug: "refund-policy", title: "Apply a refund policy", check: null },
  "medium-06": { slug: "order-email", title: "Turn an order email into JSON", check: { json: true, contains: "", maxLength: "" } },
  "medium-05": { slug: "invoice-total", title: "Work out an invoice total (German)", check: null },
};

const { about, views, prompts } = JSON.parse(readFileSync(root, "utf8"));
const copy = {
  about,
  strategies: Object.fromEntries(
    Object.entries(views.with_gateway_limits.all).map(([id, s]) => [
      id,
      { passed: s.passed, tasks: s.tasks, pass_rate_ci95: s.pass_rate_ci95, usd_per_1000: s.usd_per_1000, usd_per_1000_ci95: s.usd_per_1000_ci95, versus_small_first: s.versus_small_first },
    ]),
  ),
  examples: Object.entries(EXAMPLES).map(([id, extra]) => {
    const p = prompts.find((x) => x.id === id);
    const answers = Object.fromEntries(
      Object.entries(p.answers).map(([size, a]) => [
        size,
        { model: about.models[size], text: a.output, cut: false, inputTokens: a.input_tokens, outputTokens: a.output_tokens },
      ]),
    );
    return { id: extra.slug, benchmarkId: id, title: extra.title, ...(extra.check && { check: extra.check }), task: p.prompt, date: about.dates[0], answers };
  }),
};
const text = `${JSON.stringify(copy, null, 1)}\n`;
if (process.argv.includes("--check")) {
  if (readFileSync(target, "utf8") !== text) {
    console.error("data/benchmark.json is out of date. Run: npm run data");
    process.exit(1);
  }
} else writeFileSync(target, text);
