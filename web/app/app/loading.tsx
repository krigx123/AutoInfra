/** Skeleton in the shape of an app page: title, a stat row, a chart frame, table rows. */
export default function Loading() {
  const bar = "rounded-[4px] bg-paper-2";
  return (
    <div aria-busy="true" aria-label="Loading" className="animate-pulse motion-reduce:animate-none">
      <div className={`${bar} h-7 w-64`} />
      <div className={`${bar} mt-3 h-4 w-96 max-w-full`} />
      <div className="panels mt-6 grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <div key={i} className="h-20" />)}
      </div>
      <div className="panel mt-10 h-80" />
      <div className="mt-10 space-y-2">{[0, 1, 2, 3, 4].map((i) => <div key={i} className={`${bar} h-9`} />)}</div>
    </div>
  );
}
