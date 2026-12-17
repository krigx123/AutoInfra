import { expect, test, type Page } from "@playwright/test";

/** Every route the Streamlit dashboard covered, plus the landing page. */
const ROUTES: [string, string][] = [
  ["/", "Flagged"],
  ["/app/fleet", "Fleet overview"],
  ["/app/assets", "Asset register"],
  ["/app/trends", "Telemetry trends"],
  ["/app/inspector", "Anomaly inspector"],
  ["/app/risk", "Risk assessment"],
  ["/app/manuals", "Manual search"],
  ["/app/iso", "ISO 10816-3 check"],
  ["/app/report", "Incident report"],
  ["/app/notifications", "Notifications"],
  ["/app/upload", "Upload data"],
  ["/app/datasets", "Dataset generalization"],
  ["/app/facility", "Industrial facility (demonstration)"],
  ["/app/validation", "Validation Centre"],
];

function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

for (const [route, heading] of ROUTES) {
  test(`${route} renders live data without errors`, async ({ page }) => {
    const errors = watchErrors(page);
    const res = await page.goto(route);
    expect(res?.status()).toBe(200);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(heading);
    // No error panel: API and database reachable, data loaded.
    await expect(page.getByText(/is unreachable|API is not running|Something went wrong/)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test("fleet overview shows all four bearings with a risk level", async ({ page }) => {
  await page.goto("/app/fleet");
  for (const id of ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]) await expect(page.getByRole("heading", { name: id })).toBeVisible();
});

test("ISO page labels the zone as an estimate from acceleration", async ({ page }) => {
  await page.goto("/app/iso?bearing=BRG-01");
  await expect(page.getByText("Indicative ISO zone, estimated from acceleration, not measured velocity")).toBeVisible();
});

test("manual search returns cited passages", async ({ page }) => {
  await page.goto("/app/manuals?q=" + encodeURIComponent("Grease selection and relubrication interval"));
  await expect(page.getByText(/passages?, best match first/)).toBeVisible();
  await expect(page.locator("ol li").first()).toContainText("Page");
});

test("report page writes a cited report and records a sign-off", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/report?bearing=BRG-01");
  await page.getByRole("button", { name: "Write report" }).click();
  await expect(page.getByRole("heading", { name: "Root cause analysis" })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/Confidence/).first()).toBeVisible();
  const sources = page.getByRole("region", { name: "Sources" }).locator("tbody tr");
  expect(await sources.count()).toBeGreaterThan(0);
  await expect(page.getByRole("region", { name: "Sources" })).toContainText("page");

  await page.getByLabel("Badge or employee ID (optional)").fill("E2E-TEST");
  await page.getByLabel("Fault confirmed").check();
  await page.getByLabel("What you did").fill("Automated end-to-end test of the sign-off form.");
  await page.getByRole("button", { name: "Sign off" }).click();
  await expect(page.getByText(/Signed off\. Record/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("how-it-works tabs work from the keyboard", async ({ page }) => {
  await page.goto("/");
  const first = page.getByRole("tab").first();
  await first.focus();
  await page.keyboard.press("ArrowRight");
  const second = page.getByRole("tab").nth(1);
  await expect(second).toBeFocused();
  await expect(second).toHaveAttribute("aria-selected", "true");
});

test("header links open alerts to the notification centre", async ({ page }) => {
  await page.goto("/app/fleet");
  await page.getByRole("link", { name: /^Notifications: / }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Notifications");
  await expect(page.getByRole("button", { name: /^Acknowledge: / }).first()).toBeVisible();
});

test("upload page checks a raw snapshot without storing it", async ({ page }) => {
  await page.goto("/app/upload");
  const rows = Array.from({ length: 2048 }, (_, i) => [0, 1, 2, 3].map((c) => (0.07 * Math.sin(i * (c + 1) * 0.37)).toFixed(4)).join("\t")).join("\n");
  await page.setInputFiles("input[type=file]", { name: "2004.02.19.06.32.39", mimeType: "text/plain", buffer: Buffer.from(rows) });
  await page.getByRole("button", { name: "Score readings" }).click();
  await expect(page.getByText("Checked, nothing stored.")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("cell", { name: "BRG-04" })).toBeVisible();
});

test("dataset generalization shows each dataset separately with its label kind", async ({ page }) => {
  await page.goto("/app/datasets?dataset=cwru_normal12k&scenario=S1_zero_shot");
  await expect(page.getByText("CWRU (normal @ 12 kHz): real fault labels")).toBeVisible();
  await expect(page.getByRole("table", { name: "Recall by fault type and diameter" })).toBeVisible();
  await page.getByRole("navigation", { name: "Dataset" }).getByRole("link", { name: "femto" }).click();
  await expect(page.getByText("FEMTO / PRONOSTIA: proxy labels")).toBeVisible();
  await expect(page.getByRole("table", { name: "Recall by fault type and diameter" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /FEMTO \/ PRONOSTIA, Zero-shot/ })).toBeVisible();
});

test("fleet overview keeps the industrial fleet as default and adds a separate dataset evaluation mode", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/fleet");
  await expect(page.getByRole("navigation", { name: "Fleet mode" }).getByRole("link", { name: "Industrial fleet" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "BRG-01" })).toBeVisible();
  await page.getByRole("link", { name: "Dataset evaluation" }).click();
  await expect(page.getByText("Offline benchmark evaluation, not live telemetry")).toBeVisible();
  await expect(page.getByRole("heading", { name: "BRG-01" })).toHaveCount(0);   // no live telemetry mixed in
  const datasets = page.getByRole("navigation", { name: "Dataset" }).getByRole("link");
  await expect(datasets).toHaveCount(7);
  await expect(page.getByRole("navigation", { name: "Scenario" }).getByRole("link")).toHaveCount(4);
  await expect(page.getByRole("button", { name: "Run all datasets" })).toBeVisible();

  await page.goto("/app/fleet?mode=datasets&dataset=cwru_normal12k&scenario=S4_retrained");
  await expect(page.getByText("Against seeded-fault labels.")).toBeVisible();
  await expect(page.getByText(/No lead time: CWRU recordings are short/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Recall by fault type and diameter" })).toBeVisible();

  await page.goto("/app/fleet?mode=datasets&dataset=femto&scenario=S1_zero_shot");
  await expect(page.getByText(/Against proxy labels/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Persistent alarms before the end of the run" })).toBeVisible();
  await expect(page.getByRole("table", { name: "F1 and ROC-AUC per dataset and scenario" }).locator("tbody tr")).toHaveCount(7);
  expect(errors).toEqual([]);
});
