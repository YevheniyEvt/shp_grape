import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests of the main customer path, on a phone and a desktop.
 *
 * Start PostgreSQL and load the demo data first (`just up`, `just seed`). The tests run against a
 * production build on port 3100 (the dev server compiles routes on first use and is too slow and
 * flaky for this); servers that already run are reused.
 */
const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:3100";
const apiURL = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL, trace: "retain-on-failure" },
  projects: [
    { name: "mobile", use: { ...devices["Pixel 7"] } },
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: [
    {
      command: "uv run manage.py runserver 127.0.0.1:8000 --noreload",
      cwd: "..",
      // The browser calls the API from port 3100 (environment variables win over `.env`).
      env: { CORS_ALLOWED_ORIGINS: "http://localhost:3000,http://localhost:3100" },
      url: `${apiURL}/api/health/`,
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run build && npx next start -p 3100",
      url: baseURL,
      reuseExistingServer: true,
      timeout: 300_000,
    },
  ],
});
