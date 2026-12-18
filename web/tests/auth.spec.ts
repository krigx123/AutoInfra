import { expect, test } from "@playwright/test";
import { stateFile, trackEmail, users } from "./auth-helpers";

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("app pages redirect to sign-in and come back afterwards", async ({ page }) => {
    await page.goto("/app/risk?bearing=BRG-01");
    await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Frisk/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sign in");
    const u = users().engineer;
    await page.getByLabel("Email").fill(u.email);
    await page.getByLabel("Password").fill(u.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/app/risk?bearing=BRG-01");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Alerts & Diagnosis");
    await expect(page).toHaveURL(/tab=risk/);
  });

  test("a wrong password is refused with a message", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(users().engineer.email);
    await page.getByLabel("Password").fill("Not-the-password-1");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("Incorrect email or password.")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("an external ?next= is not followed", async ({ page }) => {
    await page.goto("/login?next=//evil.example.com/");
    const u = users().engineer;
    await page.getByLabel("Email").fill(u.email);
    await page.getByLabel("Password").fill(u.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/app/overview");
  });

  test("the API refuses data without a session", async ({ request }) => {
    expect((await request.get("/api/fleet")).status()).toBe(401);
    expect((await request.get("/api/health")).status()).toBe(200);
  });
});

test.describe("technician", () => {
  test.use({ storageState: stateFile("technician") });

  test("sees only assigned bearings and their role's pages", async ({ page }) => {
    await page.goto("/app/fleet");
    await expect(page.getByRole("heading", { name: "BRG-01" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "BRG-02" })).toHaveCount(0);
    const nav = page.getByRole("navigation", { name: "App" }).first();
    for (const shown of ["Overview", "Machines", "Alerts & Diagnosis", "Maintenance"]) await expect(nav.getByRole("link", { name: shown })).toBeVisible();
    for (const hidden of ["Model Evaluation", "Administration"]) await expect(nav.getByRole("link", { name: hidden })).toHaveCount(0);
    // inside sections, tabs they may not open are not offered either
    await page.goto("/app/alerts");
    await expect(page.getByRole("navigation", { name: "Alert detail" }).getByRole("link", { name: "ISO & Recommendations" })).toHaveCount(0);
    await page.goto("/app/maintenance");
    await expect(page.getByRole("navigation", { name: "Maintenance" }).getByRole("link", { name: "Manuals & Procedures" })).toHaveCount(0);
    await page.goto("/app/machines?tab=rig");
    await expect(page.getByRole("link", { name: "Import data" })).toHaveCount(0);
  });

  test("gets the access-denied page for other roles' pages", async ({ page }) => {
    for (const route of ["/app/manuals", "/app/upload", "/app/admin/users", "/app/datasets", "/app/iso", "/app/maintenance?tab=manuals", "/app/alerts?tab=iso", "/app/evaluation", "/app/admin"]) {
      await page.goto(route);
      await expect(page).toHaveURL(/\/access-denied/);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Access denied");
    }
  });

  test("the bearing picker lists only assigned bearings", async ({ page }) => {
    await page.goto("/app/trends?bearing=BRG-03");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Machines");
    await expect(page.getByRole("link", { name: /BRG-03/ })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "BRG-01 health" })).toBeVisible();
  });
});

test.describe("engineer", () => {
  test.use({ storageState: stateFile("engineer") });

  test("has diagnosis tools but not administration", async ({ page }) => {
    await page.goto("/app/manuals");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Maintenance");
    await expect(page.getByRole("heading", { name: "Manuals & Procedures" })).toBeVisible();
    const nav = page.getByRole("navigation", { name: "App" }).first();
    await expect(nav.getByRole("link", { name: "Model Evaluation" })).toBeVisible();
    await expect(nav.getByRole("link", { name: "Administration" })).toHaveCount(0);
    await page.goto("/app/admin/users");
    await expect(page).toHaveURL(/\/access-denied/);
  });
});

test.describe("administrator", () => {
  test("creates a technician account that can then sign in", async ({ page, browser }) => {
    const email = `e2e-made-${Date.now()}@autoinfra.test`;
    trackEmail(email);
    await page.goto("/app/admin/users");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Administration");
    await expect(page.getByRole("heading", { name: "Users", exact: true })).toBeVisible();
    const form = page.getByRole("form", { name: "Create a user" });
    await form.getByLabel("Full name").fill("Made In Browser");
    await form.getByLabel("Email", { exact: true }).fill(email);
    await form.getByLabel("Initial password").fill("Handover-key-4417");
    await form.getByLabel("Role").selectOption("TECHNICIAN");
    await form.getByLabel("BRG-02").check();
    await form.getByRole("button", { name: "Create user" }).click();
    await expect(form.getByText("Account created.")).toBeVisible();
    await expect(page.getByRole("listitem", { name: new RegExp(email) })).toBeVisible();

    const ctx = await browser.newContext({ storageState: { cookies: [], origins: [] } });
    const p2 = await ctx.newPage();
    await p2.goto("/login");
    await p2.getByLabel("Email").fill(email);
    await p2.getByLabel("Password").fill("Handover-key-4417");
    await p2.getByRole("button", { name: "Sign in" }).click();
    await p2.waitForURL("**/app/overview");
    await expect(p2.getByRole("heading", { name: "BRG-02" })).toBeVisible();
    await expect(p2.getByRole("heading", { name: "BRG-01" })).toHaveCount(0);
    await ctx.close();
  });
});

test.describe("sign out", () => {
  test("ends the session; app pages need sign-in again", async ({ browser }) => {
    // a fresh session of its own, so signing out does not affect the saved ones other tests use
    const ctx = await browser.newContext({ storageState: { cookies: [], origins: [] } });
    const page = await ctx.newPage();
    const u = users().engineer;
    await page.goto("/login");
    await page.getByLabel("Email").fill(u.email);
    await page.getByLabel("Password").fill(u.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/app/overview");
    const cookie = (await ctx.cookies()).find((c) => c.name === "autoinfra_session");
    expect(cookie?.httpOnly).toBe(true);
    await page.getByRole("button", { name: /Account:/ }).click();
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL("**/login");
    await page.goto("/app/fleet");
    await expect(page).toHaveURL(/\/login/);
    // the old token is revoked server-side, not just deleted from the browser
    const r = await ctx.request.get("/api/auth/me", { headers: { authorization: `Bearer ${cookie?.value}` } });
    expect(r.status()).toBe(401);
    await ctx.close();
  });
});
