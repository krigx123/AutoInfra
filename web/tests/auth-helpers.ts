import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

export const ROOT = path.resolve(__dirname, "..", "..");
const venvPython = process.platform === "win32" ? path.join(ROOT, ".venv", "Scripts", "python.exe") : path.join(ROOT, ".venv", "bin", "python");
export const PYTHON = process.env.PYTHON ?? (existsSync(venvPython) ? venvPython : "python");
export const AUTH_DIR = path.join(__dirname, ".auth");
export const USERS_FILE = path.join(AUTH_DIR, "users.json");
export const stateFile = (role: string) => path.join(AUTH_DIR, `${role}.json`);

export type Account = { user_id: string; email: string; password: string; full_name: string };
export type Users = { admin: Account; engineer: Account; technician: Account; extra_emails?: string[] };

export function users(): Users {
  return JSON.parse(readFileSync(USERS_FILE, "utf-8")) as Users;
}

/** Remember an account a test created through the UI, so teardown deletes it. */
export function trackEmail(email: string) {
  const u = users();
  u.extra_emails = [...(u.extra_emails ?? []), email];
  writeFileSync(USERS_FILE, JSON.stringify(u));
}
