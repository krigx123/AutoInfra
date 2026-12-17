import { expect, test, type Page } from "@playwright/test";

/**
 * Validation Centre (/app/validation).
 * Default run: the cross-validation backend (Member 2) is not there yet, so the page must say
 * "not connected" and show no numbers; S1-S4 come from the real /datasets/results.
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

test("generalization tab shows S1-S4 from the saved run and explains transfer versus retraining", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/validation?tab=Generalization&dataset=femto");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Validation Centre");
  await expect(page.getByText("Zero-shot transfer versus retraining")).toBeVisible();
  const table = page.getByRole("table", { name: /Scenarios S1 to S4/ });
  for (const s of ["S1_zero_shot", "S2_target_scaling", "S3_target_threshold", "S4_retrained"]) await expect(table).toContainText(s);
  await expect(table).toContainText("Retrained on target");
  await expect(page.getByText(/outputs\/generalization\/runs\/v1\/summary\.json/)).toBeVisible();
  expect(errors).toEqual([]);
});

test.describe("without the validation backend", () => {
  test.skip(MOCK, "mock mode");
  for (const tab of ["Overview", "Benchmarks", "Run history"]) {
    test(`${tab} says the backend is not connected and shows no numbers`, async ({ page }) => {
      const errors = watchErrors(page);
      const res = await page.goto(`/app/validation?tab=${encodeURIComponent(tab)}`);
      expect(res?.status()).toBe(200);
      await expect(page.getByText("Not connected")).toBeVisible();
      await expect(page.getByText(/Mock development data/)).toHaveCount(0);
      await expect(page.getByRole("table")).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }
});

test.describe("with mock development data", () => {
  test.skip(!MOCK, "set E2E_VALIDATION_MOCK=1 and start the web server with AUTOINFRA_VALIDATION_MOCK=1");

  test("overview carries the mock banner, the protocol and a confusion matrix", async ({ page }) => {
    await page.goto("/app/validation");
    await expect(page.getByText("Mock development data: these are not results").first()).toBeVisible();
    await expect(page.getByRole("region", { name: "Run" })).toContainText("MOCK grouped 5-fold");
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

  test("benchmarks never show a missing result as zero and keep incompatible splits apart", async ({ page }) => {
    await page.goto("/app/validation?tab=Benchmarks&sort=roc_auc");
    const tables = page.getByRole("table", { name: /^Benchmark on/ });
    await expect(tables).toHaveCount(2);
    const usad = tables.first().getByRole("row").filter({ hasText: "USAD" });
    await expect(usad).toContainText("not available");
    await expect(usad).toContainText("Not run");
    await expect(usad).not.toContainText("0.000");
    // rows without the sort metric are last
    const last = tables.first().locator("tbody tr").last();
    await expect(last).toContainText(/not available/);
  });

  test("run history shows every run status without run actions", async ({ page }) => {
    await page.goto("/app/validation?tab=Run history");
    const t = page.getByRole("table", { name: "Evaluation run history" });
    for (const s of ["Completed", "Running", "Failed"]) await expect(t).toContainText(s);
    await expect(page.getByRole("button", { name: /run|start|retry/i })).toHaveCount(0);
  });
});
