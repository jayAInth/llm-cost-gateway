import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// Every test is its own visitor with its own daily limit.
test.beforeEach(async ({ context }, info) => {
  const n = [...`${info.project.name}${info.title}`].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
  await context.setExtraHTTPHeaders({ "x-forwarded-for": `10.${(n >> 16) & 255}.${(n >> 8) & 255}.${n & 255}` });
});
const compare = async (page: Page, task: string) => {
  await page.getByLabel("Your task").fill(task);
  await page.getByRole("button", { name: "Compare answers" }).click();
};
const isPhone = (page: Page) => page.viewportSize()!.width < 768;
/** The column of one model. On a phone its tab is opened first. */
const column = async (page: Page, name: string) => {
  if (isPhone(page)) await page.getByRole("tab", { name }).click();
  return page.locator(`#column-${name.toLowerCase()}`);
};
const says = async (page: Page, name: string, text: string) => expect(await column(page, name)).toContainText(text);
const accept = async (page: Page, name: string, ok = true) =>
  (await column(page, name)).getByRole("radio", { name: ok ? "Good enough" : "Not enough" }).check();
const heading = (page: Page) => page.getByRole("heading", { level: 1 });
const accessible = async (page: Page, only = "html") => {
  const { violations } = await new AxeBuilder({ page }).include(only).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
  // The shell never scrolls sideways, and nothing in it is cut off at the right edge.
  expect(await page.evaluate(() => Math.max(...[document.documentElement, ...document.querySelectorAll("main, .top, .bar-row, .stage, .composer")].map((e) => e.scrollWidth - e.clientWidth)))).toBeLessThanOrEqual(0);
};

test("own task: compare, judge, set prices, find it in the results and download", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("2 of 2 left today")).toBeVisible();
  await compare(page, "Sort this message");
  await expect(page.getByRole("button", { name: "Comparing" })).toBeDisabled();
  await says(page, "Small", "Fake small answer.");
  await says(page, "Large", "Fake large answer.");
  await expect(heading(page)).toHaveText("Your comparison");
  await expect(page.getByText("1 of 2 left today")).toBeAttached();
  await says(page, "Small", "Price not set");
  await accept(page, "Small");
  await expect(page.getByText("The saving is unknown until the prices are set.")).toBeVisible();

  await page.getByRole("button", { name: "Set prices" }).click();
  await expect(page.getByLabel("Input price")).toBeVisible();
  await page.keyboard.press("Escape");
  for (const [name, input, output] of [
    ["Small", "0.10", "0.50"],
    ["Medium", "2", "10"],
    ["Large", "4", "20"],
  ] as const) {
    await (await column(page, name)).getByRole("button", { name: `Set price: ${name}` }).click();
    // Half a price keeps the field open and claims nothing.
    await page.getByLabel("Input price").fill(input);
    await page.getByLabel("Output price").fill(output);
    await expect(page.getByLabel("Output price")).toHaveValue(output);
    await page.keyboard.press("Escape");
  }
  // Small: (100 x 0.10 + 40 x 0.50) / 1M = $0.00003. Large: (100 x 4 + 80 x 20) / 1M = $0.002.
  await page.getByLabel("Times a month").fill("10,000");
  await says(page, "Large", "$20.00");
  await says(page, "Small", "Recommended");
  await expect(page.getByText("$19.70 less a month")).toBeVisible();
  await accessible(page);

  await page.reload();
  await says(page, "Small", "Fake small answer.");
  await expect(page.getByText("$19.70 less a month")).toBeVisible();
  await expect(page.getByLabel("Your task")).toHaveValue("Sort this message");

  await page.getByRole("link", { name: "See in results" }).click();
  await expect(page.getByText("$19.70 less a month")).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download CSV" }).click()]);
  const csv = readFileSync(await file.path(), "utf8");
  expect(csv).toContain('"Sort this message","10000","yes","","","0.3000","8.0000","20.0000","Small","test-small","19.7000","own comparison"');
  expect(csv.match(/"saved example"/g)).toHaveLength(6);
  await page.getByRole("button", { name: "Delete: Sort this message" }).click();
  await page.getByRole("button", { name: "Yours" }).click();
  await expect(page.getByRole("heading", { name: "No comparisons of your own yet" })).toBeVisible();
  await accessible(page);
});

test("an example opens without a request and can be left with Back", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => r.url().includes("/api/compare") && calls.push(r.url()));
  await page.goto("/");
  await page.getByRole("link", { name: "Turn an order email into JSON" }).click();
  await expect(page.getByText("not a new request")).toBeVisible();
  await says(page, "Small", "Check passed");
  await accept(page, "Small", false);
  await accept(page, "Medium");
  await expect(page.getByRole("heading", { name: "Medium is enough for this task" })).toBeVisible();
  await accept(page, "Medium", false);
  await accept(page, "Large", false);
  await expect(page.getByRole("heading", { name: "None of them is good enough for this task" })).toBeVisible();
  await page.goBack();
  await expect(page.getByLabel("Your task")).toHaveValue("");
  await expect(page.getByRole("radio")).toHaveCount(0);
  expect(calls).toEqual([]);
});

test("a changed example becomes the visitor's own work, and both can be opened again", async ({ page }) => {
  await page.goto("/?example=refund-policy");
  await page.getByLabel("Your task").fill("My own version");
  await expect(page.getByText("These answers belong to your earlier text.")).toBeVisible();
  await page.getByRole("button", { name: "Compare answers" }).click();
  await says(page, "Large", "Fake large answer.");
  await expect(page).toHaveURL("/");
  await page.getByRole("button", { name: "Open a comparison" }).click();
  await page.getByRole("menuitem", { name: "Apply a refund policy" }).click();
  await expect(page.getByLabel("Your task")).toHaveValue(/^Policy:/);
  await page.getByRole("button", { name: "Open a comparison" }).click();
  await page.getByRole("menuitem", { name: "My own version" }).click();
  await says(page, "Large", "Fake large answer.");
  await page.getByRole("button", { name: "New comparison" }).click();
  await expect(page.getByLabel("Your task")).toHaveValue("");
  await expect(heading(page)).toHaveText("New comparison");
});

test("a column can be removed, swapped and added, and only the shown models are asked", async ({ page }) => {
  test.skip(isPhone(page), "tabs replace the columns");
  await page.goto("/");
  await page.getByRole("button", { name: "Remove Medium" }).click();
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(page.getByRole("button", { name: /^Remove/ })).toHaveCount(0);
  const [request] = await Promise.all([page.waitForRequest("**/api/compare"), compare(page, "Two only")]);
  expect(request.postDataJSON()).toEqual({ task: "Two only", sizes: ["small", "large"] });
  await says(page, "Large", "Fake large answer.");
  await page.getByRole("button", { name: "Add Medium" }).click();
  await says(page, "Medium", "Medium was not asked in this comparison.");
  await page.locator("#column-small").getByRole("button", { name: /Choose the model/ }).click();
  await page.getByRole("menuitemradio", { name: /Large/ }).click();
  await expect(page.getByRole("article").first()).toHaveAttribute("id", "column-large");
});

test("mistakes in the form are explained and nothing is lost", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("left today")).toBeVisible();
  await page.getByRole("button", { name: "Compare answers" }).click();
  await expect(page.getByText("Paste a task first.")).toBeVisible();
  await expect(page.getByLabel("Your task")).toBeFocused();
  await compare(page, "x".repeat(4_100));
  await expect(page.getByText("Shorten the text by 100 characters.")).toBeVisible();
  await expect(page.getByLabel("Your task")).toHaveValue("x".repeat(4_100));
  await page.getByLabel("Times a month").fill("many");
  await expect(page.getByText("Enter a whole number, such as 5,000.")).toBeVisible();
  await accessible(page);
});

test("stop keeps the answers that were ready, also after a reload", async ({ page }) => {
  await page.goto("/");
  await compare(page, "SLOW task");
  await says(page, "Small", "Fake small answer.");
  await expect(heading(page)).toHaveText("Comparing: 1 of 3 ready");
  await says(page, "Large", "Writing the answer");
  await accessible(page);
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("Stopped. Answers that were ready are kept.")).toBeVisible();
  await says(page, "Large", "Stopped before this answer was ready.");
  await page.reload();
  await says(page, "Large", "Stopped before this answer was ready.");
  await accept(page, "Small");
  await expect(page.getByRole("heading", { name: "Small is enough for this task" })).toBeVisible();
});

test("a broken model, a cut answer and code in an answer are shown safely", async ({ page }) => {
  await page.goto("/");
  await compare(page, "FAIL-MEDIUM CUT HTML");
  await says(page, "Medium", "This model did not answer.");
  await says(page, "Small", "Cut off here");
  await says(page, "Large", "<b>bold</b>");
  await expect(page.locator(".column img")).toHaveCount(0);
});

test("when nothing answers the run is given back and the last result stays", async ({ page }) => {
  await page.goto("/");
  await compare(page, "First");
  await says(page, "Large", "Fake large answer.");
  await expect(heading(page)).toHaveText("Your comparison");
  await compare(page, "FAIL-ALL");
  await expect(page.getByText("The AI service did not answer. Your text is still here.")).toBeVisible();
  await expect(page.getByText("1 of 2 left today")).toBeVisible();
  await expect(page.getByLabel("Your task")).toHaveValue("FAIL-ALL");
  await says(page, "Large", "Fake large answer.");
});

test("a double click is one run, and after the limit the examples still work", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Your task").fill("One");
  await page.getByRole("button", { name: "Compare answers" }).dblclick();
  await says(page, "Large", "Fake large answer.");
  await expect(page.getByText("1 of 2 left today")).toBeAttached();
  await expect(heading(page)).toHaveText("Your comparison");
  await compare(page, "Two");
  await expect(page.getByText("You have used today's free comparisons.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Compare answers" })).toBeDisabled();
  await page.goto("/examples");
  await page.getByRole("link", { name: "Answer a complaint" }).click();
  await expect(await column(page, "Large")).toBeVisible();
  await accessible(page);
});

test("live off says so and offers the examples", async ({ page }) => {
  await page.route("**/api/live", (r) => r.fulfill({ json: { live: false, message: "Live answers are switched off right now. The saved examples still work." } }));
  await page.goto("/");
  await expect(page.getByText("Live answers are switched off right now.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Compare answers" })).toBeDisabled();
  await accessible(page);
  await page.getByRole("link", { name: "Apply a refund policy" }).click();
  await says(page, "Small", "ANSWER: refund, approval, reject");
});

test("the results can be sorted, filtered and opened", async ({ page }) => {
  await page.goto("/results?view=answers");
  const rows = page.getByRole("table").locator("tbody tr");
  await expect(rows).toHaveCount(18);
  if (isPhone(page)) await page.getByLabel("Sort by").selectOption("Cost");
  else await page.getByRole("button", { name: "Cost" }).click();
  await expect(rows.first()).toContainText("$0.0065");
  await page.getByRole("button", { name: "Large", exact: true }).click();
  await expect(rows).toHaveCount(12);
  await page.getByLabel("Search tasks").fill("COMPLAINT");
  await expect(rows).toHaveCount(2);
  await page.getByRole("button", { name: /^Answer a complaint.*Medium, details/ }).click();
  const details = page.getByRole("dialog", { name: "Answer a complaint" });
  await expect(details).toContainText("claude-sonnet-5-6");
  await accessible(page);
  await details.getByRole("button", { name: "Next answer" }).click();
  await expect(details).toContainText("claude-haiku-5-5");
  await page.keyboard.press("Escape");
  await expect(details).toHaveCount(0);
  await page.getByLabel("Search tasks").fill("nothing like this");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(rows).toHaveCount(18);
});

test("light and dark can be switched and the choice is remembered", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: "Switch light or dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/results");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("works with the keyboard alone", async ({ page, isMobile }) => {
  test.skip(isMobile, "no keyboard");
  await page.goto("/");
  await expect(page.getByText("left today")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.getByLabel("Your task").focus();
  await page.keyboard.type("Typed");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("on two lines");
  await expect(page.getByLabel("Your task")).toHaveValue("Typed\non two lines");
  await page.keyboard.press("Enter");
  await expect(heading(page)).toHaveText("Your comparison");
  await expect(heading(page)).toBeFocused();
  await page.getByRole("radio", { name: "Good enough" }).first().focus();
  await page.keyboard.press("Space");
  await expect(page.getByRole("heading", { name: "Small is enough for this task" })).toBeVisible();
});

for (const scheme of ["light", "dark"] as const)
  test(`every page is accessible, ${scheme}`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    for (const path of ["/", "/?example=refund-policy", "/?example=complaint-reply", "/results", "/results?view=answers", "/results?view=benchmark", "/how-it-works", "/privacy", "/nothing-here"]) {
      await page.goto(path);
      await expect(heading(page)).toBeAttached();
      if (path.includes("example=")) {
        await accept(page, "Large", false);
        await accept(page, "Small");
        await page.getByLabel("Your task").click();
        await page.getByRole("button", { name: /^Check/ }).click();
        await page.getByLabel("Must contain").fill("zzz");
        await accessible(page);
        await page.keyboard.press("Escape");
        await expect(page.getByText("although it fails your check")).toBeVisible();
      }
      await accessible(page);
    }
    await page.goto("/");
    await page.getByRole("button", { name: "More" }).click();
    await expect(page.getByRole("menuitem", { name: "Privacy" })).toBeVisible();
    await accessible(page, ".menu");
  });
