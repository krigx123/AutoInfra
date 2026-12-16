import { NextResponse, type NextRequest } from "next/server";
import { DEMO_COOKIE } from "@/lib/api";

// Turns demo data on or off for this browser, then returns to the page the form was on.
export async function POST(req: NextRequest) {
  const form = await req.formData();
  const on = form.get("on") === "1";
  const back = req.headers.get("referer") ?? "/";
  const res = NextResponse.redirect(new URL(back, req.url), 303);
  if (on) res.cookies.set(DEMO_COOKIE, "1", { path: "/", sameSite: "lax", httpOnly: true });
  else res.cookies.delete(DEMO_COOKIE);
  return res;
}
