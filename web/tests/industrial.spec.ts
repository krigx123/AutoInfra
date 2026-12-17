import { expect, test, type Page } from "@playwright/test";

/**
 * Industrial demonstration facility (/app/facility). Needs the facility seeded:
 *   python -m database.seed_industrial
 */
function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

test("facility shows three machines, is labelled a demonstration and counts data origins", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/facility");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Industrial facility (demonstration)");
  await expect(page.getByText("Demonstration, not a live plant")).toBeVisible();
  await expect(page.getByText(/not connected to physical equipment/).first()).toBeVisible();
  const machines = page.getByRole("region", { name: "Machines" });
  for (const name of ["Cooling-water pump P-101", "Induction motor M-201", "Process air compressor C-301"]) {
    await expect(machines.getByRole("heading", { name })).toBeVisible();
  }
  await expect(page.getByText("No sensor is connected to live equipment.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("machine drill-down lists several components, each with several sensors and an origin label", async ({ page }) => {
  await page.goto("/app/facility?machine=MTR-201");
  for (const name of ["Drive-end bearing", "Non-drive-end bearing", "Rotor", "Stator"]) {
    const sensors = page.getByRole("table", { name: `Sensors of ${name}` }).locator("tbody tr");
    await expect(sensors.nth(1)).toBeVisible();
    await expect(sensors.first().locator("[data-origin]")).toBeVisible();
  }
  // the replayed CWRU channel is labelled real; the stator sensors synthetic
  const realRow = page.getByRole("table", { name: "Sensors of Drive-end bearing" }).getByRole("row").filter({ hasText: "MTR-201-VA-DE" });
  await expect(realRow.locator("[data-origin=real_public_dataset]")).toHaveText("Real, replayed public data");
  const wdg = page.getByRole("table", { name: "Sensors of Stator" }).getByRole("row").filter({ hasText: "MTR-201-TT-WDG" });
  await expect(wdg.locator("[data-origin=synthetic]")).toHaveText("Synthetic");
  await expect(wdg).toContainText(/Simulated advisory|Normal|Simulated alarm/);
});

test("a replayed real sensor shows its dataset provenance; a synthetic one its limits", async ({ page }) => {
  await page.goto("/app/facility?machine=PMP-101&sensor=PMP-101-VA-DE#sensor");
  const sensor = page.getByRole("region", { name: "Sensor PMP-101-VA-DE" });
  await expect(sensor).toContainText("NASA IMS bearing dataset, test 2");
  await expect(sensor).toContainText("Rexnord ZA-2115");
  await expect(sensor.getByRole("img", { name: /reconstruction error with the model threshold/ })).toBeVisible();
  await expect(sensor).toContainText("Proxy labels");

  await page.goto("/app/facility?machine=PMP-101&sensor=PMP-101-PT-DIS#sensor");
  const syn = page.getByRole("region", { name: "Sensor PMP-101-PT-DIS" });
  await expect(syn.locator("[data-origin=synthetic]")).toBeVisible();
  await expect(syn).toContainText("Basis of the limits");
  await expect(syn.getByRole("img", { name: /synthetic discharge pressure/ })).toBeVisible();
});

test("events and maintenance records are shown and simulated ones are marked", async ({ page }) => {
  await page.goto("/app/facility?machine=CMP-301");
  await expect(page.getByRole("region", { name: "Event history" }).getByRole("table")).toBeVisible();
  const maint = page.getByRole("region", { name: "Maintenance records" });
  await expect(maint.getByText("Synthetic record").first()).toBeVisible();
  await expect(maint).toContainText("[Synthetic demonstration record]");
  await expect(page.getByRole("region", { name: "Active alerts on this machine" })).toContainText("Simulated advisory");
});

test("an unknown machine falls back to the first one", async ({ page }) => {
  const res = await page.goto("/app/facility?machine=NOPE");
  expect(res?.status()).toBe(200);
  await expect(page.getByRole("navigation", { name: "Machine" }).getByRole("link", { name: "CMP-301" })).toHaveAttribute("aria-current", "true");
});

test("facility page fits a phone screen without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/app/facility?machine=PMP-101");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("the fleet overview still shows only the four IMS bearings", async ({ page }) => {
  await page.goto("/app/fleet");
  for (const id of ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]) await expect(page.getByRole("heading", { name: id })).toBeVisible();
  await expect(page.getByRole("heading", { name: /PMP-101|MTR-201|CMP-301/ })).toHaveCount(0);
});
