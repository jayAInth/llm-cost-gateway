import { compare, input } from "@/lib/compare";
import { liveRoute } from "@/lib/live/route";

export const runtime = "nodejs";
export const maxDuration = 60;
export const POST = liveRoute({ input, maxBytes: 20_000, run: compare });
