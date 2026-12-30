import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { NO_CHECK, runCheck, unusable, wholeNumber } from "@/lib/checks";

const cases = JSON.parse(readFileSync(new URL("../../tests/fixtures/check_cases.json", import.meta.url), "utf8")) as { text: string; wants_json: boolean; must_include: string[]; problem: string | null }[];

test.each(cases)("same verdict as the Python gateway: $text", (c) => {
  expect(unusable(c.text, c.wants_json, c.must_include)).toBe(c.problem);
});
test("no check set means no verdict", () => {
  expect(runCheck("anything", NO_CHECK)).toBeNull();
  expect(runCheck("anything", { json: false, contains: "  ", maxLength: "abc" })).toBeNull();
});
test("lists every failure", () => {
  expect(runCheck("too long", { json: true, contains: "price", maxLength: "3" })).toEqual(["is not valid JSON", 'does not contain "price"', "has 8 characters, more than 3"]);
  expect(runCheck("ok", { json: false, contains: "ok", maxLength: "2" })).toEqual([]);
});
test("an emoji counts as one character", () => {
  expect(runCheck("🚀🚀", { json: false, contains: "", maxLength: "2" })).toEqual([]);
});
test("reads numbers as people type them", () => {
  expect(["1000", "10,000", "10.000", "10 000", " 5 "].map(wholeNumber)).toEqual([1000, 10_000, 10_000, 10_000, 5]);
  expect(["", "0", "-5", "1.5", "1,00", "1e9", "many", "99999999999"].map(wholeNumber)).toEqual(Array(8).fill(null));
});
