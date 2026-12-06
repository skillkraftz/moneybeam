// Phone month grid helpers: pure functions (no DOM), used by index.html and tested with node (tests/test_daygrid.py).
(() => {
  // "$1.3k", "$85", "−$1.1k": short enough for a cell about 50px wide
  function compact(n) {
    const a = Math.abs(Math.round(n)), s = a >= 10000 ? Math.round(a / 1000) + "k" : a >= 1000 ? (Math.round(a / 100) / 10).toString().replace(/\.0$/, "") + "k" : String(a);
    return (n < 0 ? "−" : n > 0 ? "+" : "") + "$" + s;
  }
  // What a grid cell shows: no "$" (the day's list under the grid has full amounts), at most 5 characters
  // ("−1.8k", "+13k", "−1.2M"), so it fits a 360px phone's cell at 12px.
  function cellAmount(n) {
    const a = Math.abs(Math.round(n));
    const s = a >= 999500 ? (Math.round(a / 1e5) / 10).toString().replace(/\.0$/, "") + "M"
      : a >= 10000 ? Math.round(a / 1000) + "k" : a >= 1000 ? (Math.round(a / 100) / 10).toString().replace(/\.0$/, "") + "k" : String(a);
    return (n < 0 ? "−" : n > 0 ? "+" : "") + s;
  }
  // entries: [{amount, transfer}] for one day (what really happened on a past day, else the plan). balance: end-of-day
  // checking balance or undefined. Returns what one grid cell shows: money in, money out, net, dots, low-balance mark.
  function daySummary(entries, balance) {
    let inn = 0, out = 0, dIn = 0, dOut = 0, dX = 0;
    for (const e of entries || []) {
      if (e.transfer && !e.amount) { dX++; continue; } // a transfer inside the view moves nothing
      if (e.transfer) dX++; else if (e.amount > 0) dIn++; else dOut++;
      if (e.amount > 0) inn += e.amount; else out += -e.amount;
    }
    return { in: inn, out, net: inn - out, count: (entries || []).length, dots: { in: dIn, out: dOut, xfer: dX },
      low: balance !== undefined && balance !== null && balance < 0 };
  }
  // which day is selected after a month change or a tap: the kept one if it is in this month, else today if it is, else the 1st
  function pickDay(selected, monthKey, todayKey) {
    if (selected && selected.slice(0, 7) === monthKey) return selected;
    if (todayKey && todayKey.slice(0, 7) === monthKey) return todayKey;
    return monthKey + "-01";
  }
  const api = { compact, cellAmount, daySummary, pickDay };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else window.moneybeamDayGrid = api;
})();
