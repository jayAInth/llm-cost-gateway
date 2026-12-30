import { threeModels } from "@/lib/compare";
import { MESSAGES } from "@/lib/live/errors";
import { liveStatus } from "@/lib/live/route";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/** The shared status, plus the names of the three models. */
export async function GET(request: Request) {
  const response = await liveStatus(request);
  const status = await response.json();
  const models = threeModels();
  const body = status.live && !models ? { live: false, message: MESSAGES.not_configured } : { ...status, ...(status.live && { models }) };
  return Response.json(body, { headers: response.headers });
}
