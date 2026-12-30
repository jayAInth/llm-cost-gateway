import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const at = (p: string) => fileURLToPath(new URL(p, import.meta.url));
export default defineConfig({
  test: { include: ["test/**/*.test.ts"], alias: [{ find: "server-only", replacement: at("./test/empty.ts") }, { find: /^@\//, replacement: at("./") }] },
});
