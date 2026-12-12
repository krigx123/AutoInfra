// Screenshots of every page into docs/screenshots/web/ (first screen at 1280 x 800, 2x).
// Usage: node scripts/capture.mjs [base-url]   (servers must be running: python scripts/run_app.py)
import { chromium } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const base = process.argv[2] ?? "http://127.0.0.1:3000";
const out = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "screenshots", "web");
const pages = [
  ["landing", "/"],
  ["fleet", "/app/fleet"],
  ["assets", "/app/assets"],
  ["trends", "/app/trends?bearing=BRG-01"],
  ["inspector", "/app/inspector?bearing=BRG-01"],
  ["risk", "/app/risk?bearing=BRG-01"],
  ["manuals", "/app/manuals?q=" + encodeURIComponent("Outer ring fatigue flaking and kurtosis")],
  ["iso", "/app/iso?bearing=BRG-01"],
  ["report", "/app/report?bearing=BRG-01&generate=1"],
];

const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
const page = await ctx.newPage();
for (const [name, url] of pages) {
  await page.goto(base + url, { waitUntil: "networkidle", timeout: 120_000 });
  await page.screenshot({ path: path.join(out, `${name}.png`) });
  console.log(`${name}.png`);
}
await page.setViewportSize({ width: 960, height: 1280 });
await page.goto(base + "/app/fleet", { waitUntil: "networkidle" });
await page.screenshot({ path: path.join(out, "fleet-tablet.png") });
console.log("fleet-tablet.png");
await browser.close();
