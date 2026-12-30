import { Suspense } from "react";
import { Tool, ToolFromAddress } from "@/components/tool";

/** The fallback is the same page without an example, so the form is there before any script runs. */
export default function Page() {
  return (
    <Suspense fallback={<Tool />}>
      <ToolFromAddress />
    </Suspense>
  );
}
