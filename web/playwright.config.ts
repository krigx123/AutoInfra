import { existsSync } from "node:fs";
import path from "node:path";
import { defineConfig } from "@playwright/test";

/**
 * End-to-end tests for the web app. By default they start their own API (port 8010) and web
 * server (port 3010) against the PostgreSQL named in ../.env. Set E2E_BASE_URL to test servers
 * that are already running instead, for example http://127.0.0.1:3000.
 */
const root = path.resolve(__dirname, "..");
const venvPython = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const python = process.env.PYTHON ?? (existsSync(venvPython) ? venvPython : "python");
const external = process.env.E2E_BASE_URL;
const API_PORT = 8010;
const WEB_PORT = 3010;

export default defineConfig({
  testDir: "tests",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: external ?? `http://127.0.0.1:${WEB_PORT}`,
    trace: "off",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {},
  },
  // Sign-in: "setup" creates one account per role and saves their sessions; pages.spec runs as the
  // administrator, auth.spec switches roles itself; "teardown" deletes the accounts.
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/, teardown: "teardown" },
    { name: "teardown", testMatch: /auth\.teardown\.ts/ },
    { name: "app", testMatch: /\.spec\.ts/, dependencies: ["setup"], use: { storageState: path.join(__dirname, "tests", ".auth", "admin.json") } },
  ],
  webServer: external
    ? undefined
    : [
        {
          command: `"${python}" -m uvicorn api.main:app --host 127.0.0.1 --port ${API_PORT}`,
          cwd: root,
          url: `http://127.0.0.1:${API_PORT}/health`,
          timeout: 180_000,
          reuseExistingServer: false,
        },
        {
          command: `npx next dev --turbopack -p ${WEB_PORT}`,
          cwd: __dirname,
          url: `http://127.0.0.1:${WEB_PORT}/app/assets`,
          timeout: 240_000,
          reuseExistingServer: false,
          env: { AUTOINFRA_API_URL: `http://127.0.0.1:${API_PORT}` },
        },
      ],
});
