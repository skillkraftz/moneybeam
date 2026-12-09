// "Make a scenario from this month": the review sheet, shared by the calendar and the Views page.
// window.moneybeamDraft.open("YYYY-MM") asks the server for the draft (it writes nothing), lets you check, edit and
// name it, and only Create writes: a new scenario holding the checked entries. Your plan is never changed.
(() => {
  const css = `
.mbd-bg { position: fixed; inset: 0; background: color-mix(in srgb, #000 45%, transparent); display: flex; align-items: center; justify-content: center; z-index: 30;
  padding: max(16px, env(safe-area-inset-top, 0px)) max(16px, env(safe-area-inset-right, 0px)) max(16px, env(safe-area-inset-bottom, 0px)) max(16px, env(safe-area-inset-left, 0px)); }
.mbd { background: var(--panel); color: var(--ink); border: 1px solid var(--line); border-radius: 14px; padding: 18px; width: min(760px, 100%); max-height: 100%; overflow-y: auto; display: grid; gap: 12px; box-sizing: border-box; }
.mbd h2 { margin: 0; font-size: 1.15rem; }
.mbd .mbd-top { display: grid; grid-template-columns: 1fr 11em; gap: 10px; }
.mbd .mbd-f { display: grid; gap: 4px; min-width: 0; }
.mbd label.l { font-size: 0.8rem; font-weight: 600; color: var(--muted); }
.mbd input, .mbd select { background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 6px 8px; min-width: 0; width: 100%; box-sizing: border-box; font: inherit; color: inherit; }
.mbd input[type=checkbox] { width: 40px; height: 40px; margin: 0; }
.mbd .mbd-sec { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); font-weight: 600; margin-top: 4px; }
.mbd .mbd-row { border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; display: grid; gap: 6px; }
.mbd .mbd-row.off { opacity: 0.6; }
.mbd .mbd-l1 { display: grid; grid-template-columns: auto 1fr 7.5em; gap: 8px; align-items: center; }
.mbd .mbd-l2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(8.5em, 1fr)); gap: 6px; }
.mbd .mbd-why { font-size: 0.78rem; color: var(--muted); }
.mbd .mbd-kind { font-size: 0.75rem; font-weight: 600; color: var(--muted); }
.mbd .mbd-help { font-size: 0.82rem; color: var(--muted); margin: 0; }
.mbd .mbd-err { color: var(--out); font-size: 0.85rem; }
.mbd .mbd-act { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.mbd .mbd-more { display: contents; }
.mbd .mbd-nm, .mbd .mbd-amtT, .mbd .mbd-tog { display: none; }
@media (max-width: 520px) {
  .mbd .mbd-row { padding: 4px 8px; gap: 0; }
  .mbd .mbd-l1 { grid-template-columns: auto minmax(0, 1fr) auto auto; min-height: 40px; cursor: pointer; }
  .mbd .mbd-row:not(.open) .mbd-more { display: none; }
  .mbd .mbd-nm { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }
  .mbd .mbd-amt { width: 6.5em; }
  .mbd .mbd-row:not(.open) .mbd-nmIn, .mbd .mbd-row:not(.open) .mbd-amt { display: none; }
  .mbd .mbd-row.open .mbd-nm, .mbd .mbd-row.open .mbd-amtT { display: none; }
  .mbd .mbd-amtT { display: block; text-align: right; }
  .mbd .mbd-row.open .mbd-more { display: grid; gap: 6px; padding: 6px 0 4px; }
  .mbd .mbd-tog { display: block; color: var(--muted); font-size: 0.8rem; }
  .mbd .mbd-amtT { font-variant-numeric: tabular-nums; }
}
.mbd button { cursor: pointer; border: 1px solid var(--line); background: var(--panel); color: inherit; border-radius: 8px; padding: 6px 12px; font: inherit; }
.mbd button.primary { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); font-weight: 600; }
@media (max-width: 520px) { .mbd .mbd-top { grid-template-columns: 1fr; } }
.mbd button, .mbd input:not([type=checkbox]), .mbd select { min-height: 40px; box-sizing: border-box; }`;
  const el = (tag, props = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(props)) { if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null) e.setAttribute(k, v); } for (const kid of kids) if (kid !== null && kid !== undefined) e.append(kid instanceof Node ? kid : String(kid)); return e; };
  const SECTIONS = [["matched", "What happened to your plan"], ["missed", "Planned, but did not happen (unchecked)"], ["recurring", "Unplanned, but it keeps coming"],
    ["everyday", "Everyday spending, added up"], ["transfer", "Transfers"], ["carried", "Not due this month, kept as planned"]];
  const KIND = { bill: "Bill", deposit: "Deposit", transfer: "Transfer" };
  const monthName = (m) => new Date(+m.slice(0, 4), +m.slice(5, 7) - 1, 1).toLocaleString("en-US", { month: "long", year: "numeric" });
  let bg = null, opening = false;

  async function open(month, onCreated) {
    if (bg || opening) return; // a double click must not stack two sheets
    opening = true;
    try { await build(month, onCreated); } finally { opening = false; }
  }
  async function build(month, onCreated) {
    if (!document.getElementById("mbd-css")) document.head.append(el("style", { id: "mbd-css" }, css));
    const r = await fetch("/api/month-draft?month=" + encodeURIComponent(month)), d = await r.json();
    if (!r.ok) throw new Error(d.error || "try again");
    const rows = d.rows.map((x) => ({ x, item: Object.assign({}, x.item), checked: x.checked }));
    const err = el("div", { class: "mbd-err", role: "alert", hidden: "" });
    const name = el("input", { id: "mbdName", value: d.name }), from = el("input", { id: "mbdFrom", type: "date", value: d.from });
    const go = el("button", { type: "submit", class: "primary", id: "mbdGo" });
    const body = el("div", { style: "display:grid;gap:8px" });
    const count = () => rows.filter((r) => r.checked).length;
    const refresh = () => { go.textContent = `Create scenario (${count()} entries)`; };
    const opts = (map, cur, blank) => [blank ? el("option", { value: "" }, blank) : null, ...map.map(([v, t]) => el("option", { value: v, ...(v === cur ? { selected: "" } : {}) }, t))];
    for (const [status, title] of SECTIONS) {
      const mine = rows.filter((r) => r.x.status === status); if (!mine.length) continue;
      body.append(el("div", { class: "mbd-sec" }, title));
      for (const r of mine) {
        const it = r.item, row = el("div", { class: "mbd-row" + (r.checked ? "" : " off"), "data-status": status });
        const cb = el("input", { type: "checkbox", "aria-label": "Include " + it.name, ...(r.checked ? { checked: "" } : {}) });
        cb.onchange = () => { r.checked = cb.checked; row.classList.toggle("off", !r.checked); refresh(); };
        const nmT = el("span", { class: "mbd-nm", title: it.name }, it.name), amT = el("span", { class: "mbd-amtT" }, "$" + it.amount), tog = el("span", { class: "mbd-tog", "aria-hidden": "true" }, "▾");
        const nm = el("input", { class: "mbd-nmIn", "aria-label": "Name", value: it.name }); nm.oninput = () => { it.name = nm.value; nmT.textContent = nm.value; };
        const am = el("input", { class: "mbd-amt", "aria-label": "Amount", type: "number", step: "0.01", min: "0", value: it.amount }); am.oninput = () => { it.amount = am.value === "" ? "" : Number(am.value); amT.textContent = "$" + am.value; };
        const rp = el("select", { "aria-label": "How often" }, ...opts(Object.entries(d.repeats), it.repeat)); rp.onchange = () => { it.repeat = rp.value; };
        const ac = el("select", { "aria-label": it.kind === "transfer" ? "From account" : "Account" }, ...opts(d.accounts.map((a) => [a.id, a.name]), it.account, "(first checking)")); ac.onchange = () => { it.account = ac.value; };
        const l2 = [rp, ac];
        if (it.kind === "transfer") { const to = el("select", { "aria-label": "To account" }, ...opts(d.accounts.map((a) => [a.id, "to " + a.name]), it.to)); to.onchange = () => { it.to = to.value; }; l2.push(to); }
        else { const ct = el("select", { "aria-label": "Category" }, ...opts(d.categories.map((c) => [c.id, c.name]), it.category, "(no category)")); ct.onchange = () => { it.category = ct.value; }; l2.push(ct); }
        const l1 = el("div", { class: "mbd-l1" }, cb, nmT, nm, amT, am, tog);
        l1.addEventListener("click", (e) => { if (e.target.closest("input, select, button")) return; row.classList.toggle("open"); }); // phone: tap the row to edit it
        row.append(l1, el("div", { class: "mbd-more" }, el("div", { class: "mbd-l2" }, ...l2),
          el("div", { class: "mbd-why" }, el("span", { class: "mbd-kind" }, KIND[it.kind] + " · "), r.x.why)));
        body.append(row);
      }
    }
    if (!rows.length) body.append(el("p", { class: "mbd-help" }, "Nothing to draft from this month."));
    const close = () => { bg.remove(); bg = null; document.removeEventListener("keydown", esc); };
    const esc = (e) => { if (e.key === "Escape") close(); };
    const form = el("form", { class: "mbd", autocomplete: "off", "aria-label": "Make a scenario from " + monthName(d.month) }, el("h2", {}, "Make a scenario from " + monthName(d.month)),
      el("p", { class: "mbd-help" }, "A draft of repeating entries built from what really happened that month. Check, change or drop anything, then Create. Nothing is saved before that, and your plan is never changed. From the start date on, the scenario's entries replace the plan's."),
      el("div", { class: "mbd-top" }, el("div", { class: "mbd-f" }, el("label", { class: "l", for: "mbdName" }, "Scenario name"), name), el("div", { class: "mbd-f" }, el("label", { class: "l", for: "mbdFrom" }, "Takes over from"), from)),
      ...d.notes.map((n) => el("p", { class: "mbd-help" }, n)), body, err,
      el("div", { class: "mbd-act" }, el("button", { type: "button", id: "mbdCancel", onclick: close }, "Cancel"), go));
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); err.hidden = true;
      if (!name.value.trim()) { err.textContent = "A scenario needs a name."; err.hidden = false; return; }
      if (!from.value) { err.textContent = "A scenario needs a start date."; err.hidden = false; return; }
      go.disabled = true;
      try {
        const res = await fetch("/api/scenarios", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.value.trim(), from: from.value, items: rows.filter((r) => r.checked).map((r) => r.item) }) }), j = await res.json();
        if (!res.ok) throw new Error(j.error || "try again");
        try { localStorage.setItem("moneybeam-scenario", j.id); } catch (e2) { /* not remembered */ }
        close(); onCreated(j);
      } catch (e3) { err.textContent = "Couldn't create it: " + e3.message; err.hidden = false; go.disabled = false; }
    });
    bg = el("div", { class: "mbd-bg", id: "mbdBg" }, form);
    bg.addEventListener("click", (e) => { if (e.target === bg) close(); });
    document.addEventListener("keydown", esc);
    document.body.append(bg); refresh(); name.focus();
  }
  window.moneybeamDraft = { open, months: async () => { const r = await fetch("/api/month-draft"), j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || "try again"); return j.months || []; } };
})();
