import { execFileSync } from "node:child_process";
import { existsSync, rmSync } from "node:fs";
import path from "node:path";
import { test as teardown } from "@playwright/test";
import { AUTH_DIR, PYTHON, ROOT, USERS_FILE } from "./auth-helpers";

teardown("delete the test accounts", async () => {
  if (existsSync(USERS_FILE)) execFileSync(PYTHON, [path.join(ROOT, "scripts", "e2e_users.py"), "delete", USERS_FILE], { cwd: ROOT });
  rmSync(AUTH_DIR, { recursive: true, force: true });
});
