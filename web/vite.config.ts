import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // The rules and the measured results are imported from the Python side, never copied.
  server: { fs: { allow: [".."] } },
  test: { environment: "jsdom" },
});
