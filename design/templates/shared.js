// Small helpers shared by the five design templates (no dependencies).
window.AI = (function () {
  const D = window.AUTOINFRA;
  const T0 = new Date("2004-02-12T10:30Z").getTime(), T1 = new Date("2004-02-19T06:30Z").getTime();
  function tx(t, w) { return ((new Date(t + "Z").getTime() - T0) / (T1 - T0)) * w; }
  // log10 y scale between 1e-4 and 1e4 by default
  function ly(v, h, lo = -4, hi = 4) {
    const l = Math.log10(Math.max(v, Math.pow(10, lo)));
    return h - ((l - lo) / (hi - lo)) * h;
  }
  function path(series, w, h, lo, hi) {
    return series.map((p, i) => (i ? "L" : "M") + tx(p[0], w).toFixed(1) + " " + ly(p[1], h, lo, hi).toFixed(1)).join(" ");
  }
  const days = ["2004-02-13", "2004-02-14", "2004-02-15", "2004-02-16", "2004-02-17", "2004-02-18", "2004-02-19"];
  function dayLabel(d) { return new Date(d + "T00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }); }
  function bearing(id) { return D.bearings.find(b => b.id === id); }
  function levelWord(l) { return { LOW: "Low", MEDIUM: "Medium", HIGH: "High", CRITICAL: "Critical" }[l] || l; }
  function factorName(n) { return { error_ratio: "Error vs threshold", persistence: "Persistence", trend: "Trend", iso_zone: "ISO zone", clipping: "DAQ clipping", history: "Past episodes" }[n] || n; }
  function el(sel) { return document.querySelector(sel); }
  return { D, tx, ly, path, days, dayLabel, bearing, levelWord, factorName, el };
})();
