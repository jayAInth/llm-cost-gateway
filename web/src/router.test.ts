import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type Decision, type RequestShape, route } from "./router";

interface Case {
  shape: RequestShape;
  small_first: boolean;
  decision: Decision;
}

const cases = JSON.parse(readFileSync("../tests/fixtures/router_cases.json", "utf8")) as Case[];

describe("browser router", () => {
  it("has cases to compare", () => expect(cases.length).toBeGreaterThan(100));

  it.each(cases.map((c, i) => [i, c.shape.text.slice(0, 40), c] as const))(
    "agrees with the Python router on case %i: %s",
    (_, __, { shape, small_first, decision }) => {
      expect(route(shape, small_first)).toEqual(decision);
    },
  );
});
