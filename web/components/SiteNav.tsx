import Link from "next/link";

/** Landing top bar: the wordmark, a real manual search, and the one action. */
export function SiteNav() {
  return (
    <header className="border-b border-rule">
      <div className="mx-auto flex h-16 max-w-[80rem] items-center gap-4 px-6">
        <Link href="/" className="text-lg font-medium tracking-[-0.02em] text-ink no-underline">AutoInfra</Link>
        <form action="/app/maintenance" method="get" role="search" className="ml-auto hidden w-full max-w-sm md:block">
          <input type="hidden" name="tab" value="manuals" />
          <label htmlFor="nav-search" className="sr-only">Search the maintenance manuals</label>
          <input id="nav-search" name="q" type="search" placeholder="Search the manuals, e.g. outer race spalling" className="input w-full" />
        </form>
        <a href="/app/overview" className="btn btn-primary btn-lg ml-auto md:ml-0">Open dashboard</a>
      </div>
    </header>
  );
}
