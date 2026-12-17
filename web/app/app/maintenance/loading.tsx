export default function Loading() {
  const bar = "rounded-[4px] bg-paper-2";
  return (
    <div aria-busy="true" aria-live="polite" className="animate-pulse motion-reduce:animate-none">
      <p className="text-sm text-muted">Loading. Writing a report takes a few seconds: diagnosis, history, manuals, ISO check, risk, write-up.</p>
      <div className={`${bar} mt-6 h-8 w-80`} />
      <div className="panel mt-10 h-48" />
      <div className="mt-10 space-y-2">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className={`${bar} h-9`} />)}</div>
    </div>
  );
}
