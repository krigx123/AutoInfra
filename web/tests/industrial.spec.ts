import { expect, test, type Page } from "@playwright/test";

/**
 * Industrial demonstration plant (Machines → Industrial Demonstration Plant; the old /app/facility route redirects there). Needs the facility seeded:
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
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Machines");
  await expect(page.getByRole("heading", { name: "Industrial Demonstration Plant" })).toBeVisible();
  await expect(page.getByText("Demonstration data: 3 sensors replay real public recordings, 25 are synthetic, 0 are live")).toBeVisible();
  await expect(page.getByText(/not connected to physical equipment/).first()).toBeVisible();
  await expect(page.getByText(/3 machines monitored/)).toBeVisible();
  const machines = page.getByRole("list", { name: "Machines" });
  for (const [name, id] of [["Cooling-water pump P-101", "PMP-101"], ["Induction motor M-201", "MTR-201"], ["Process air compressor C-301", "CMP-301"]]) {
    await expect(machines.getByRole("heading", { name })).toBeVisible();
    // each machine has its technical drawing, with its components marked
    const drawing = machines.getByRole("group", { name: new RegExp(`^${name} \\(${id}\\)`) });
    await expect(drawing).toBeVisible();
    expect(await drawing.getByRole("link").count()).toBeGreaterThanOrEqual(4);
  }
  await page.getByText("Event history, maintenance records and how status is decided").click();
  await expect(page.getByText("No sensor is connected to live equipment.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("machine drill-down lists several components, each with several sensors and an origin label", async ({ page }) => {
  await page.goto("/app/facility?machine=MTR-201");
  await page.getByText("Table view: sensors by component").click();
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
  await page.getByText("Event history, maintenance records and how status is decided").click();
  const history = page.getByRole("region", { name: "Event history" });
  // simulated and recorded clocks are separate timelines
  await expect(history.getByText("Simulated clock (synthetic telemetry)")).toBeVisible();
  await expect(history.getByText(/Recorded clock of the replayed dataset on CMP-301-VA-BRG/)).toBeVisible();
  const first = history.locator("details").first();
  await first.locator("summary").click();
  await expect(first).toContainText("Rule");
  await history.getByText("Table view").click();
  await expect(history.getByRole("table")).toBeVisible();
  const maint = page.getByRole("region", { name: "Maintenance records" });
  await expect(maint.getByText("Synthetic record").first()).toBeVisible();
  await expect(maint).toContainText("[Synthetic demonstration record]");
  const alerts = page.getByRole("region", { name: "Active alerts" });
  await expect(alerts.getByRole("list", { name: "Active alerts per machine" })).toBeVisible();
  await expect(alerts).toContainText("Simulated advisory");
  await expect(alerts).toContainText("On the selected machine");
});

test("selecting a component marker highlights it and shows its sensors, readings and limits", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/app/facility?machine=PMP-101");
  const twin = page.getByRole("group", { name: /^Cooling-water pump P-101 \(PMP-101\)/ }).last();
  await expect(page.getByText(/illustrative, not measured sensor locations/)).toBeVisible();
  await twin.getByRole("link", { name: /^Drive-end bearing: / }).click();
  await expect(page).toHaveURL(/component=PMP-101-BRG-DE/);
  const panel = page.getByRole("region", { name: "Drive-end bearing" });
  await expect(panel).toContainText("What it does");
  const vib = panel.getByRole("article", { name: "Vibration sensor PMP-101-VA-DE" });
  await expect(vib.locator("[data-origin=real_public_dataset]")).toBeVisible();
  await expect(vib.getByRole("img", { name: /times the threshold/ })).toBeVisible();
  const temp = panel.getByRole("article", { name: "Temperature sensor PMP-101-TT-DE" });
  await expect(temp.locator("[data-origin=synthetic]")).toBeVisible();
  await expect(temp.getByRole("img", { name: /advisory ≥ 80, alarm ≥ 95 °C/ })).toBeVisible();
  await expect(temp.getByRole("img", { name: /PMP-101-TT-DE trend/ })).toBeVisible();
  await expect(twin.getByRole("link", { name: /^Drive-end bearing: / })).toHaveAttribute("aria-current", "true");
  // a sensor marker on the drawing opens that sensor's full chart
  await twin.getByRole("link", { name: /^Sensor PMP-101-PT-DIS, Pressure, synthetic/ }).click();
  await expect(page.getByRole("region", { name: "Sensor PMP-101-PT-DIS" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Impeller" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("an alert card leads to its machine, component and sensor", async ({ page }) => {
  await page.goto("/app/facility");
  const card = page.getByRole("listitem", { name: /^Simulated advisory: Induction motor M-201, Stator/ });
  await expect(card).toContainText("above its advisory limit ≥ 120 °C");
  await expect(card.locator("[data-origin=synthetic]")).toBeVisible();
  await card.getByRole("link", { name: "Show on machine" }).click();
  await expect(page).toHaveURL(/machine=MTR-201.*component=MTR-201-STATOR/);
  await expect(page.getByRole("region", { name: "Stator" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Sensor MTR-201-TT-WDG" })).toBeVisible();
  // alerts on replayed public data say so and name the model threshold
  const real = page.getByRole("listitem", { name: /^Alarm: Cooling-water pump P-101, Drive-end bearing/ });
  await expect(real.locator("[data-origin=real_public_dataset]")).toBeVisible();
  await expect(real).toContainText("times the threshold");
});

test("an unknown machine falls back to the first one", async ({ page }) => {
  const res = await page.goto("/app/facility?machine=NOPE");
  expect(res?.status()).toBe(200);
  await expect(page.getByRole("navigation", { name: "Machine" }).getByRole("link", { name: "CMP-301" })).toHaveAttribute("aria-current", "true");
});

test("facility page fits a phone screen without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/app/facility?machine=PMP-101&component=PMP-101-BRG-DE");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("the fleet overview still shows only the four IMS bearings", async ({ page }) => {
  await page.goto("/app/fleet");
  for (const id of ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]) await expect(page.getByRole("heading", { name: id })).toBeVisible();
  await expect(page.getByRole("heading", { name: /PMP-101|MTR-201|CMP-301/ })).toHaveCount(0);
});
