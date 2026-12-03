import { defineConfig } from "@playwright/test";

const PORT = 4173;

// Browser tests run against the built frontend served by a throwaway, seeded API (fixture data).
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1600, height: 1000 }, trace: "retain-on-failure" },
  webServer: {
    command: `..\\..\\.venv\\Scripts\\python.exe ..\\..\\scripts\\e2e_server.py --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,   // always a fresh seeded server: the alert tests change alert state
    timeout: 60_000,
  },
});
