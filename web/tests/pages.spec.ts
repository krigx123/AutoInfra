import { expect, test, type Page } from "@playwright/test";

/** The landing page and the six sections of the app, with the tab each opens on. */
const ROUTES: [string, string, string | null][] = [
  ["/", "Flagged", null],
  ["/app/overview", "Overview", null],
  ["/app/machines", "Machines", "IMS Bearing Rig"],
  ["/app/alerts", "Alerts & Diagnosis", "Summary"],
  ["/app/maintenance", "Maintenance", "Incident Reports"],
  ["/app/evaluation", "Model Evaluation", "Summary"],
  ["/app/admin", "Administration", "Users"],
  ["/app/upload", "Upload data", null],
];

/** Old one-page-per-tool routes: each still opens, in its section and on the matching tab, keeping its query. */
const LEGACY: [string, RegExp, string, string][] = [
  ["/app/fleet", /\/app\/overview$/, "Overview", ""],
  ["/app/assets", /\/app\/machines\?tab=assets$/, "Machines", "Asset Register"],
  ["/app/trends?bearing=BRG-02", /\/app\/machines\?bearing=BRG-02&tab=rig&view=trends$/, "Machines", "IMS Bearing Rig"],
  ["/app/facility?machine=MTR-201", /\/app\/machines\?machine=MTR-201&tab=plant$/, "Machines", "Industrial Demonstration Plant"],
  ["/app/notifications", /\/app\/alerts\?tab=summary$/, "Alerts & Diagnosis", "Summary"],
  ["/app/inspector?bearing=BRG-03", /\/app\/alerts\?bearing=BRG-03&tab=evidence$/, "Alerts & Diagnosis", "Evidence & Trend"],
  ["/app/risk?bearing=BRG-02", /\/app\/alerts\?bearing=BRG-02&tab=risk$/, "Alerts & Diagnosis", "Risk Assessment"],
  ["/app/iso?bearing=BRG-01", /\/app\/alerts\?bearing=BRG-01&tab=iso$/, "Alerts & Diagnosis", "ISO & Recommendations"],
  ["/app/report?bearing=BRG-04", /\/app\/maintenance\?bearing=BRG-04&tab=reports$/, "Maintenance", "Incident Reports"],
  ["/app/manuals?q=grease", /\/app\/maintenance\?q=grease&tab=manuals$/, "Maintenance", "Manuals & Procedures"],
  ["/app/datasets?dataset=femto", /\/app\/evaluation\?dataset=femto&tab=generalisation$/, "Model Evaluation", "Generalisation"],
  ["/app/validation?tab=Benchmarks", /\/app\/evaluation\?tab=comparison$/, "Model Evaluation", "Model Comparison"],
  ["/app/validation?tab=Generalization&dataset=femto", /\/app\/evaluation\?dataset=femto&tab=generalisation$/, "Model Evaluation", "Generalisation"],
  ["/app/validation?tab=Predictions", /\/app\/evaluation\?section=Predictions&tab=validation$/, "Model Evaluation", "Validation"],
  ["/app/benchmark?run=benchmark_v1", /\/app\/evaluation\?run=benchmark_v1&tab=comparison$/, "Model Evaluation", "Model Comparison"],
  ["/app/evaluation?tab=comparison&view=summary", /\/app\/evaluation\?tab=summary$/, "Model Evaluation", "Summary"],
  ["/app/admin/users", /\/app\/admin\?tab=users$/, "Administration", "Users"],
  ["/app/admin/settings", /\/app\/admin\?tab=settings$/, "Administration", "Settings"],
  ["/app", /\/app\/overview$/, "Overview", ""],
];

function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

for (const [route, heading, tab] of ROUTES) {
  test(`${route} renders live data without errors`, async ({ page }) => {
    const errors = watchErrors(page);
    const res = await page.goto(route);
    expect(res?.status()).toBe(200);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(heading);
    if (tab) await expect(page.getByRole("link", { name: tab, exact: true }).first()).toHaveAttribute("aria-current", "page");
    // No error panel: API and database reachable, data loaded.
    await expect(page.getByText(/is unreachable|API is not running|Something went wrong/)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

for (const [old, to, heading, tab] of LEGACY) {
  test(`old route ${old} opens its new section and tab`, async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto(old);
    await expect(page).toHaveURL(to);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
    if (tab) await expect(page.getByRole("link", { name: tab, exact: true }).first()).toHaveAttribute("aria-current", "page");
    await expect(page.getByText(/is unreachable|API is not running|Something went wrong/)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test("the sidebar has exactly the six sections", async ({ page }) => {
  await page.goto("/app/overview");
  const nav = page.getByRole("navigation", { name: "App" }).first();
  await expect(nav.getByRole("link")).toHaveText(["Overview", "Machines", "Alerts & Diagnosis", "Maintenance", "Model Evaluation", "Administration"]);
  await nav.getByRole("link", { name: "Machines" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Machines");
  await expect(nav.getByRole("link", { name: "Machines" })).toHaveAttribute("aria-current", "page");
});

test("overview shows at most four summary cards and the most important alert", async ({ page }) => {
  await page.goto("/app/overview");
  await expect(page.locator("main dl").first().locator(":scope > div")).toHaveCount(4);
  await expect(page.getByRole("heading", { name: "Most important alert" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open diagnosis" })).toHaveAttribute("href", /\/app\/alerts\?alert=/);
  await expect(page.getByText(/Demonstration data: 3 sensors replay public recordings, 25 are synthetic/)).toBeVisible();
});

test("selecting a bearing keeps it in the URL and shows its health and trend", async ({ page }) => {
  await page.goto("/app/machines?tab=rig");
  await page.getByRole("link", { name: /^BRG-03/ }).first().click();
  await expect(page).toHaveURL(/bearing=BRG-03/);
  await expect(page.getByRole("heading", { name: "BRG-03 health" })).toBeVisible();
  await expect(page.getByRole("img", { name: /BRG-03: how abnormal each snapshot looks/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Import data" })).toHaveAttribute("href", "/app/upload");
});

test("the demonstration plant labels real and synthetic data", async ({ page }) => {
  await page.goto("/app/machines?tab=plant");
  await expect(page.getByText(/Demonstration data: 3 sensors replay real public recordings, 25 are synthetic, 0 are live/)).toBeVisible();
});

test("alert detail keeps the selected alert across its tabs and keeps signal warnings", async ({ page }) => {
  await page.goto("/app/alerts");
  const first = page.getByRole("list", { name: "Alerts by priority" }).getByRole("link").first();
  await first.click();
  const alert = new URL(page.url()).searchParams.get("alert");
  expect(alert).toBeTruthy();
  for (const label of ["Is the signal valid?", "What to do", "Severity", "Affected component", "What was detected"]) await expect(page.getByText(label, { exact: true })).toBeVisible();
  await page.getByRole("navigation", { name: "Alert detail" }).getByRole("link", { name: "Evidence & Trend" }).click();
  await expect(page).toHaveURL(new RegExp(`alert=${alert}`));
  await expect(page.getByRole("heading", { name: "Anomaly trend" })).toBeVisible();
  await page.getByRole("navigation", { name: "Alert detail" }).getByRole("link", { name: "Risk Assessment" }).click();
  await expect(page).toHaveURL(new RegExp(`alert=${alert}.*tab=risk|tab=risk.*alert=${alert}`));
  await page.goto("/app/alerts?tab=evidence&bearing=BRG-01&ts=2004-02-19T06:22:39");
  await expect(page.getByText("Signal lost", { exact: true }).first()).toBeVisible();
});

test("evaluation summary answers three questions with the real standings", async ({ page }) => {
  await page.goto("/app/evaluation");
  for (const q of ["Does it catch faults on the machine it was trained on?", "Does it work on other machines?", "Is it the best model available?"]) {
    await expect(page.getByRole("heading", { name: q })).toBeVisible();
  }
  // no tables on the summary, and no second row of view buttons
  await expect(page.locator("main table")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "View" })).toHaveCount(0);
  await expect(page.getByText(/the AutoInfra autoencoder is the best on 0 of 7 datasets/)).toBeVisible();
  await expect(page.getByText(/IMS Test 2 has proxy labels/)).toBeVisible();
  await expect(page.getByRole("img", { name: /Mean separation score \(ROC-AUC\) over folds of seven detectors/ })).toBeVisible();
  const chart = page.getByRole("img", { name: /in four transfer scenarios/ });
  await expect(chart).toBeVisible();
  for (const s of ["Zero-shot", "Target scaling", "Target threshold", "Retrained"]) await expect(page.locator("main li", { hasText: new RegExp(`^${s}$`) })).toHaveCount(1);
  await expect(chart.getByText("real fault labels")).toHaveCount(2);
  await expect(chart.getByText("proxy labels")).toHaveCount(5);
});

test("model comparison links its folds and predictions to Validation", async ({ page }) => {
  await page.goto("/app/evaluation?tab=comparison&dataset=cwru_normal12k");
  await expect(page.getByRole("table", { name: /Benchmark results on CWRU 12 kHz/ }).locator("tbody tr")).toHaveCount(7);
  await page.getByRole("link", { name: "Open in Validation" }).click();
  await expect(page).toHaveURL(/tab=validation/);
  await expect(page.getByRole("table", { name: "Metrics per fold with mean and standard deviation" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: /^Evaluation/ })).toHaveValue("benchmark_v1|cwru_normal12k|autoinfra_autoencoder");
});

test("fleet overview shows all four bearings with a risk level", async ({ page }) => {
  await page.goto("/app/overview");
  for (const id of ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]) await expect(page.getByRole("heading", { name: id })).toBeVisible();
});

test("ISO page labels the zone as an estimate from acceleration", async ({ page }) => {
  await page.goto("/app/alerts?tab=iso&bearing=BRG-01");
  await expect(page.getByText("Indicative ISO zone, estimated from acceleration, not measured velocity")).toBeVisible();
});

test("manual search returns cited passages", async ({ page }) => {
  await page.goto("/app/maintenance?tab=manuals&q=" + encodeURIComponent("Grease selection and relubrication interval"));
  await expect(page.getByText(/passages?, best match first/)).toBeVisible();
  await expect(page.locator("ol li").first()).toContainText("Page");
});

test("report page writes a cited report and records a sign-off", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/maintenance?tab=reports&bearing=BRG-01");
  await page.getByRole("button", { name: "Write report" }).click();
  await expect(page.getByRole("heading", { name: "6. Human sign-off" })).toBeVisible({ timeout: 90_000 });
  for (const step of ["1. Problem identified", "2. Diagnosis", "3. Supporting evidence", "4. Recommended actions", "5. Technician checklist"]) await expect(page.getByRole("heading", { name: step })).toBeVisible();
  await expect(page.getByText(/Confidence/).first()).toBeVisible();
  const sources = page.getByRole("region", { name: "Sources" }).locator("tbody tr");
  expect(await sources.count()).toBeGreaterThan(0);
  await expect(page.getByRole("region", { name: "Sources" })).toContainText("page");

  // The checklist can be ticked, and the ticks survive writing the report again.
  const checks = page.getByRole("list").filter({ has: page.getByRole("checkbox") }).getByRole("checkbox");
  expect(await checks.count()).toBeGreaterThan(1);
  await checks.nth(0).check();
  await expect(page.getByText(/^1 of \d+ checked/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/^1 of \d+ checked/)).toBeVisible({ timeout: 90_000 });
  await expect(checks.nth(0)).toBeChecked();
  await checks.nth(0).uncheck();
  await expect(page.getByText(/^0 of \d+ checked/)).toBeVisible();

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
  await page.goto("/app/overview");
  await page.getByRole("link", { name: /^Notifications: / }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Alerts & Diagnosis");
  await expect(page.getByRole("button", { name: /^Acknowledge: / }).first()).toBeVisible();
});

test("an acknowledged alert can be put back to open", async ({ page }) => {
  await page.goto("/app/alerts");
  const badge = page.getByRole("link", { name: /^Notifications: / });
  const before = await badge.innerText();
  const ack = page.getByRole("button", { name: /^Acknowledge: / }).first();
  const title = (await ack.getAttribute("aria-label"))!.replace(/^Acknowledge: /, "");
  await ack.click();
  const undo = page.getByRole("button", { name: `Undo acknowledge: ${title}` });
  await expect(undo).toBeVisible();
  await expect(badge).not.toHaveText(before);
  await undo.click();
  await expect(page.getByRole("button", { name: `Acknowledge: ${title}` }).first()).toBeVisible();
  await expect(badge).toHaveText(before);   // counted as open again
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
  await page.goto("/app/evaluation?tab=generalisation&dataset=cwru_normal12k&scenario=S1_zero_shot");
  await expect(page.getByText("CWRU (normal @ 12 kHz): real fault labels")).toBeVisible();
  await expect(page.getByRole("table", { name: "Recall by fault type and diameter" })).toBeVisible();
  await page.getByRole("navigation", { name: "Dataset" }).getByRole("link", { name: "femto" }).click();
  await expect(page.getByText("FEMTO / PRONOSTIA: proxy labels")).toBeVisible();
  await expect(page.getByRole("table", { name: "Recall by fault type and diameter" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /FEMTO \/ PRONOSTIA, Zero-shot/ })).toBeVisible();
});

test("dataset evaluation runs stay apart from the live fleet", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/fleet?mode=datasets");
  await expect(page).toHaveURL(/\/app\/evaluation\?tab=generalisation&view=runs$/);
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

  await page.goto("/app/evaluation?tab=generalisation&view=runs&dataset=femto&scenario=S1_zero_shot");
  await expect(page.getByText(/Against proxy labels/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Persistent alarms before the end of the run" })).toBeVisible();
  await expect(page.getByRole("table", { name: "F1 and ROC-AUC per dataset and scenario" }).locator("tbody tr")).toHaveCount(7);
  expect(errors).toEqual([]);
});
