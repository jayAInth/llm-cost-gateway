import { execFileSync } from "node:child_process";
import { expect, test } from "vitest";
import { EXAMPLES } from "@/lib/examples";
import { MAX_TASK, SIZES } from "@/lib/sizes";

test("the site shows the current benchmark results", () => {
  execFileSync("node", ["scripts/sync-data.mjs", "--check"]);
});
test("every example is complete", () => {
  expect(EXAMPLES).toHaveLength(6);
  expect(new Set(EXAMPLES.map((x) => x.id)).size).toBe(6);
  for (const x of EXAMPLES) {
    expect(x.task.length).toBeLessThanOrEqual(MAX_TASK);
    expect(x.date).toMatch(/^\d{4}-\d\d-\d\d$/);
    for (const s of SIZES) expect(x.answers[s]).toMatchObject({ cut: false, text: expect.stringMatching(/\S/), outputTokens: expect.any(Number) });
  }
});
