export const REPO = "https://github.com/jayAInth/llm-cost-gateway";
export const SITE = process.env.NEXT_PUBLIC_SITE_URL || "https://llm-cost-gateway.amplify.app";
export const OTHER_APPS = [
  ["AI Act Reader", "https://ai-act-reader-8ij0ig.amplify.app"],
  ["Brandcheck", "https://brandcheck.amplify.app"],
  ["German Chat Judge", "https://german-chat-judge.amplify.app"],
  ["Belegt", "https://belegt.amplify.app"],
  ["Attribution Lab", "https://attribution-lab.amplify.app"],
] as const;
/** Where the browser remembers the choice between light and dark. */
export const THEME_KEY = "llm-cost-gateway-theme";
