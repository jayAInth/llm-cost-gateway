import benchmark from "@/data/benchmark.json";
import recorded from "@/data/recorded.json";
import type { Check } from "./checks";
import type { Answers } from "./sizes";

export type Example = { id: string; title: string; task: string; date: string; answers: Answers; check?: Check; benchmarkId?: string };
const [refund, order, invoice] = benchmark.examples as Example[];
const [complaint, notes, product] = recorded as Example[];

/** In the order in which the first screen offers them. */
export const EXAMPLES: Example[] = [refund, order, complaint, notes, product, invoice].filter((x) => x !== undefined);
export const exampleById = (id: string | null) => EXAMPLES.find((x) => x.id === id);

export const longDate = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
