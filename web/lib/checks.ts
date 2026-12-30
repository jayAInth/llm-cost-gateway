/** Checks that code can decide. They never say whether an answer is right. */
export type Check = { json: boolean; contains: string; maxLength: string };
export const NO_CHECK: Check = { json: false, contains: "", maxLength: "" };

/** The part shared with the Python gateway (validate.py). `tests/fixtures/check_cases.json` tests both. */
export function unusable(text: string, wantsJson: boolean, mustInclude: string[]): "empty" | "json" | "missing" | null {
  if (!text.trim()) return "empty";
  if (wantsJson) {
    try {
      JSON.parse(text);
    } catch {
      return "json";
    }
  }
  return mustInclude.some((x) => !text.includes(x)) ? "missing" : null;
}

/** What failed, in words; an empty list means passed; null means that no check is set. */
export function runCheck(text: string, check: Check): string[] | null {
  const wanted = check.contains.trim();
  const limit = wholeNumber(check.maxLength);
  if (!check.json && !wanted && limit === null) return null;
  const failed: string[] = [];
  if (check.json && unusable(text, true, []) !== null) failed.push("is not valid JSON");
  if (wanted && unusable(text, false, [wanted]) !== null) failed.push(`does not contain "${wanted}"`);
  const length = [...text].length;
  if (limit !== null && length > limit) failed.push(`has ${length.toLocaleString("en-US")} characters, more than ${limit.toLocaleString("en-US")}`);
  return failed;
}

/** Reads what people type: "10000", "10,000" or "10 000". Null when it is not a whole number above zero. */
export function wholeNumber(text: string): number | null {
  const t = text.trim();
  if (!/^(\d+|\d{1,3}([,. ]\d{3})+)$/.test(t)) return null;
  const n = Number(t.replace(/[,. ]/g, ""));
  return n > 0 && n <= 1e9 ? n : null;
}
