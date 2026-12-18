import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test as setup } from "@playwright/test";
import { AUTH_DIR, PYTHON, ROOT, stateFile, USERS_FILE, type Users } from "./auth-helpers";

/** One account per role (random passwords), signed in once; the other tests reuse the saved sessions. */
setup("create accounts and sign in", async ({ browser }) => {
  mkdirSync(AUTH_DIR, { recursive: true });
  const users = JSON.parse(execFileSync(PYTHON, [path.join(ROOT, "scripts", "e2e_users.py"), "create"], { cwd: ROOT, encoding: "utf-8" })) as Users;
  writeFileSync(USERS_FILE, JSON.stringify(users));
  for (const role of ["admin", "engineer", "technician"] as const) {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    await page.goto("/login");
    await page.getByLabel("Email").fill(users[role].email);
    await page.getByLabel("Password").fill(users[role].password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/app/overview");
    await expect(page.getByRole("button", { name: /Account:/ })).toBeVisible();
    await ctx.storageState({ path: stateFile(role) });
    await ctx.close();
  }
});
