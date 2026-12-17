import { expect, test, type Page } from "@playwright/test";

/**
 * Validation tab of Model Evaluation (old route /app/validation).
 * Default run: the page reads the real validation API (docs/validation/API_CONTRACT.md) and the committed
 * benchmark_v1 run; it must show real results with their run and source files and never a mock banner.
 * S1-S4 come from the real /datasets/results.
 * With E2E_VALIDATION_MOCK=1 (and the web server started with AUTOINFRA_VALIDATION_MOCK=1) the mock
 * tests run instead: every screen must carry the mock banner.
 */
const MOCK = process.env.E2E_VALIDATION_MOCK === "1";

function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

test("the old Generalization section opens the Generalisation tab with S1-S4", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/validation?tab=Generalization&dataset=femto");
  await expect(page).toHaveURL(/tab=generalisation/);
  await expect(page.getByText("FEMTO / PRONOSTIA: proxy labels")).toBeVisible();
  const table = page.getByRole("table", { name: /per scenario/ });
  for (const s of ["Zero-shot", "Target scaling", "Target threshold", "Retrained"]) await expect(table).toContainText(s);
  expect(errors).toEqual([]);
});

test.describe("with the real validation API", () => {
  test.skip(MOCK, "mock mode");

  test("overview opens the production evaluation with its protocol, seeds and confusion matrix", async ({ page }) => {
    const errors = watchErrors(page);
    const res = await page.goto("/app/validation");
    expect(res?.status()).toBe(200);
    await expect(page.getByText(/Mock development data/)).toHaveCount(0);
    await page.getByText("Run details, split signature and source files").click();
    const run = page.locator("details", { hasText: "Run details, split signature and source files" });
    await expect(run).toContainText("IMS Test 2");
    await expect(run).toContainText("AutoInfra Autoencoder");
    await expect(run).toContainText("Chronological per bearing");
    await expect(run).toContainText("benchmark_v1");
    await expect(run).toContainText("42, 43, 44");
    await expect(run).toContainText("outputs/validation/runs/benchmark_v1/aggregate.json");
    await expect(page.getByText(/Pooled over all folds, seed 42/)).toBeVisible();
    await expect(page.getByRole("table", { name: /Confusion matrix/ })).toContainText("Actually anomalous");
    expect(errors).toEqual([]);
  });

  test("the selector offers every dataset and model of the run", async ({ page }) => {
    await page.goto("/app/validation");
    await expect(page.getByLabel("Evaluation").locator("option")).toHaveCount(49);
    await page.goto(`/app/validation?tab=Overview&run=${encodeURIComponent("benchmark_v1|cwru_normal12k|lof")}`);
    await page.getByText("Run details, split signature and source files").click();
    const run = page.locator("details", { hasText: "Run details, split signature and source files" });
    await expect(run).toContainText("CWRU 12 kHz");
    await expect(run).toContainText("Local Outlier Factor");
    await expect(run).toContainText("Leave one load out");
  });

  test("cross-validation lists one row per fold and seed with the backend's mean and standard deviation", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/validation?tab=Cross-validation");
    const t = page.getByRole("table", { name: "Metrics per fold with mean and standard deviation" });
    await expect(t.locator("tbody tr")).toHaveCount(10);   // 3 folds x 3 seeds + mean row
    await expect(t).toContainText("origin30_production · seed 42");
    await expect(t).toContainText("Mean ± SD");
    await expect(t).not.toContainText("NaN");
    await expect(page.getByRole("table", { name: "Anomalous and normal samples per fold" }).locator("tbody tr")).toHaveCount(3);
    expect(errors).toEqual([]);
  });

  test("prediction filters show only the chosen outcome and open a real sample", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/validation?tab=Predictions&outcome=FP");
    // filtering by one outcome keeps the counts of the others (the API counts after its filter)
    await expect(page.getByRole("navigation", { name: "Filter by outcome" }).getByRole("link", { name: /^True positives/ })).not.toHaveText(/ 0$/);
    await page.goto("/app/validation?tab=Predictions&outcome=TP&fold=origin30_production");
    const rows = page.getByRole("table", { name: /^Predictions/ }).locator("tbody tr");
    await expect(rows.first()).toContainText("TP");
    await expect(rows.first()).toContainText("origin30_production");
    await rows.first().getByRole("link", { name: "Details" }).click();
    const detail = page.getByRole("region", { name: /Sample ims_test2\|/ });
    await expect(detail).toContainText("True positive (correct)");
    await expect(detail).toContainText("seed");
    expect(errors).toEqual([]);
  });

  test("benchmarks open on the Model Comparison tab with seven models per dataset", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/validation?tab=Benchmarks&sort=f1");
    await expect(page).toHaveURL(/tab=comparison/);
    await expect(page.getByRole("navigation", { name: "Dataset" }).getByRole("link")).toHaveCount(7);
    const table = page.getByRole("table", { name: /^Benchmark results on/ });
    await expect(table.locator("tbody tr")).toHaveCount(7);
    await expect(table).toContainText("AutoInfra Autoencoder");
    await expect(table).not.toContainText("NaN");
    expect(errors).toEqual([]);
  });

  test("run history lists the saved benchmark run and opens it", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/validation?tab=Run history");
    const t = page.getByRole("table", { name: "Evaluation run history" });
    const row = t.getByRole("row").filter({ hasText: "benchmark_v1" });
    await expect(row).toContainText("Completed");
    await expect(row).toContainText("Set per dataset");
    await expect(page.getByRole("button", { name: /run|start|retry/i })).toHaveCount(0);
    await row.getByRole("link", { name: "Open" }).click();
    await page.getByText("Run details, split signature and source files").click();
    await expect(page.locator("details", { hasText: "Run details, split signature and source files" })).toContainText("benchmark_v1");
    expect(errors).toEqual([]);
  });
});

test.describe("with mock development data", () => {
  test.skip(!MOCK, "set E2E_VALIDATION_MOCK=1 and start the web server with AUTOINFRA_VALIDATION_MOCK=1");

  test("overview carries the mock banner, the protocol and a confusion matrix", async ({ page }) => {
    await page.goto("/app/validation");
    await expect(page.getByText("Mock development data: these are not results").first()).toBeVisible();
    await page.getByText("Run details, split signature and source files").click();
    await expect(page.locator("details", { hasText: "Run details, split signature and source files" })).toContainText("MOCK grouped 5-fold");
    const cm = page.getByRole("table", { name: /Confusion matrix/ });
    await expect(cm).toContainText("Actually anomalous");
    await expect(cm).toContainText("Predicted: normal");
  });

  test("cross-validation tab lists every fold with mean and standard deviation", async ({ page }) => {
    await page.goto("/app/validation?tab=Cross-validation");
    const t = page.getByRole("table", { name: "Metrics per fold with mean and standard deviation" });
    await expect(t.locator("tbody tr")).toHaveCount(6);
    await expect(t).toContainText("Mean ± SD");
    await expect(page.getByRole("img", { name: /One dot per fold/ })).toBeVisible();
  });

  test("prediction filters show only the chosen outcome and open a sample", async ({ page }) => {
    for (const o of ["TP", "TN", "FP", "FN"]) {
      await page.goto(`/app/validation?tab=Predictions&outcome=${o}`);
      const table = page.getByRole("table", { name: /^Predictions/ });
      await expect(table.or(page.getByText("No sample matches this filter."))).toBeVisible();
      const rows = table.locator("tbody tr");
      const n = await rows.count();
      if (n === 0) { await expect(page.getByText("No sample matches this filter.")).toBeVisible(); continue; }
      for (let i = 0; i < Math.min(n, 5); i++) await expect(rows.nth(i)).toContainText(o);
    }
    await page.goto("/app/validation?tab=Predictions&outcome=FP");
    await page.getByRole("link", { name: "Details" }).first().click();
    await expect(page.getByRole("region", { name: /Sample MOCK-/ })).toContainText("False positive (incorrect)");
  });

  test("run history shows every run status without run actions", async ({ page }) => {
    await page.goto("/app/validation?tab=Run history");
    const t = page.getByRole("table", { name: "Evaluation run history" });
    for (const s of ["Completed", "Running", "Failed"]) await expect(t).toContainText(s);
    await expect(page.getByRole("button", { name: /run|start|retry/i })).toHaveCount(0);
  });
});
