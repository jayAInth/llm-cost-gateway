import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "./App";
import { monthlyCost, results, STRATEGIES } from "./data";

afterEach(cleanup);
const section = (heading: string) =>
  within(screen.getByRole("heading", { name: heading }).closest("section") as HTMLElement);

describe("cost calculation", () => {
  it("gives the published cost for 1,000 prompts at list prices", () => {
    for (const view of ["as_answered", "with_gateway_limits"] as const) {
      for (const { id } of STRATEGIES) {
        const row = results.views[view].all[id];
        const cost = monthlyCost(row.mean_tokens, results.about.prices_usd_per_million, 1000);
        expect(cost).toBeCloseTo(row.usd_per_1000, 2);
      }
    }
  });
});

describe("page", () => {
  it("recalculates when volume or prices change and refuses nonsense", async () => {
    render(<App />);
    const calculator = section("What it would cost at your volume");
    const volume = calculator.getByLabelText("Prompts per month");
    await userEvent.clear(volume);
    await userEvent.type(volume, "0");
    expect(calculator.getAllByText("$0.00").length).toBe(STRATEGIES.length);
    for (const wrong of ["-5", "abc", "1e99"]) {
      await userEvent.clear(volume);
      await userEvent.type(volume, wrong);
      expect(calculator.getByRole("alert")).toBeTruthy();
    }
    await userEvent.click(calculator.getByRole("button", { name: "Reset to list prices" }));
    expect(calculator.queryByRole("alert")).toBeNull();
    const price = calculator.getByLabelText("large output price");
    await userEvent.clear(price);
    expect(calculator.getByRole("alert")).toBeTruthy();
  });

  it("explains a decision for text typed by the visitor", async () => {
    render(<App />);
    const router = section("Try the prompt rules");
    const input = router.getByLabelText("Your prompt");
    await userEvent.clear(input);
    expect(router.getByText("No rule matched, so the cheapest tier is used.")).toBeTruthy();
    await userEvent.type(input, "Implement a parser");
    expect(router.getByText("asks for code or a query")).toBeTruthy();
    expect(router.getByText("(chosen)").parentElement?.className).toContain("medium");
    await userEvent.click(router.getByLabelText("Small first (default)"));
    expect(router.getByText("(chosen)").parentElement?.className).toContain("small");
    await userEvent.click(router.getByLabelText("Request offers tools"));
    expect(router.getByText("(chosen)").parentElement?.className).toContain("medium");
  });

  it("filters the tasks", async () => {
    render(<App />);
    const tasks = section("Every task, decision and answer");
    await userEvent.click(tasks.getByLabelText("Hard"));
    await userEvent.click(tasks.getByLabelText("Held out"));
    expect(tasks.getByText(/^8 of 48 tasks/)).toBeTruthy();
    expect(tasks.queryByText("easy-02")).toBeNull();
  });

  it("switches the comparison between splits", async () => {
    render(<App />);
    const comparison = section("Quality and cost");
    await userEvent.click(comparison.getByLabelText("Held out 24"));
    expect(comparison.getAllByText("24 of 24").length).toBe(STRATEGIES.length);
  });
});
