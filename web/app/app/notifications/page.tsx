import { redirect } from "next/navigation";
import { legacyTarget } from "@/lib/routes";

/** Old route, kept so bookmarks and links still work: opens the same view in its consolidated section. */
export default async function Legacy({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  redirect(legacyTarget("notifications", await searchParams));
}
