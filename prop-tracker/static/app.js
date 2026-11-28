/* MNQ Fleet Tracker: frontend. All math comes from the server engine; this file only renders. */
"use strict";

let S = null;                 // full app state from /api/state
let view = "projected";       // KPI view
let ruleDay = null;           // selected checklist day
const charts = {};

// ---------- helpers ----------
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v, d = 0) => {
  if (v === null || v === undefined || isNaN(v)) return "–";
  const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  return (v < 0 ? "−$" : "$") + s;
};
const m2 = (v) => money(v, 2);
const cls = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "dim");
const pct = (v, d = 1) => (v * 100).toFixed(d) + "%";
const shortDate = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 1600);
}

async function api(method, url, body) {
  const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { const e = await r.json().catch(() => ({})); toast("Error: " + (e.error || r.status)); throw new Error(e.error || r.status); }
  return r.json();
}

function badge(status) {
  if (status.startsWith("LOCKED")) return `<span class="badge b-lock">${esc(status)}</span>`;
  const map = { "In Eval": "b-eval", "EVAL PASSED": "b-pass", "Building Buffer": "b-build" };
  return `<span class="badge ${map[status] || ""}">${esc(status)}</span>`;
}

// ---------- render orchestration ----------
function setState(st) {
  S = st;
  if (!ruleDay) {
    const today = new Date().toISOString().slice(0, 10);
    ruleDay = S.rows.find((r) => r.date >= today)?.date || S.rows[0].date;
  }
  renderHeader(); renderKpis(); renderCharts(); renderDaily(); renderCosts(); renderRules(); renderSettings();
}

function renderHeader() {
  const f = S.fleet, s = S.settings;
  $("#fleetLine").textContent =
    `${s.tdy_accounts}× Tradeify Select Daily + ${s.mffu_accounts}× MFFU Rapid EOD · ${f.accounts} accounts · ` +
    `${money(s.planned_net_per_acct)}/acct = ${money(f.daily_target)}/day fleet · hard stop ${money(-f.daily_max_loss)}/day`;
  $("#fleetTgt").textContent = money(f.daily_target);
  $("#fleetMax").textContent = money(-f.daily_max_loss);
  const k = S.kpis.projected;
  const first = S.rows.find((r) => r.total_net > 0);
  const chip = (l, v) => `<span class="chip">${l} <b>${v}</b></span>`;
  $("#milestones").innerHTML =
    chip("Eval passed", k.eval_passed_on ? shortDate(k.eval_passed_on) : "not yet") +
    chip("Buffer locked", k.locked_on ? shortDate(k.locked_on) : "not yet") +
    chip("First payout", first ? shortDate(first.date) : "none") +
    chip("Actuals entered", `${S.kpis.last_actual_day}/${S.rows.length} days`) +
    chip("Eval consistency", `${k.consistency_pct.toFixed(1)}%` + (k.consistency_pct > s.consistency_limit_pct ? " ⚠" : ""));
}

function renderKpis() {
  const k = S.kpis[view];
  const n = S.fleet.accounts;
  const card = (lbl, val, foot, color, c = "") =>
    `<div class="kpi" style="--c:${color}"><div class="lbl">${lbl}</div><div class="val ${c}">${val}</div><div class="foot">${foot}</div></div>`;
  const label = view === "projected" ? "month-end projection" : `realized through day ${S.kpis.last_actual_day}`;
  $("#kpis").innerHTML = [
    card("Gross fleet P&L", money(k.gross_fleet_pnl), `${n} accts · eval ${money(k.eval_phase_fleet_pnl)} / funded ${money(k.funded_phase_fleet_pnl)}`, css("--accent"), cls(k.gross_fleet_pnl)),
    card("Locked buffer capital", money(k.locked_buffer_capital), "Profit left inside funded accounts", css("--violet")),
    card("Tradeify 5× net payouts", money(k.tdy_net), "after the 90/10 split", css("--accent2")),
    card("MFFU 2× net payouts", money(k.mffu_net), "after the 90/10 split", css("--accent2")),
    card("Total net payouts", money(k.total_net), `${k.payout_days} payout days · ${label}`, css("--green"), "pos"),
    card(`Tax reserve ${pct(S.settings.tax_rate)}`, money(k.tax_reserve), "1040-ES + OK OW-8-ES · Q4 due Jan 15, 2027", css("--amber")),
    card("True after-tax take-home", money(k.true_take_home), `after tax and ${money(k.costs)} in costs`, css("--green"), cls(k.true_take_home)),
    card("Days", `${k.green_days}G / ${k.red_days}R`, `${k.loss_breaches} loss-limit breaches · ${esc(k.status)}`, css("--muted")),
  ].join("");
}

// ---------- charts ----------
function baseOpts(extra = {}) {
  const grid = css("--line"), txt = css("--muted");
  return {
    responsive: true, maintainAspectRatio: false, animation: { duration: 250 },
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { labels: { color: txt, boxWidth: 12, boxHeight: 12 } },
      tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${money(c.parsed.y)}` } },
    },
    scales: {
      x: { ticks: { color: txt, maxRotation: 0, autoSkip: true }, grid: { color: grid, display: false } },
      y: { ticks: { color: txt, callback: (v) => money(v) }, grid: { color: grid } },
    },
    ...extra,
  };
}
function upsertChart(id, cfg) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id), cfg);
}

function renderCharts() {
  const R = S.rows, labels = R.map((r) => shortDate(r.date));
  const lastAct = S.kpis.last_actual_day;
  const dashFrom = (ctx) => (ctx.p1DataIndex >= lastAct ? [5, 4] : undefined);
  const green = css("--green"), red = css("--red"), acc = css("--accent"), acc2 = css("--accent2"), amber = css("--amber"), violet = css("--violet");

  upsertChart("chCum", {
    type: "line",
    data: { labels, datasets: [
      { label: "Cumulative net payout", data: R.map((r) => r.cum_net), borderColor: green, backgroundColor: green + "22", fill: true, tension: .2, pointRadius: 0, segment: { borderDash: dashFrom } },
      { label: "Cumulative after tax", data: R.map((r) => r.cum_after_tax), borderColor: acc, tension: .2, pointRadius: 0, segment: { borderDash: dashFrom } },
    ] },
    options: baseOpts(),
  });

  upsertChart("chFirm", {
    type: "bar",
    data: { labels, datasets: [
      { label: "Tradeify 5×", data: R.map((r) => r.tdy_net), backgroundColor: acc2, stack: "p" },
      { label: "MFFU 2×", data: R.map((r) => r.mffu_net), backgroundColor: violet, stack: "p" },
    ] },
    options: baseOpts({ scales: { ...baseOpts().scales, x: { ...baseOpts().scales.x, stacked: true }, y: { ...baseOpts().scales.y, stacked: true } } }),
  });

  const s = S.settings;
  const refLine = (label, val, color, phase) => ({
    label, data: R.map((r) => (r.phase === phase ? val : null)), borderColor: color, borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0, spanGaps: false,
  });
  upsertChart("chPhase", {
    type: "line",
    data: { labels, datasets: [
      { label: "Cumulative phase profit / acct", data: R.map((r) => r.phase_cum), borderColor: acc, backgroundColor: acc + "22", fill: true, pointRadius: 2, tension: 0, segment: { borderDash: dashFrom } },
      refLine("Eval target", s.eval_target, violet, "Eval"),
      refLine("Buffer", s.buffer_required, amber, "Funded"),
      refLine("Lock threshold", s.lock_threshold, green, "Funded"),
    ] },
    options: baseOpts(),
  });

  upsertChart("chFleet", {
    type: "bar",
    data: { labels, datasets: [{
      label: "Fleet P&L", data: R.map((r) => r.fleet_pnl),
      backgroundColor: R.map((r) => (r.fleet_pnl >= 0 ? green : red) + (r.is_actual ? "" : "66")),
    }] },
    options: baseOpts({ plugins: { ...baseOpts().plugins, legend: { display: false } } }),
  });
}

// ---------- daily table ----------
function renderDaily() {
  const focus = document.activeElement;
  const fKey = focus?.dataset?.key, fDate = focus?.dataset?.date, fVal = focus?.value, fSel = focus?.selectionStart;

  const s = S.settings;
  const head = ["Day", "Date", "Planned Net/Acct", "Actual Net/Acct", "Effective P&L", `Fleet P&L (${S.fleet.accounts})`,
    "Phase", "Cum. Phase Profit", "Eval/Buffer Remaining", "Buffer Lock Status",
    `Tradeify (${s.tdy_accounts}×) Net`, `MFFU (${s.mffu_accounts}×) Net`, "Total Net Payout", `Tax ${pct(s.tax_rate)}`, "Cum. Net", "Rules", "Notes"];
  const l = new Set(["Date", "Phase", "Buffer Lock Status", "Notes", "Rules"]);
  let html = `<thead><tr>${head.map((h) => `<th class="${l.has(h) ? "l" : ""}">${h}</th>`).join("")}</tr></thead><tbody>`;
  let prevPhase = null;
  for (const r of S.rows) {
    const rc = [r.is_actual ? "actual" : "", r.loss_breach ? "breach" : "", prevPhase && prevPhase !== r.phase ? "phase-start" : ""].join(" ");
    prevPhase = r.phase;
    const gross = (g) => (g > 0 ? `<div class="dim" style="font-size:11px">${money(g)}/acct gross</div>` : "");
    html += `<tr class="${rc}">
      <td class="num">${r.day_num}</td>
      <td class="l">${r.weekday} ${shortDate(r.date)}${r.holiday_adjacent ? '<span class="tag">holiday-adj</span>' : ""}</td>
      <td class="num"><input type="number" step="1" data-key="planned" data-date="${r.date}" value="${r.planned}"></td>
      <td class="num"><input type="number" step="1" class="actual-in" data-key="actual" data-date="${r.date}" value="${r.actual ?? ""}" placeholder="—"></td>
      <td class="num ${cls(r.effective)}">${m2(r.effective)}${r.loss_breach ? ' <span class="badge b-breach">BREACH</span>' : ""}</td>
      <td class="num ${cls(r.fleet_pnl)}">${money(r.fleet_pnl)}</td>
      <td class="l">${r.phase === "Eval" ? "Eval" : r.funded_day <= s.buffer_days ? `Buffer ${r.funded_day}/${s.buffer_days}` : "Sim Funded · payouts"}</td>
      <td class="num">${m2(r.phase_cum)}</td>
      <td class="num">${r.remaining > 0 ? m2(r.remaining) : '<span class="dim">$0.00</span>'}</td>
      <td class="l">${badge(r.status)}</td>
      <td class="num ${cls(r.tdy_net)}">${r.tdy_net ? m2(r.tdy_net) : '<span class="dim">–</span>'}${gross(r.tdy_gross_per_acct)}</td>
      <td class="num ${cls(r.mffu_net)}">${r.mffu_net ? m2(r.mffu_net) : '<span class="dim">–</span>'}${gross(r.mffu_gross_per_acct)}</td>
      <td class="num ${cls(r.total_net)}"><b>${r.total_net ? m2(r.total_net) : "–"}</b></td>
      <td class="num">${r.tax_reserve ? m2(r.tax_reserve) : "–"}</td>
      <td class="num">${money(r.cum_net)}</td>
      <td class="l"><a href="#" data-rules="${r.date}">${r.rules_done}/${r.rules_total}</a></td>
      <td class="l"><input class="note" data-key="notes" data-date="${r.date}" value="${esc(r.notes)}" placeholder="notes"></td>
    </tr>`;
  }
  const sum = (k) => S.rows.reduce((a, r) => a + r[k], 0);
  html += `</tbody><tfoot><tr><td></td><td class="l">TOTAL</td><td></td><td></td>
    <td class="num">${m2(sum("effective"))}</td><td class="num">${money(sum("fleet_pnl"))}</td><td></td><td></td><td></td><td></td>
    <td class="num">${m2(sum("tdy_net"))}</td><td class="num">${m2(sum("mffu_net"))}</td><td class="num">${m2(sum("total_net"))}</td>
    <td class="num">${m2(sum("tax_reserve"))}</td><td></td><td></td><td></td></tr></tfoot>`;
  $("#dailyTable").innerHTML = html;

  if (fKey && fDate) {   // keep focus/caret while typing
    const el = $(`#dailyTable input[data-key="${fKey}"][data-date="${fDate}"]`);
    if (el) { el.value = fVal; el.focus(); try { el.setSelectionRange(fSel, fSel); } catch (_) {} }
  }
}

const pending = {};
function onDailyInput(e) {
  const el = e.target;
  if (!el.matches("input[data-key]")) return;
  const { key, date } = el.dataset;
  let val = el.value;
  if (key !== "notes") {
    if (val.trim() === "") val = key === "actual" ? null : 0;
    else if (isNaN(Number(val))) { el.classList.add("invalid"); return; }
    else val = Number(val);
  }
  el.classList.remove("invalid");
  clearTimeout(pending[key + date]);
  pending[key + date] = setTimeout(async () => {
    setState(await api("PUT", `/api/days/${date}`, { [key]: val }));
  }, key === "notes" ? 500 : 180);
}

// ---------- costs & copier ----------
function renderCosts() {
  const cs = S.cost_summary, s = S.settings;
  const card = (lbl, val, foot, color, c = "") =>
    `<div class="kpi" style="--c:${color}"><div class="lbl">${lbl}</div><div class="val ${c}">${val}</div><div class="foot">${foot}</div></div>`;
  const evalSpend = S.costs.filter((c) => c.category === "Evaluation").reduce((a, c) => a + c.total, 0);
  const copier = S.costs.filter((c) => c.category === "Copier").reduce((a, c) => a + c.total, 0);
  $("#costKpis").innerHTML = [
    card("Evaluation spend", m2(evalSpend), "Tradeify $329 + MFFU 2 × $87", css("--accent")),
    card("Copier spend", m2(copier), "Tradesyncer Pro $99/mo", css("--violet")),
    card("Total outlay", m2(cs.total), "evals + copier to date", css("--amber")),
    card("Prop reserve cushion left", m2(cs.reserve_remaining), `of ${money(cs.prop_allocation)} allocation`, cs.reserve_remaining >= 0 ? css("--green") : css("--red"), cls(cs.reserve_remaining)),
    card("Personal take-home (untouched)", m2(cs.personal_take_home), `from ${money(cs.apex_payout_source)} Apex PA payout`, css("--accent2")),
  ].join("");

  $("#flow").innerHTML = `
    <div class="step"><span>Apex PA payout</span><b>${m2(cs.apex_payout_source)}</b></div>
    <div class="step indent good"><span>Personal take-home (never touched)</span><b>${m2(cs.personal_take_home)}</b></div>
    <div class="step indent"><span>Prop allocation</span><b>${m2(cs.prop_allocation)}</b></div>
    ${S.costs.map((c) => `<div class="step indent2"><span>− ${esc(c.description)}</span><b class="neg">${m2(-c.total)}</b></div>`).join("")}
    <div class="step indent ${cs.reserve_remaining >= 0 ? "good" : "warn"}"><span>Remaining prop reserve cushion</span><b class="${cls(cs.reserve_remaining)}">${m2(cs.reserve_remaining)}</b></div>`;

  $("#apexCtx").innerHTML = `<div class="ctxgrid">
    <span>Apex PA pace (context only)</span><b>~${money(s.apex_pa_daily_pace)}/day</b>
    <span>Apex PA copy group</span><b>Group A (Conn 1–2)</b>
    <span>25k fleet copy group</span><b>Group B (Conn 3–4)</b>
    <span>25k fleet daily target</span><b>${money(S.fleet.daily_target)}/day</b>
    <span>Included in 25k P&amp;L / payout math?</span><b class="neg">No</b>
  </div>
  <p class="hint" style="margin-top:10px">To track Apex PA, keep it in its own ledger. The ${money(cs.apex_payout_source)} payout shows up here only as the funding source.</p>`;

  $("#costTable").innerHTML = `<thead><tr><th class="l">Date</th><th class="l">Category</th><th class="l">Description</th><th>Qty</th><th>Unit</th><th>Total</th><th></th></tr></thead><tbody>
    ${S.costs.map((c) => `<tr>
      <td class="l"><input type="date" data-cost="${c.id}" data-f="date" value="${esc(c.date)}"></td>
      <td class="l"><input data-cost="${c.id}" data-f="category" value="${esc(c.category)}" style="width:110px"></td>
      <td class="l"><input data-cost="${c.id}" data-f="description" value="${esc(c.description)}" style="width:380px"></td>
      <td class="num"><input type="number" step="1" data-cost="${c.id}" data-f="qty" value="${c.qty}" class="sm"></td>
      <td class="num"><input type="number" step="0.01" data-cost="${c.id}" data-f="unit_cost" value="${c.unit_cost}" class="sm"></td>
      <td class="num">${m2(c.total)}</td>
      <td><button class="btn ghost danger xs" data-del="${c.id}">✕</button></td></tr>`).join("")}
    </tbody><tfoot><tr><td></td><td></td><td class="l">Total · reserve left ${m2(cs.reserve_remaining)}</td><td></td><td></td><td class="num">${m2(cs.total)}</td><td></td></tr></tfoot>`;

  renderArch();
  $("#connTable").innerHTML = `<thead><tr><th>Conn</th><th class="l">Label</th><th>Accounts</th><th class="l">Copy group</th><th class="l">Role</th></tr></thead><tbody>
    ${S.connections.map((c) => `<tr><td class="num">${c.slot}</td>
      <td class="l"><input data-conn="${c.slot}" data-f="label" value="${esc(c.label)}" style="width:220px"></td>
      <td class="num"><input type="number" min="1" data-conn="${c.slot}" data-f="accounts" value="${c.accounts}" class="sm"></td>
      <td class="l"><input data-conn="${c.slot}" data-f="copy_group" value="${esc(c.copy_group)}" style="width:200px"></td>
      <td class="l"><input data-conn="${c.slot}" data-f="role" value="${esc(c.role)}" style="width:240px"></td></tr>`).join("")}</tbody>`;
}

function renderArch() {
  const groups = {};
  for (const c of S.connections) (groups[c.copy_group] ||= []).push(c);
  const names = Object.keys(groups).sort();
  const connBox = (c, gIdx) => {
    let accts = "";
    for (let i = 1; i <= c.accounts; i++) {
      const lead = (c.role || "").toLowerCase().startsWith("leader") && i === 1;
      accts += `<span class="acct ${lead ? "lead" : ""}">${lead ? "★ " : ""}#${i}</span>`;
    }
    return `<div class="conn"><div class="slot">CONN ${c.slot}</div><div><b>${esc(c.label)}</b></div>
      <div class="dim" style="font-size:12px">${esc(c.role)}</div><div class="acc">${accts}</div></div>`;
  };
  const groupBox = (name, i) => `<div class="group ${i === 0 ? "a" : "b"}"><h4>${esc(name)}</h4>
    ${groups[name].map((c, j) => (j ? '<div class="arrow">▼ copies to</div>' : "") + connBox(c, i)).join("")}
    <div class="hint" style="margin:8px 0 0">${groups[name].reduce((a, c) => a + c.accounts, 0)} account(s) · ${groups[name].length} connection(s)</div></div>`;
  $("#arch").innerHTML = names.length >= 2
    ? groupBox(names[0], 0) + `<div class="wall">ISOLATED · NO COPY</div>` + names.slice(1).map((n) => groupBox(n, 1)).join("")
    : names.map((n, i) => groupBox(n, i)).join("");
}

// ---------- rulebook ----------
function renderRules() {
  const sel = $("#ruleDay");
  sel.innerHTML = S.rows.map((r) => `<option value="${r.date}" ${r.date === ruleDay ? "selected" : ""}>Day ${r.day_num} · ${r.weekday} ${shortDate(r.date)}</option>`).join("");
  const row = S.rows.find((r) => r.date === ruleDay);
  const done = S.checklist[ruleDay] || {};
  const items = S.checklist_items.filter((it) => !it.holiday_only || row.holiday_adjacent);
  $("#ruleBadge").innerHTML = `${badge(row.status)} &nbsp; ${row.rules_done}/${row.rules_total} rules checked` +
    (row.holiday_adjacent ? ' · <b class="tag">holiday-adjacent: 9:30–11:00 ET focus</b>' : "");
  $("#checklist").innerHTML = items.map((it) => `<li><input type="checkbox" id="ck_${it.key}" data-item="${it.key}" ${done[it.key] ? "checked" : ""}>
    <label for="ck_${it.key}">${esc(it.label)}</label></li>`).join("");

  $("#heat").innerHTML = S.rows.map((r) => {
    const p = r.rules_total ? r.rules_done / r.rules_total : 0;
    const color = p === 1 ? css("--green") : p > 0 ? css("--amber") : css("--line");
    return `<div class="cell ${r.date === ruleDay ? "sel" : ""}" data-day="${r.date}" style="border-left:4px solid ${color}">
      <div class="d">${r.weekday} ${shortDate(r.date)}</div><div class="p">${Math.round(p * 100)}%</div></div>`;
  }).join("");

  const x = S.execution, s = S.settings;
  $("#bracketTable").innerHTML = `<thead><tr><th class="l">Leg</th><th>Points</th><th>Gross ($${x.dollars_per_point}/pt)</th><th>Net of comm.</th></tr></thead><tbody>
    <tr><td class="l">Stop loss</td><td class="num">−${s.stop_pts}</td><td class="num neg">${m2(x.stop_gross)}</td><td class="num neg">${m2(x.stop_net)}</td></tr>
    <tr><td class="l">Auto-breakeven trigger</td><td class="num">+${s.breakeven_trigger_pts}</td><td class="num">${m2(x.be_trigger_unrealized)} unrealized</td><td class="num">moves stop to +${s.breakeven_offset_pts} pt (${m2(x.be_lock_net)})</td></tr>
    <tr><td class="l">Take profit</td><td class="num">+${s.take_profit_pts}</td><td class="num pos">${m2(x.tp_gross)}</td><td class="num pos">${m2(x.tp_net)}</td></tr>
    <tr><td class="l">Reward : risk</td><td class="num">${x.rr.toFixed(2)} R</td><td class="num" colspan="2">Tick = ${m2(x.tick_value)}/contract · commission RT ${m2(x.commission_rt)} (${s.contracts} MNQ) ⚠</td></tr></tbody>`;
  $("#sizingTable").innerHTML = `<thead><tr><th>MNQ</th><th>$/pt</th><th>Stop (net)</th><th>TP (net)</th><th>Pts for ${money(s.planned_net_per_acct)} net</th></tr></thead><tbody>
    ${x.sizing_table.map((z) => `<tr ${z.contracts === s.contracts ? 'style="font-weight:700"' : ""}><td class="num">${z.contracts}${z.contracts === s.contracts ? " ★" : ""}</td>
      <td class="num">${m2(z.per_point)}</td><td class="num neg">${m2(z.stop)}</td><td class="num pos">${m2(z.tp)}</td><td class="num">${z.pts_for_target.toFixed(1)}</td></tr>`).join("")}</tbody>`;
}

// ---------- settings ----------
const SETTINGS_GROUPS = [
  ["Daily plan", [["planned_net_per_acct", "Planned net / acct"], ["daily_max_loss", "Daily max loss / acct"], ["gross_target_low", "Gross target low"], ["gross_target_high", "Gross target high"]]],
  ["Phases", [["eval_target", "Eval target / acct"], ["buffer_days", "Buffer-building days"], ["consistency_limit_pct", "Consistency limit % ⚠"], ["buffer_required", "Funded buffer"], ["lock_threshold", "Lock threshold"], ["lock_floor", "Locked floor"], ["starting_balance", "Starting balance"]]],
  ["Tradeify Select Daily", [["tdy_accounts", "Accounts"], ["tdy_min_withdrawal", "Min withdrawal"], ["tdy_split", "Profit split (0–1)"]]],
  ["MFFU Rapid EOD", [["mffu_accounts", "Accounts"], ["mffu_min_withdrawal", "Min withdrawal"], ["mffu_split", "Profit split (0–1)"]]],
  ["Tax & capital", [["tax_rate", "Tax reserve rate (0–1)"], ["apex_payout_source", "Apex PA payout"], ["personal_take_home", "Personal take-home"], ["prop_allocation", "Prop allocation"], ["apex_pa_daily_pace", "Apex PA pace (context)"]]],
  ["MNQ execution", [["mnq_point_value", "$ / point"], ["contracts", "Contracts"], ["contracts_min", "Min contracts"], ["contracts_max", "Max contracts"], ["commission_rt_per_contract", "Comm. RT / contract ⚠"], ["stop_pts", "Stop pts"], ["breakeven_trigger_pts", "BE trigger pts"], ["breakeven_offset_pts", "BE offset pts"], ["take_profit_pts", "Take profit pts"]]],
];
function renderSettings() {
  if (document.activeElement?.closest?.("#settingsForm")) return; // don't clobber while editing
  $("#settingsGrid").innerHTML = SETTINGS_GROUPS.map(([g, fields]) => `<fieldset><legend>${g}</legend>
    ${fields.map(([k, l]) => `<label>${l}<input type="number" step="any" name="${k}" value="${S.settings[k]}"></label>`).join("")}</fieldset>`).join("");
}

// ---------- simulator ----------
async function runSim(e) {
  e?.preventDefault();
  const f = new FormData($("#simForm"));
  const wr = String(f.get("win_rates")).split(/[,\s]+/).filter(Boolean).map(Number).filter((v) => v >= 0 && v <= 100).map((v) => v / 100);
  if (!wr.length) return toast("Enter at least one win rate");
  const res = await api("POST", "/api/simulate", {
    win_rates: wr, trading_days: +f.get("trading_days"), avg_win: +f.get("avg_win"), avg_loss: +f.get("avg_loss"), runs: +f.get("runs"),
  });
  $("#simTable").innerHTML = `<thead><tr><th>Win rate</th><th>EV/day/acct</th><th>P(eval pass)</th><th>P(lock)</th><th>P(any payout)</th><th>Median 1st payout</th><th>Net payout p10 · median · p90</th><th>Take-home (after tax &amp; costs), median</th></tr></thead><tbody>
    ${res.map((r) => `<tr><td class="num"><b>${pct(r.win_rate, 0)}</b></td><td class="num ${cls(r.expected_day_ev)}">${money(r.expected_day_ev)}</td>
      <td class="num">${pct(r.p_eval_pass, 0)}</td><td class="num">${pct(r.p_buffer_lock, 0)}</td><td class="num">${pct(r.p_any_payout, 0)}</td>
      <td class="num">${r.median_first_payout_day ? "Day " + Math.round(r.median_first_payout_day) : "–"}</td>
      <td class="num">${money(r.net_payout.p10)} · <b>${money(r.net_payout.median)}</b> · ${money(r.net_payout.p90)}</td>
      <td class="num ${cls(r.take_home_after_costs.median)}"><b>${money(r.take_home_after_costs.median)}</b></td></tr>`).join("")}</tbody>`;
  const acc = css("--accent"), green = css("--green");
  upsertChart("chSim", {
    type: "bar",
    data: { labels: res.map((r) => pct(r.win_rate, 0)), datasets: [
      { label: "p10 net payout", data: res.map((r) => r.net_payout.p10), backgroundColor: acc + "55" },
      { label: "Median net payout", data: res.map((r) => r.net_payout.median), backgroundColor: acc },
      { label: "Median take-home", data: res.map((r) => r.take_home_after_costs.median), backgroundColor: green },
    ] },
    options: baseOpts(),
  });
}

// ---------- events ----------
function bind() {
  $$(".tab").forEach((b) => b.addEventListener("click", () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
    try { localStorage.setItem("tab", b.dataset.tab); } catch (_) {}
    if (b.dataset.tab === "dashboard") Object.values(charts).forEach((c) => c.resize());
  }));
  $("#viewSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    view = b.dataset.view; $$("#viewSeg button").forEach((x) => x.classList.toggle("on", x === b)); renderKpis();
  });
  $("#dailyTable").addEventListener("input", onDailyInput);
  $("#dailyTable").addEventListener("click", (e) => {
    const a = e.target.closest("[data-rules]"); if (!a) return;
    e.preventDefault(); ruleDay = a.dataset.rules; renderRules(); $('.tab[data-tab="rules"]').click();
  });
  $("#planAllBtn").addEventListener("click", async () => { setState(await api("POST", "/api/days/plan-all", { planned: +$("#planAllVal").value })); toast("Planned values updated"); });
  $("#clearActBtn").addEventListener("click", async () => {
    if (!confirm("Clear every actual P&L entry for December?")) return;
    setState(await api("POST", "/api/days/clear-actuals")); toast("Actuals cleared");
  });
  $("#costTable").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.cost) return;
    setState(await api("PUT", `/api/costs/${el.dataset.cost}`, { [el.dataset.f]: el.value }));
  });
  $("#costTable").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-del]"); if (!b) return;
    if (!confirm("Delete this cost row?")) return;
    setState(await api("DELETE", `/api/costs/${b.dataset.del}`));
  });
  $("#costForm").addEventListener("submit", async (e) => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    setState(await api("POST", "/api/costs", f)); e.target.reset(); toast("Cost added");
  });
  $("#connTable").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.conn) return;
    setState(await api("PUT", `/api/connections/${el.dataset.conn}`, { [el.dataset.f]: el.value }));
  });
  $("#ruleDay").addEventListener("change", (e) => { ruleDay = e.target.value; renderRules(); });
  $("#heat").addEventListener("click", (e) => { const c = e.target.closest("[data-day]"); if (c) { ruleDay = c.dataset.day; renderRules(); } });
  $("#checklist").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.item) return;
    setState(await api("PUT", `/api/checklist/${ruleDay}`, { item: el.dataset.item, checked: el.checked }));
  });
  $("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)]));
    document.activeElement?.blur();
    setState(await api("PUT", "/api/settings", body)); toast("Settings saved, all values recalculated"); runSim();
  });
  $("#simForm").addEventListener("submit", runSim);
  $("#themeBtn").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = cur;
    try { localStorage.setItem("theme", cur); } catch (_) {}
    setState(S); runSim();
  });
}

(async function init() {
  let theme = null, tab = null;
  try { theme = localStorage.getItem("theme"); tab = localStorage.getItem("tab"); } catch (_) {}
  if (!theme && window.matchMedia("(prefers-color-scheme: light)").matches) theme = "light";
  if (theme) document.documentElement.dataset.theme = theme;
  bind();
  setState(await api("GET", "/api/state"));
  runSim();
  if (tab) $(`.tab[data-tab="${tab}"]`)?.click();
})();
