import { defineConfig, devices } from "@playwright/test";

const APP = 3118;
const AI = 3119;
export default defineConfig({
  testDir: "e2e",
  workers: 2,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: "list",
  use: { baseURL: `http://localhost:${APP}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"], viewport: { width: 360, height: 760 } } },
  ],
  webServer: [
    { command: `node test/fake-llm.mjs ${AI}`, port: AI },
    {
      // Real variables win over .env.local, so a local key is never used here.
      command: `npx next start -p ${APP}`,
      url: `http://localhost:${APP}/api/live`,
      env: {
        LLM_BASE_URL: `http://127.0.0.1:${AI}/v1`,
        LLM_API_KEY: "not-a-real-key",
        LLM_MODEL: "test-small",
        LLM_MODEL_SMALL: "test-small",
        LLM_MODEL_MEDIUM: "test-medium",
        LLM_MODEL_LARGE: "test-large",
        LLM_PARALLEL: "3",
        LLM_EXTRA_BODY: "",
        LIMIT_PER_VISITOR: "2",
        LIMIT_PER_DAY: "1000",
        QUOTA_TABLE: "",
        QUOTA_MEMORY_OK: "1",
      },
    },
  ],
});
