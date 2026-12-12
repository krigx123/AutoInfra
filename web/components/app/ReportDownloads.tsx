"use client";

function save(name: string, type: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export function ReportDownloads({ base, markdown, json }: { base: string; markdown?: string; json: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      {markdown && <button type="button" className="btn" onClick={() => save(`${base}.md`, "text/markdown", markdown)}>Download Markdown</button>}
      <button type="button" className="btn" onClick={() => save(`${base}.json`, "application/json", json)}>Download JSON</button>
    </div>
  );
}
