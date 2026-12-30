import type { Metadata } from "next";
import { Suspense } from "react";
import { Results } from "@/components/results";

export const metadata: Metadata = { title: "Results", description: "Your comparisons, every answer with its cost, saved examples and the benchmark, in tables you can sort and filter." };

export default function Page() {
  return (
    <Suspense>
      <Results />
    </Suspense>
  );
}
