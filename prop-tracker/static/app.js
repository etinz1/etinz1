/* Prop Trading Journal: frontend. All math comes from the server; this file only renders and records. */
"use strict";

let S = null;          // full state
let R = null;          // dashboard report
const rp = { kind: "month", anchor: new Date().toISOString().slice(0, 10), group: "all" };
let planView = "projected";
let ruleDay = null;
let taxYear = null;
let jMode = "group";
let editEntry = null, editPayout = null;
let netDirty = false;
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
const pct = (v, d = 0) => (v === null || v === undefined ? "–" : (v * 100).toFixed(d) + "%");
const sd = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "–");
const sdy = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "–");
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const todayIso = () => new Date().toISOString().slice(0, 10);
const acctName = (id) => S.accounts.find((a) => a.id === +id)?.name || "?";
const num = (v) => (v === "" || v === null || v === undefined ? null : Number(v));

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 1800);
}

async function api(method, url, body) {
  if (url.startsWith("/api/") && !url.startsWith("/api/report") && taxYear) url += (url.includes("?") ? "&" : "?") + "tax_year=" + taxYear;
  const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { toast("⚠ " + (data.error || r.status)); throw new Error(data.error || r.status); }
  return data;
}
async function mutate(method, url, body, msg) {
  S = await api(method, url, body);
  renderAll();
  await loadReport();
  if (msg) toast(msg);
}
async function loadReport() {
  R = await api("GET", `/api/report?kind=${rp.kind}&anchor=${rp.anchor}&group=${encodeURIComponent(rp.group)}`);
  renderDashboard();
}

function options(list, selected, labelFn = (x) => x, valFn = (x) => x) {
  return list.map((x) => `<option value="${esc(valFn(x))}" ${String(valFn(x)) === String(selected) ? "selected" : ""}>${esc(labelFn(x))}</option>`).join("");
}
function setOptions(sel, html) { const v = sel.value; sel.innerHTML = html; if ([...sel.options].some((o) => o.value === v)) sel.value = v; }

const kpi = (lbl, val, foot, color, c = "") =>
  `<div class="kpi" style="--c:${color}"><div class="lbl">${lbl}</div><div class="val ${c}">${val}</div><div class="foot">${foot}</div></div>`;
const riskBadge = (r) => `<span class="badge b-${r}">${r}</span>`;

// ---------- charts ----------
function baseOpts(extra = {}) {
  const grid = css("--line"), txt = css("--muted");
  return {
    responsive: true, maintainAspectRatio: false, animation: { duration: 200 },
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { labels: { color: txt, boxWidth: 12, boxHeight: 12 } },
      tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${money(c.parsed.y ?? c.parsed)}` } } },
    scales: { x: { ticks: { color: txt, maxRotation: 0, autoSkip: true }, grid: { display: false } },
      y: { ticks: { color: txt, callback: (v) => money(v) }, grid: { color: grid } } },
    ...extra,
  };
}
function upsertChart(id, cfg) { if (charts[id]) charts[id].destroy(); charts[id] = new Chart(document.getElementById(id), cfg); }
const C = () => ({ green: css("--green"), red: css("--red"), acc: css("--accent"), acc2: css("--accent2"), amber: css("--amber"), violet: css("--violet"), muted: css("--muted") });

// ---------- render all ----------
function renderAll() {
  if (!ruleDay) ruleDay = S.plan.rows.find((r) => r.date >= todayIso())?.date || S.plan.rows[0].date;
  renderHeader(); renderJournal(); renderAccounts(); renderPayouts(); renderTax(); renderCosts(); renderPlan(); renderRules(); renderSettings();
}

function renderHeader() {
  const st = S.account_states;
  const active = st.filter((a) => a.status === "active");
  const bal = active.reduce((x, a) => x + a.balance, 0);
  $("#fleetLine").textContent = `${active.length} active accounts · ${st.filter((a) => a.status === "pending").length} pending · ` +
    `combined balance ${money(bal)} · tax reserve rule ${pct(S.settings.tax_rate, 1)}`;
  setOptions($("#groupSel"), `<option value="all">All accounts</option>` + options(S.lists.groups, rp.group));
}

// ================= DASHBOARD =================
function renderDashboard() {
  if (!R || !S) return;
  const st = R.stats, c = C();
  $("#periodLabel").textContent = R.label;
  $$("#kindSeg button").forEach((b) => b.classList.toggle("on", b.dataset.kind === rp.kind));
  $("#prevP").disabled = $("#nextP").disabled = rp.kind === "all";

  // alerts
  const al = [];
  for (const a of S.account_states) {
    if (a.risk === "BLOWN") al.push(["danger", `<b>${esc(a.name)}</b> appears to have hit its drawdown floor (est.${a.blown_on ? " on " + sd(a.blown_on) : ""}). Confirm on the firm dashboard.`]);
    else if (a.risk === "DANGER") al.push(["danger", `<b>${esc(a.name)}</b> is in DANGER: only ${money(a.cushion)} cushion (${a.stopouts.toFixed(1)} stop-outs). Stop trading it or cut size.`]);
    else if (a.risk === "CAUTION") al.push(["warn", `<b>${esc(a.name)}</b> is in CAUTION: ${money(a.cushion)} cushion (${a.stopouts.toFixed(1)} stop-outs). Trade 2 MNQ max.`]);
    if (a.needs_setup) al.push(["warn", `<b>${esc(a.name)}</b>: enter its current balance and highest balance in <a href="#" data-goto="accounts">Accounts</a> so the drawdown floor is right.`]);
  }
  const elig = S.account_states.filter((a) => a.eligible);
  if (elig.length) al.push(["good", `<b>${elig.length} account(s) eligible for payout</b>, ${money(elig.reduce((x, a) => x + a.withdrawable, 0))} gross available. <a href="#" data-goto="payouts">Record payouts →</a>`]);
  const next = S.tax.periods.find((p) => p.due_date >= todayIso() && p.remaining > 0.5);
  if (next) al.push(["info", `<b>Next estimated tax payment:</b> ~${money(next.remaining)} due ${sdy(next.due_date)} (${esc(next.label)}). Federal ${money(next.est_due_federal - next.paid_federal)} · Oklahoma ${money(next.est_due_oklahoma - next.paid_oklahoma)}.`]);
  $("#alerts").innerHTML = al.map(([k, h]) => `<div class="alert ${k}">${h}</div>`).join("");

  $("#tradeKpis").innerHTML = [
    kpi("Net P&L", money(st.net_pnl), `gross ${money(st.gross_pnl)} · comm. ${money(st.commissions)}`, c.acc, cls(st.net_pnl)),
    kpi("Trading days", `${st.trading_days}`, `${st.green_days} green / ${st.red_days} red · ${st.account_days} account-days`, c.muted),
    kpi("Day win rate", pct(st.day_win_rate), `account-days ${st.account_green}G / ${st.account_red}R`, c.green),
    kpi("Trade win rate", pct(st.trade_win_rate), `${st.wins}W / ${st.losses}L of ${st.trades} trades`, c.green),
    kpi("Profit factor", st.profit_factor === null ? (st.account_green ? "∞" : "–") : st.profit_factor.toFixed(2), "gross green ÷ gross red (account-days)", c.violet),
    kpi("Avg green / red day", `${money(st.avg_green_day)} / ${money(st.avg_red_day)}`, "all selected accounts combined", c.acc2),
    kpi("Best / worst day", `${money(st.best_day)} / ${money(st.worst_day)}`, `worst red streak: ${st.worst_red_streak} day(s)`, c.amber),
    kpi("Max drawdown", money(st.max_drawdown), `loss-limit breaches: ${st.loss_breaches} · rules ${pct(st.rule_adherence)}`, st.max_drawdown < 0 ? c.red : c.muted, cls(st.max_drawdown)),
  ].join("");
  $("#cashKpis").innerHTML = [
    kpi("Payouts received (net)", money(st.payouts_net), `${st.payouts_count} payout(s) · gross ${money(st.payouts_gross)}`, c.green, "pos"),
    kpi("Payouts pending", money(st.payouts_pending_net), `${st.payouts_pending_count} requested, not yet received`, c.acc),
    kpi("Expenses paid", money(st.expenses_paid), `${money(st.expenses_deductible)} deductible · ${money(st.expenses_planned)} planned`, c.amber),
    kpi("Net cash", money(st.net_cash), "payouts − expenses", c.acc2, cls(st.net_cash)),
    kpi(`Save for taxes (${pct(S.settings.tax_rate, 1)})`, money(st.tax_reserve), "reserve rule on payouts received", c.red),
    kpi("Est. tax on profit", money(st.est_tax_on_profit), "after deductible expenses (estimate)", c.violet),
    kpi("Safe to spend", money(st.safe_to_spend), "payouts − tax reserve", c.green, cls(st.safe_to_spend)),
    kpi("After-tax take-home", money(st.after_tax_take_home), "payouts − tax reserve − expenses", c.green, cls(st.after_tax_take_home)),
  ].join("");

  const eq = st.equity;
  upsertChart("chEquity", { type: "line", data: { labels: eq.map((e) => sd(e.date)), datasets: [
    { label: "Cumulative net P&L", data: eq.map((e) => e.cum), borderColor: c.acc, backgroundColor: c.acc + "22", fill: true, tension: .2, pointRadius: 2 },
  ] }, options: baseOpts() });
  const bd = R.breakdown;
  $("#bdHint").textContent = { week: "Per day", month: "Per week", quarter: "Per month", year: "Per month", all: "Per month" }[rp.kind] + ": net P&L (bars) and payouts received (line).";
  upsertChart("chBreak", { type: "bar", data: { labels: bd.map((b) => b.label), datasets: [
    { label: "Net P&L", data: bd.map((b) => b.net_pnl), backgroundColor: bd.map((b) => (b.net_pnl >= 0 ? c.green : c.red)) },
    { label: "Payouts (net)", data: bd.map((b) => b.payouts_net), type: "line", borderColor: c.violet, pointRadius: 3 },
  ] }, options: baseOpts() });
  upsertChart("chCash", { type: "bar", data: { labels: bd.map((b) => b.label), datasets: [
    { label: "Payouts received", data: bd.map((b) => b.payouts_net), backgroundColor: c.green },
    { label: "Expenses", data: bd.map((b) => -b.expenses_paid), backgroundColor: c.amber },
    { label: "Tax to set aside", data: bd.map((b) => -b.tax_reserve), backgroundColor: c.red },
  ] }, options: baseOpts() });
  const cats = Object.entries(st.expenses_by_category);
  const pal = [c.acc, c.acc2, c.violet, c.amber, c.green, c.red, c.muted];
  upsertChart("chExp", { type: "doughnut", data: { labels: cats.length ? cats.map((x) => x[0]) : ["No paid expenses"],
    datasets: [{ data: cats.length ? cats.map((x) => x[1]) : [1], backgroundColor: cats.length ? cats.map((_, i) => pal[i % pal.length]) : [css("--line")], borderWidth: 0 }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right", labels: { color: c.muted } },
      tooltip: { callbacks: { label: (x) => `${x.label}: ${cats.length ? money(x.parsed) : "–"}` } } } } });

  $("#bdTable").innerHTML = `<thead><tr><th class="l">Period</th><th>Net P&amp;L</th><th>Days</th><th>G/R</th><th>Best</th><th>Worst</th><th>Max DD</th><th>Trades W/L</th><th>Payouts (net)</th><th>Pending</th><th>Expenses</th><th>Tax reserve</th><th>Safe to spend</th><th>After-tax take-home</th></tr></thead><tbody>
    ${bd.map((b) => `<tr><td class="l">${esc(b.label)}</td><td class="num ${cls(b.net_pnl)}">${money(b.net_pnl)}</td><td class="num">${b.trading_days}</td>
      <td class="num">${b.green_days}/${b.red_days}</td><td class="num">${money(b.best_day)}</td><td class="num">${money(b.worst_day)}</td><td class="num ${cls(b.max_drawdown)}">${money(b.max_drawdown)}</td>
      <td class="num">${b.wins}/${b.losses}</td><td class="num pos">${money(b.payouts_net)}</td><td class="num">${money(b.payouts_pending_net)}</td><td class="num">${money(b.expenses_paid)}</td>
      <td class="num">${money(b.tax_reserve)}</td><td class="num">${money(b.safe_to_spend)}</td><td class="num ${cls(b.after_tax_take_home)}"><b>${money(b.after_tax_take_home)}</b></td></tr>`).join("")}
    </tbody><tfoot><tr><td class="l">TOTAL</td><td class="num ${cls(st.net_pnl)}">${money(st.net_pnl)}</td><td class="num">${st.trading_days}</td><td class="num">${st.green_days}/${st.red_days}</td>
      <td class="num">${money(st.best_day)}</td><td class="num">${money(st.worst_day)}</td><td class="num">${money(st.max_drawdown)}</td><td class="num">${st.wins}/${st.losses}</td>
      <td class="num">${money(st.payouts_net)}</td><td class="num">${money(st.payouts_pending_net)}</td><td class="num">${money(st.expenses_paid)}</td><td class="num">${money(st.tax_reserve)}</td>
      <td class="num">${money(st.safe_to_spend)}</td><td class="num">${money(st.after_tax_take_home)}</td></tr></tfoot>`;

  const ba = Object.entries(st.by_account).map(([id, v]) => ({ id: +id, ...v })).sort((a, b) => acctName(a.id).localeCompare(acctName(b.id), undefined, { numeric: true }));
  $("#byAcct").innerHTML = `<thead><tr><th class="l">Account</th><th>Net P&amp;L</th><th>Days</th><th>G/R</th><th>Comm.</th><th>Payouts (net)</th></tr></thead><tbody>
    ${ba.length ? ba.map((v) => `<tr><td class="l">${esc(acctName(v.id))}</td><td class="num ${cls(v.net)}">${money(v.net)}</td><td class="num">${v.days}</td><td class="num">${v.green}/${v.red}</td>
      <td class="num">${money(v.commissions)}</td><td class="num">${money(v.payouts_net)}</td></tr>`).join("") : `<tr><td colspan="6" class="l dim">Nothing recorded in this period yet.</td></tr>`}</tbody>`;

  $("#healthStrip").innerHTML = S.account_states.map((a) => `<div class="hcell r-${a.risk}" data-acct="${a.id}">
    <div class="n">${esc(a.name)} ${riskBadge(a.risk)}</div><div class="l">${esc(a.label)}</div>
    <div class="v">${money(a.balance)}</div><div class="l">cushion ${money(a.cushion)} · ${a.stopouts.toFixed(1)} stops</div></div>`).join("");
}

// ================= JOURNAL =================
function activeIn(group) { return S.account_states.filter((a) => a.group_name === group && a.status === "active"); }

function renderJournal() {
  const f = $("#jForm");
  f.classList.toggle("mode-group", jMode === "group"); f.classList.toggle("mode-single", jMode === "single");
  $$("#jModeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.mode === jMode));
  setOptions($("#jGroup"), options(S.lists.groups, $("#jGroup").value || S.lists.groups[0]));
  setOptions($("#jAccount"), options(S.accounts, "", (a) => `${a.name} (${a.firm} ${a.program})${a.status !== "active" ? " – " + a.status : ""}`, (a) => a.id));
  setOptions($("#jSession"), `<option value="">–</option>` + options(S.lists.sessions, ""));
  if (!f.date.value) f.date.value = defaultLogDate();
  renderAcctChecks();
  setOptions($("#fAcct"), `<option value="">All accounts</option>` + options(S.accounts, "", (a) => a.name, (a) => a.id));
  setOptions($("#fGroup"), `<option value="">All groups</option>` + options(S.lists.groups, ""));
  renderJTable();
  jPreview();
}
function defaultLogDate() {
  const d = new Date(); const iso = d.toISOString().slice(0, 10);
  return iso < "2026-12-01" ? "2026-12-01" : iso;
}
function renderAcctChecks() {
  const g = $("#jGroup").value;
  const prev = new Set($$("#jAcctChecks input:not(:checked)").map((i) => i.value));
  $("#jAcctChecks").innerHTML = S.account_states.filter((a) => a.group_name === g).map((a) => {
    const usable = a.status === "active" && a.risk !== "BLOWN";
    return `<label><input type="checkbox" value="${a.id}" ${usable && !prev.has(String(a.id)) ? "checked" : ""} ${usable ? "" : "disabled"}>${esc(a.name)}${usable ? "" : ` <span class="dim">(${esc(a.status === "active" ? "blown" : a.status)})</span>`}</label>`;
  }).join("") || '<span class="dim">no accounts in this group</span>';
}
function jPreview() {
  const f = $("#jForm"); const v = num(f.net_pnl.value);
  if (v === null) { $("#jPreview").textContent = ""; return; }
  const n = jMode === "group" ? $$("#jAcctChecks input:checked").length : 1;
  let msg = `${n} account(s) × ${m2(v)} = ${m2(v * n)}`;
  const lim = S.settings.daily_max_loss;
  if (v < -lim) msg += ` · ⚠ beyond the −${money(lim)} daily lockout`;
  $("#jPreview").textContent = msg;
}
function jFields() {
  const f = $("#jForm"); const o = {};
  for (const k of ["net_pnl", "commissions", "contracts", "trades", "wins", "losses", "peak_pnl", "low_pnl"]) o[k] = num(f[k].value);
  for (const k of ["session", "setup", "mistakes", "notes"]) o[k] = f[k].value;
  o.followed_plan = f.followed_plan.value === "" ? null : +f.followed_plan.value;
  return o;
}
function nextWeekday(iso) {
  const d = new Date(iso + "T12:00:00");
  do { d.setDate(d.getDate() + 1); } while (d.getDay() === 0 || d.getDay() === 6 || ["2026-12-25", "2027-01-01"].includes(d.toISOString().slice(0, 10)));
  return d.toISOString().slice(0, 10);
}
async function submitJournal(e) {
  e.preventDefault();
  const f = $("#jForm"); const fields = jFields(); const date = f.date.value;
  if (fields.net_pnl === null) return toast("Enter the net P&L");
  if (editEntry) {
    await mutate("PUT", `/api/entries/${editEntry}`, { ...fields, date, account_id: +f.account_id.value }, "Entry updated");
    return cancelEdit();
  }
  if (jMode === "group") {
    const ids = $$("#jAcctChecks input:checked").map((i) => +i.value);
    if (!ids.length) return toast("Tick at least one account");
    const ex = await api("GET", `/api/entries/existing?date=${date}&ids=${ids.join(",")}`);
    if (ex.count && !confirm(`${ex.count} of these accounts already have an entry on ${date}. Replace them?`)) return;
    await mutate("POST", "/api/entries/bulk", { date, account_ids: ids, fields, replace: true }, `Logged ${ids.length} account(s) for ${sd(date)}`);
  } else {
    await mutate("POST", "/api/entries", { ...fields, date, account_id: +f.account_id.value }, `Logged ${acctName(f.account_id.value)} for ${sd(date)}`);
  }
  for (const k of ["net_pnl", "trades", "wins", "losses", "peak_pnl", "low_pnl", "setup", "mistakes", "notes"]) f[k].value = "";
  f.followed_plan.value = "";
  f.date.value = nextWeekday(date);
  jPreview();
}
function startEditEntry(id) {
  const e = S.entries.find((x) => x.id === id); if (!e) return;
  jMode = "single"; editEntry = id; renderJournal();
  const f = $("#jForm");
  f.date.value = e.date; f.account_id.value = e.account_id;
  for (const k of ["net_pnl", "commissions", "contracts", "trades", "wins", "losses", "peak_pnl", "low_pnl"]) f[k].value = e[k] ?? "";
  for (const k of ["session", "setup", "mistakes", "notes"]) f[k].value = e[k] ?? "";
  f.followed_plan.value = e.followed_plan === null || e.followed_plan === undefined ? "" : String(e.followed_plan);
  $("#jFormTitle").textContent = `Editing ${e.account} · ${sdy(e.date)}`; $("#jSubmit").textContent = "Update entry"; $("#jCancel").hidden = false;
  f.scrollIntoView({ behavior: "smooth", block: "start" }); jPreview();
}
function cancelEdit() {
  editEntry = null; $("#jFormTitle").textContent = "Log a trading day"; $("#jSubmit").textContent = "Save day"; $("#jCancel").hidden = true;
  const f = $("#jForm"); for (const k of ["net_pnl", "trades", "wins", "losses", "peak_pnl", "low_pnl", "setup", "mistakes", "notes"]) f[k].value = "";
}
function renderJTable() {
  const from = $("#fFrom").value, to = $("#fTo").value, acct = $("#fAcct").value, grp = $("#fGroup").value;
  const rows = S.entries.filter((e) => (!from || e.date >= from) && (!to || e.date <= to) && (!acct || e.account_id === +acct) && (!grp || e.group_name === grp))
    .sort((a, b) => (b.date.localeCompare(a.date)) || a.account.localeCompare(b.account, undefined, { numeric: true }));
  const sum = (k) => rows.reduce((x, r) => x + (r[k] || 0), 0);
  let prev = null;
  $("#jTable").innerHTML = `<thead><tr><th class="l">Date</th><th class="l">Account</th><th>Net P&amp;L</th><th>Comm.</th><th>Ctr</th><th>Trades W/L</th><th>Hi / Lo</th><th class="l">Session</th><th class="l">Plan</th><th class="l">Setup</th><th class="l">Mistakes</th><th class="l">Notes</th><th></th></tr></thead><tbody>
    ${rows.length ? rows.map((e) => {
      const sep = prev && prev !== e.date ? ' class="daysep"' : ""; prev = e.date;
      return `<tr${sep} ${e.loss_breach ? 'style="background:var(--red-bg)"' : ""}><td class="l">${sdy(e.date)}</td><td class="l"><b>${esc(e.account)}</b></td>
      <td class="num ${cls(e.net_pnl)}"><b>${m2(e.net_pnl)}</b>${e.loss_breach ? ' <span class="badge b-breach">BREACH</span>' : ""}</td><td class="num">${e.commissions ? m2(e.commissions) : "–"}</td>
      <td class="num">${e.contracts ?? "–"}</td><td class="num">${e.trades ?? "–"} ${e.wins !== null || e.losses !== null ? `(${e.wins ?? 0}/${e.losses ?? 0})` : ""}</td>
      <td class="num">${e.peak_pnl !== null ? money(e.peak_pnl) : "–"} / ${e.low_pnl !== null ? money(e.low_pnl) : "–"}</td>
      <td class="l">${esc(e.session || "")}</td><td class="l">${e.followed_plan === 1 ? "✓" : e.followed_plan === 0 ? '<span class="neg">✗</span>' : ""}</td>
      <td class="l wrap">${esc(e.setup || "")}</td><td class="l wrap">${esc(e.mistakes || "")}</td><td class="l wrap">${esc(e.notes || "")}</td>
      <td class="l"><button class="btn ghost xs" data-edit="${e.id}">Edit</button> <button class="btn ghost danger xs" data-delentry="${e.id}">✕</button></td></tr>`;
    }).join("") : `<tr><td colspan="13" class="l dim">No journal entries yet. Log your first day above.</td></tr>`}
    </tbody><tfoot><tr><td class="l">${rows.length} entries</td><td></td><td class="num ${cls(sum("net_pnl"))}">${m2(sum("net_pnl"))}</td><td class="num">${m2(sum("commissions"))}</td><td></td><td class="num">${sum("trades")}</td><td colspan="7"></td></tr></tfoot>`;
}

// ================= ACCOUNTS =================
function renderAccounts() {
  const c = C();
  $("#acctCards").innerHTML = S.account_states.map((a) => {
    const ddPct = Math.max(0, Math.min(1, a.cushion / Math.max(1, (S.accounts.find((x) => x.id === a.id)?.max_drawdown || 1))));
    let progress = "";
    if (a.phase === "eval") {
      const p = a.eval_target ? Math.max(0, Math.min(1, a.eval_profit / a.eval_target)) : 0;
      progress = `<div class="barlbl"><span>Eval ${money(a.eval_profit)} / ${money(a.eval_target)}</span><span>${a.eval_days} day(s)</span></div><div class="bar" style="--bc:${c.acc}"><i style="width:${p * 100}%"></i></div>
        <div class="barlbl"><span>Eval consistency: best day ${a.eval_consistency_pct.toFixed(0)}% of profit</span><span>limit ${S.settings.consistency_limit_pct || "none"}${S.settings.consistency_limit_pct ? "%" : ""}</span></div>`;
    } else {
      const need = a.buffer_target - a.size;
      const p = need > 0 ? Math.max(0, Math.min(1, a.buffer_progress / need)) : 1;
      progress = `<div class="barlbl"><span>Buffer ${money(a.buffer_progress)} / ${money(need)}</span><span>${a.buffer_days ? `day ${Math.min(a.funded_days, a.buffer_days)}/${a.buffer_days}` : ""}</span></div><div class="bar" style="--bc:${c.violet}"><i style="width:${p * 100}%"></i></div>`;
    }
    return `<div class="acard r-${a.risk}">
      <h4><span>${esc(a.name)}</span>${riskBadge(a.risk)}</h4>
      <div class="meta">${esc(a.firm)} ${esc(a.program)} · ${esc(a.group_name)} · <b>${esc(a.label)}</b></div>
      <div class="grid">
        <span>Balance</span><b>${m2(a.balance)}</b>
        <span>Drawdown floor${a.locked ? " (locked)" : ""}</span><b>${m2(a.floor)}</b>
        <span>Cushion</span><b class="${a.cushion < S.stop_cost * S.settings.risk_danger_stopouts ? "neg" : ""}">${m2(a.cushion)}</b>
        <span>Stop-outs it can absorb</span><b>${a.stopouts.toFixed(1)}</b>
        <span>Withdrawable now</span><b class="${a.eligible ? "pos" : "dim"}">${a.eligible ? m2(a.withdrawable) : a.withdrawable > 0 ? m2(a.withdrawable) + " (< min)" : "–"}</b>
        <span>Lifetime P&amp;L (tracked)</span><b class="${cls(a.lifetime_pnl)}">${money(a.lifetime_pnl)}</b>
        <span>Payouts received</span><b>${money(a.payouts_net_paid)}</b>
        ${a.loss_breaches.length ? `<span>Loss-limit breaches</span><b class="neg">${a.loss_breaches.length}</b>` : ""}
      </div>
      <div class="barlbl" style="margin-top:8px"><span>Room to floor</span><span>${(ddPct * 100).toFixed(0)}% of max DD</span></div>
      <div class="bar" style="--bc:${a.risk === "SAFE" ? c.green : a.risk === "CAUTION" ? c.amber : ["PENDING", "CLOSED"].includes(a.risk) ? c.muted : c.red}"><i style="width:${ddPct * 100}%"></i></div>
      ${progress}
      ${a.needs_setup ? `<div class="warnline">⚠ Enter opening balance and highest balance below.</div>` : ""}
    </div>`;
  }).join("");

  setOptions($("#acctChartSel"), options(S.account_states, $("#acctChartSel").value || S.account_states[0]?.id, (a) => a.name, (a) => a.id));
  renderAcctChart();

  const st = (v) => options(["active", "pending", "blown", "closed"], v);
  const dd = (v) => options(["EOD trailing", "intraday trailing", "static"], v);
  const ph = (v) => options(["eval", "funded"], v);
  const inp = (a, k, type = "number", w = "sm") => `<input type="${type}" ${type === "number" ? 'step="any"' : ""} class="${w}" data-acct="${a.id}" data-f="${k}" value="${esc(a[k] ?? "")}">`;
  $("#acctTable").innerHTML = `<thead><tr><th class="l">Name</th><th class="l">Firm</th><th class="l">Program</th><th class="l">Group</th><th class="l">Status</th><th class="l">Starts in</th><th>Size</th><th class="l">Drawdown type</th><th>Max DD</th><th>Eval target</th><th>Buffer $</th><th>Buffer days</th><th>Min payout</th><th>Split</th><th>Daily loss limit</th><th>Opening date</th><th>Opening balance</th><th>Highest balance</th><th>Funded start</th><th>Conn</th><th class="l">Notes</th><th></th></tr></thead><tbody>
    ${S.accounts.map((a) => `<tr>
      <td class="l">${inp(a, "name", "text", "sm")}</td><td class="l">${inp(a, "firm", "text", "sm")}</td><td class="l">${inp(a, "program", "text", "sm2")}</td>
      <td class="l"><select data-acct="${a.id}" data-f="group_name">${options(S.lists.groups, a.group_name)}</select></td>
      <td class="l"><select data-acct="${a.id}" data-f="status">${st(a.status)}</select></td><td class="l"><select data-acct="${a.id}" data-f="start_phase">${ph(a.start_phase)}</select></td>
      <td>${inp(a, "size")}</td><td class="l"><select data-acct="${a.id}" data-f="drawdown_type">${dd(a.drawdown_type)}</select></td>
      <td>${inp(a, "max_drawdown")}</td><td>${inp(a, "eval_target")}</td><td>${inp(a, "buffer_required")}</td><td>${inp(a, "buffer_days", "number", "xs")}</td>
      <td>${inp(a, "min_withdrawal")}</td><td>${inp(a, "split", "number", "xs")}</td><td>${inp(a, "daily_loss_limit")}</td>
      <td>${inp(a, "opening_date", "date", "")}</td><td>${inp(a, "opening_balance")}</td><td>${inp(a, "opening_hwm")}</td><td>${inp(a, "funded_start_date", "date", "")}</td>
      <td>${inp(a, "copier_conn", "number", "xs")}</td><td class="l">${inp(a, "notes", "text", "wide")}</td>
      <td><button class="btn ghost danger xs" data-delacct="${a.id}">✕</button></td></tr>`).join("")}</tbody>`;
  setOptions($("#acctAddGroup"), options(S.lists.groups, ""));
}
function renderAcctChart() {
  const a = S.account_states.find((x) => x.id === +$("#acctChartSel").value); if (!a) return;
  const c = C(); const s = a.series;
  upsertChart("chAcct", { type: "line", data: { labels: s.map((x) => sd(x.date)), datasets: [
    { label: "Balance", data: s.map((x) => x.balance), borderColor: c.acc, backgroundColor: c.acc + "1a", fill: "+1", tension: .15, pointRadius: 2 },
    { label: "Drawdown floor", data: s.map((x) => x.floor), borderColor: c.red, borderDash: [5, 4], pointRadius: 0 },
  ] }, options: baseOpts() });
}

// ================= PAYOUTS =================
function renderPayouts() {
  setOptions($("#pAccount"), options(S.accounts.filter((a) => a.status !== "pending"), "", (a) => `${a.name} (${a.firm}, split ${pct(a.split)})`, (a) => a.id));
  const f = $("#pForm"); if (!f.date.value) f.date.value = todayIso();
  pPreview();
  const el = S.account_states.filter((a) => a.eligible);
  $("#eligible").innerHTML = el.length ? el.map((a) => `<div class="elig"><span><b>${esc(a.name)}</b> <span class="dim">${esc(a.label)}</span></span>
      <span>withdraw <b>${m2(a.withdrawable)}</b> → net ≈ <b>${m2(a.withdrawable * a.split)}</b> <button class="btn ghost xs" data-prefill="${a.id}">Record</button></span></div>`).join("")
    : `<p class="dim">No account is eligible yet. Funded accounts become eligible after ${S.settings.buffer_days} buffer days, once they are at least the minimum above the buffer.</p>`;
  const rows = [...S.payouts].sort((a, b) => b.date.localeCompare(a.date));
  const live = rows.filter((p) => p.status !== "denied");
  $("#pTable").innerHTML = `<thead><tr><th class="l">Requested</th><th class="l">Account</th><th class="l">Firm</th><th>Gross</th><th>Net received</th><th class="l">Status</th><th class="l">Received on</th><th>Save for tax</th><th>Safe to spend</th><th class="l">Method</th><th class="l">Notes</th><th></th></tr></thead><tbody>
    ${rows.length ? rows.map((p) => `<tr class="${p.status === "denied" ? "denied" : ""}"><td class="l">${sdy(p.date)}</td><td class="l"><b>${esc(p.account)}</b></td><td class="l">${esc(p.firm)}</td>
      <td class="num">${m2(p.gross)}</td><td class="num pos"><b>${m2(p.net)}</b></td>
      <td class="l"><select data-pay="${p.id}" data-f="status">${options(["requested", "paid", "denied"], p.status)}</select></td>
      <td class="l"><input type="date" data-pay="${p.id}" data-f="paid_date" value="${esc(p.paid_date || "")}"></td>
      <td class="num neg">${m2(p.tax_save)}</td><td class="num pos">${m2(p.safe_to_spend)}</td><td class="l">${esc(p.method || "")}</td><td class="l wrap">${esc(p.notes || "")}</td>
      <td class="l"><button class="btn ghost xs" data-editpay="${p.id}">Edit</button> <button class="btn ghost danger xs" data-delpay="${p.id}">✕</button></td></tr>`).join("") : `<tr><td colspan="12" class="l dim">No payouts recorded.</td></tr>`}
    </tbody><tfoot><tr><td class="l">TOTAL (excl. denied)</td><td></td><td></td><td class="num">${m2(live.reduce((x, p) => x + p.gross, 0))}</td><td class="num">${m2(live.reduce((x, p) => x + p.net, 0))}</td><td></td><td></td>
      <td class="num">${m2(live.reduce((x, p) => x + p.tax_save, 0))}</td><td class="num">${m2(live.reduce((x, p) => x + p.safe_to_spend, 0))}</td><td colspan="3"></td></tr></tfoot>`;
}
function pPreview() {
  const f = $("#pForm"); const a = S.accounts.find((x) => x.id === +f.account_id.value);
  const gross = num(f.gross.value);
  if (!netDirty && a && gross !== null) f.net.value = (gross * a.split).toFixed(2);
  const net = num(f.net.value) ?? 0; const r = S.settings.tax_rate;
  $("#pPreview").innerHTML = net ? `When this payout lands: <b class="neg">save ${m2(net * r)}</b> for taxes (${pct(r, 1)}) and treat <b class="pos">${m2(net * (1 - r))}</b> as safe to spend.
    <span class="dim">Federal ≈ ${m2(net * (r - Math.min(S.settings.state_tax_rate, r)))} · Oklahoma ≈ ${m2(net * Math.min(S.settings.state_tax_rate, r))}</span>` : `<span class="dim">Enter the gross amount to see what to set aside for taxes.</span>`;
}
async function submitPayout(e) {
  e.preventDefault();
  const f = $("#pForm"); const o = Object.fromEntries(new FormData(f));
  o.account_id = +o.account_id; o.gross = num(o.gross); o.net = num(o.net);
  if (o.status === "paid" && !o.paid_date) o.paid_date = o.date;
  if (editPayout) await mutate("PUT", `/api/payouts/${editPayout}`, o, "Payout updated");
  else await mutate("POST", "/api/payouts", o, `Payout recorded: save ${m2((o.net ?? 0) * S.settings.tax_rate)} for taxes`);
  cancelPayoutEdit();
}
function cancelPayoutEdit() {
  editPayout = null; netDirty = false; const f = $("#pForm");
  for (const k of ["gross", "net", "paid_date", "method", "notes"]) f[k].value = "";
  f.status.value = "requested"; $("#pFormTitle").textContent = "Record a payout"; $("#pCancel").hidden = true; pPreview();
}
function startEditPayout(id) {
  const p = S.payouts.find((x) => x.id === id); if (!p) return;
  editPayout = id; netDirty = true; const f = $("#pForm");
  for (const k of ["date", "gross", "net", "status", "paid_date", "method", "notes"]) f[k].value = p[k] ?? "";
  f.account_id.value = p.account_id;
  $("#pFormTitle").textContent = `Editing payout · ${p.account}`; $("#pCancel").hidden = false; pPreview();
  f.scrollIntoView({ behavior: "smooth" });
}

// ================= TAX =================
function renderTax() {
  const t = S.tax, c = C();
  taxYear = t.year;
  setOptions($("#taxYear"), options(S.tax_years, t.year));
  $("#taxRateLbl").textContent = pct(S.settings.tax_rate, 1);
  $("#taxKpis").innerHTML = [
    kpi(`${t.year} payout income`, money(t.income), "net payouts received (cash basis)", c.green),
    kpi("Deductible expenses", money(t.deductible), "paid & marked deductible", c.amber),
    kpi("Net taxable (est.)", money(t.net_income), "income − deductible expenses", c.acc, cls(t.net_income)),
    kpi("Reserve rule total", money(t.reserve_rule), `${pct(S.settings.tax_rate, 1)} of every payout`, c.red),
    kpi("Estimated liability", money(t.est_liability), `rate × net taxable · cushion ${money(t.cushion_over_estimate)}`, c.violet),
    kpi("Estimated payments made", money(t.paid), "recorded below", c.muted),
    kpi("Should be in tax savings now", money(t.reserve_balance_should_be), "reserve rule − payments made", c.red, t.reserve_balance_should_be > 0 ? "neg" : ""),
  ].join("");
  $("#taxTable").innerHTML = `<thead><tr><th class="l">Period</th><th>Due</th><th>Income</th><th>Deductible</th><th>Net</th><th>Reserve rule</th><th>Est. due</th><th>Federal 1040-ES</th><th>Oklahoma OW-8-ES</th><th>Paid</th><th>Remaining</th></tr></thead><tbody>
    ${t.periods.map((p) => `<tr ${p.due_date >= todayIso() && p.remaining > 0.5 ? 'style="font-weight:600"' : ""}><td class="l">${esc(p.label)}</td><td class="num">${sdy(p.due_date)}</td>
      <td class="num">${m2(p.income)}</td><td class="num">${m2(p.deductible)}</td><td class="num">${m2(p.net_income)}</td><td class="num">${m2(p.reserve_rule)}</td>
      <td class="num"><b>${m2(p.est_due)}</b></td><td class="num">${m2(p.est_due_federal)}</td><td class="num">${m2(p.est_due_oklahoma)}</td>
      <td class="num">${m2(p.paid_federal + p.paid_oklahoma)}</td><td class="num ${p.remaining > 0.5 ? "neg" : "pos"}">${m2(p.remaining)}</td></tr>`).join("")}</tbody>`;
  const tps = S.tax_payments.filter((x) => x.tax_year === t.year);
  $("#tpTable").innerHTML = `<thead><tr><th class="l">Date</th><th>Period</th><th class="l">Jurisdiction</th><th>Amount</th><th class="l">Notes</th><th></th></tr></thead><tbody>
    ${tps.length ? tps.map((x) => `<tr><td class="l">${sdy(x.date)}</td><td class="num">${x.period}</td><td class="l">${esc(x.jurisdiction)}</td><td class="num">${m2(x.amount)}</td><td class="l">${esc(x.notes || "")}</td>
      <td><button class="btn ghost danger xs" data-deltp="${x.id}">✕</button></td></tr>`).join("") : `<tr><td colspan="6" class="l dim">No estimated payments recorded for ${t.year}.</td></tr>`}</tbody>`;
  const f = $("#tpForm"); if (!f.date.value) f.date.value = todayIso();
}

// ================= COSTS & COPIER =================
function renderCosts() {
  const cs = S.cost_summary, c = C();
  $("#costKpis").innerHTML = [
    kpi("Expenses paid", m2(cs.paid), "all time", c.amber),
    kpi("Planned / upcoming", m2(cs.planned), "Tradesyncer Dec, Apex 25k activation…", c.violet),
    kpi("Startup prop reserve left", m2(cs.reserve_remaining), `${money(cs.prop_allocation)} allocation − all expenses`, cs.reserve_remaining >= 0 ? c.green : c.red, cls(cs.reserve_remaining)),
    kpi("Personal take-home (untouched)", m2(cs.personal_take_home), `from the ${money(cs.apex_payout_source)} Apex PA payout`, c.acc2),
    kpi("Tax owed on that Apex payout", m2(cs.apex_payout_tax), `${pct(S.settings.tax_rate, 1)} rule, before deductions`, c.red),
  ].join("");
  $("#flow").innerHTML = `
    <div class="step"><span>Apex PA payout (taxable 2026 income)</span><b>${m2(cs.apex_payout_source)}</b></div>
    <div class="step indent warn"><span>Tax to set aside on it (${pct(S.settings.tax_rate, 1)} rule)</span><b class="neg">${m2(-cs.apex_payout_tax)}</b></div>
    <div class="step indent good"><span>Personal take-home (never touched)</span><b>${m2(cs.personal_take_home)}</b></div>
    <div class="step indent"><span>Prop allocation</span><b>${m2(cs.prop_allocation)}</b></div>
    ${S.expenses.map((x) => `<div class="step indent2"><span>− ${esc(x.description)} <span class="dim">(${esc(x.status)})</span></span><b class="neg">${m2(-x.total)}</b></div>`).join("")}
    <div class="step indent ${cs.reserve_remaining >= 0 ? "good" : "warn"}"><span>Startup prop reserve left</span><b class="${cls(cs.reserve_remaining)}">${m2(cs.reserve_remaining)}</b></div>
    <p class="hint">The tax on the Apex payout drops once deductible expenses are counted: see Payouts &amp; Tax → ${S.tax.year} Period 4.</p>`;
  const byCat = {};
  for (const x of S.expenses) { const k = x.category || "Other"; byCat[k] ??= { paid: 0, planned: 0, ded: 0 }; byCat[k][x.status === "paid" ? "paid" : "planned"] += x.total; if (x.deductible && x.status === "paid") byCat[k].ded += x.total; }
  $("#catTable").innerHTML = `<thead><tr><th class="l">Category</th><th>Paid</th><th>Planned</th><th>Deductible (paid)</th></tr></thead><tbody>
    ${Object.entries(byCat).map(([k, v]) => `<tr><td class="l">${esc(k)}</td><td class="num">${m2(v.paid)}</td><td class="num">${m2(v.planned)}</td><td class="num">${m2(v.ded)}</td></tr>`).join("")}</tbody>`;
  const acctOpts = (sel) => `<option value="">–</option>` + options(S.accounts, sel ?? "", (a) => a.name, (a) => a.id);
  $("#costTable").innerHTML = `<thead><tr><th class="l">Date</th><th class="l">Category</th><th class="l">Vendor</th><th class="l">Description</th><th class="l">Group</th><th class="l">Account</th><th>Qty</th><th>Unit</th><th>Total</th><th class="l">Status</th><th>Deductible</th><th></th></tr></thead><tbody>
    ${S.expenses.map((x) => `<tr>
      <td class="l"><input type="date" data-cost="${x.id}" data-f="date" value="${esc(x.date || "")}"></td>
      <td class="l"><select data-cost="${x.id}" data-f="category">${options(S.lists.categories, x.category)}</select></td>
      <td class="l"><input data-cost="${x.id}" data-f="vendor" value="${esc(x.vendor || "")}" class="sm"></td>
      <td class="l"><input data-cost="${x.id}" data-f="description" value="${esc(x.description || "")}" style="width:320px"></td>
      <td class="l"><select data-cost="${x.id}" data-f="group_name">${options(S.lists.expense_groups, x.group_name)}</select></td>
      <td class="l"><select data-cost="${x.id}" data-f="account_id">${acctOpts(x.account_id)}</select></td>
      <td class="num"><input type="number" step="1" data-cost="${x.id}" data-f="qty" value="${x.qty}" class="xs"></td>
      <td class="num"><input type="number" step="0.01" data-cost="${x.id}" data-f="unit_cost" value="${x.unit_cost}" class="sm"></td>
      <td class="num">${m2(x.total)}</td>
      <td class="l"><select data-cost="${x.id}" data-f="status">${options(["paid", "planned"], x.status)}</select></td>
      <td><input type="checkbox" data-cost="${x.id}" data-f="deductible" ${x.deductible ? "checked" : ""}></td>
      <td><button class="btn ghost danger xs" data-del="${x.id}">✕</button></td></tr>`).join("")}
    </tbody><tfoot><tr><td colspan="8" class="l">Total · paid ${m2(cs.paid)} · planned ${m2(cs.planned)}</td><td class="num">${m2(cs.total)}</td><td colspan="3"></td></tr></tfoot>`;
  setOptions($("#costCat"), options(S.lists.categories, ""));
  setOptions($("#costGroup"), options(S.lists.expense_groups, "Shared"));
  const cf = $("#costForm"); if (!cf.date.value) cf.date.value = todayIso();
  renderArch();
  $("#connTable").innerHTML = `<thead><tr><th>Conn</th><th class="l">Label</th><th>Accounts</th><th class="l">Copy group</th><th class="l">Role</th></tr></thead><tbody>
    ${S.connections.map((cn) => `<tr><td class="num">${cn.slot}</td>
      <td class="l"><input data-conn="${cn.slot}" data-f="label" value="${esc(cn.label)}" style="width:240px"></td>
      <td class="num"><input type="number" min="1" data-conn="${cn.slot}" data-f="accounts" value="${cn.accounts}" class="xs"></td>
      <td class="l"><input data-conn="${cn.slot}" data-f="copy_group" value="${esc(cn.copy_group)}" style="width:200px"></td>
      <td class="l"><input data-conn="${cn.slot}" data-f="role" value="${esc(cn.role)}" style="width:240px"></td></tr>`).join("")}</tbody>`;
}
function renderArch() {
  const groups = {};
  for (const cn of S.connections) (groups[cn.copy_group] ||= []).push(cn);
  const names = Object.keys(groups).sort();
  const box = (cn) => {
    let accts = "";
    for (let i = 1; i <= cn.accounts; i++) {
      const lead = (cn.role || "").toLowerCase().startsWith("leader") && i === 1;
      accts += `<span class="acct ${lead ? "lead" : ""}">${lead ? "★ " : ""}#${i}</span>`;
    }
    return `<div class="conn"><div class="slot">CONN ${cn.slot}</div><div><b>${esc(cn.label)}</b></div><div class="dim" style="font-size:12px">${esc(cn.role)}</div><div class="acc">${accts}</div></div>`;
  };
  const g = (name, i) => `<div class="group ${i === 0 ? "a" : "b"}"><h4>${esc(name)}</h4>${groups[name].map((cn, j) => (j ? '<div class="arrow">▼ copies to</div>' : "") + box(cn)).join("")}
    <div class="hint" style="margin:8px 0 0">${groups[name].reduce((x, cn) => x + cn.accounts, 0)} account(s) · ${groups[name].length} connection(s)</div></div>`;
  $("#arch").innerHTML = names.length >= 2 ? g(names[0], 0) + `<div class="wall">ISOLATED · NO COPY</div>` + names.slice(1).map((n) => g(n, 1)).join("") : names.map(g).join("");
}

// ================= DEC PLAN =================
function badge(status) {
  if (status.startsWith("LOCKED")) return `<span class="badge b-lock">${esc(status)}</span>`;
  const map = { "In Eval": "b-eval", "EVAL PASSED": "b-pass", "Building Buffer": "b-build" };
  return `<span class="badge ${map[status] || ""}">${esc(status)}</span>`;
}
function renderPlan() {
  const P = S.plan, s = S.settings, k = P.kpis[planView], c = C();
  const first = P.rows.find((r) => r.total_net > 0);
  const chip = (l, v) => `<span class="chip">${l} <b>${v}</b></span>`;
  $("#milestones").innerHTML = chip("Eval passed", P.kpis.projected.eval_passed_on ? sd(P.kpis.projected.eval_passed_on) : "not yet") +
    chip("Buffer locked", P.kpis.projected.locked_on ? sd(P.kpis.projected.locked_on) : "not yet") + chip("First payout", first ? sd(first.date) : "none") +
    chip("Days with journal actuals", `${P.rows.filter((r) => r.is_actual).length}/${P.rows.length}`);
  $("#fleetTgt").textContent = money(S.fleet.daily_target); $("#fleetMax").textContent = money(-S.fleet.daily_max_loss);
  $("#planKpis").innerHTML = [
    kpi("Gross fleet P&L", money(k.gross_fleet_pnl), `eval ${money(k.eval_phase_fleet_pnl)} / funded ${money(k.funded_phase_fleet_pnl)}`, c.acc, cls(k.gross_fleet_pnl)),
    kpi("Locked buffer capital", money(k.locked_buffer_capital), "profit left inside funded accounts", c.violet),
    kpi("Tradeify 5× net payouts", money(k.tdy_net), "after split", c.acc2), kpi("MFFU 2× net payouts", money(k.mffu_net), "after split", c.acc2),
    kpi("Total net payouts", money(k.total_net), `${k.payout_days} payout days`, c.green, "pos"),
    kpi(`Tax reserve ${pct(s.tax_rate, 1)}`, money(k.tax_reserve), "Q4 due Jan 15, 2027", c.amber),
    kpi("True after-tax take-home", money(k.true_take_home), `after tax + ${money(k.costs)} fleet costs`, c.green, cls(k.true_take_home)),
    kpi("Days", `${k.green_days}G / ${k.red_days}R`, `${k.loss_breaches} loss-limit breaches`, c.muted),
  ].join("");
  const R_ = P.rows, labels = R_.map((r) => sd(r.date));
  const lastAct = Math.max(0, ...R_.filter((r) => r.is_actual).map((r) => r.day_num));
  const dashFrom = (ctx) => (ctx.p1DataIndex >= lastAct ? [5, 4] : undefined);
  upsertChart("chCum", { type: "line", data: { labels, datasets: [
    { label: "Cumulative net payout", data: R_.map((r) => r.cum_net), borderColor: c.green, backgroundColor: c.green + "22", fill: true, tension: .2, pointRadius: 0, segment: { borderDash: dashFrom } },
    { label: "Cumulative after tax", data: R_.map((r) => r.cum_after_tax), borderColor: c.acc, tension: .2, pointRadius: 0, segment: { borderDash: dashFrom } },
  ] }, options: baseOpts() });
  const so = baseOpts();
  upsertChart("chFirm", { type: "bar", data: { labels, datasets: [
    { label: "Tradeify 5×", data: R_.map((r) => r.tdy_net), backgroundColor: c.acc2, stack: "p" },
    { label: "MFFU 2×", data: R_.map((r) => r.mffu_net), backgroundColor: c.violet, stack: "p" },
  ] }, options: { ...so, scales: { x: { ...so.scales.x, stacked: true }, y: { ...so.scales.y, stacked: true } } } });
  const ref = (label, val, color, phase) => ({ label, data: R_.map((r) => (r.phase === phase ? val : null)), borderColor: color, borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0 });
  upsertChart("chPhase", { type: "line", data: { labels, datasets: [
    { label: "Cumulative phase profit / acct", data: R_.map((r) => r.phase_cum), borderColor: c.acc, backgroundColor: c.acc + "22", fill: true, pointRadius: 2, segment: { borderDash: dashFrom } },
    ref("Eval target", s.eval_target, c.violet, "Eval"), ref("Buffer", s.buffer_required, c.amber, "Funded"), ref("Lock threshold", s.lock_threshold, c.green, "Funded"),
  ] }, options: baseOpts() });
  upsertChart("chFleet", { type: "bar", data: { labels, datasets: [{ label: "Fleet P&L", data: R_.map((r) => r.fleet_pnl),
    backgroundColor: R_.map((r) => (r.fleet_pnl >= 0 ? c.green : c.red) + (r.is_actual ? "" : "66")) }] },
    options: baseOpts({ plugins: { ...so.plugins, legend: { display: false } } }) });

  const pp = $("#phasePlan");
  if (!pp.contains(document.activeElement)) for (const n of ["planned_net_eval", "planned_net_buffer", "planned_net_funded"]) pp[n].value = s[n];
  renderPlanTable();
}
function renderPlanTable() {
  const focus = document.activeElement;
  const fDate = focus?.dataset?.pdate, fVal = focus?.value;
  const s = S.settings;
  const head = ["Day", "Date", "Planned / acct", "Override", "Actual (journal)", "Effective", `Fleet (${S.fleet.accounts})`, "Phase", "Cum. phase", "Remaining", "Status",
    `Tradeify net`, `MFFU net`, "Total net", `Tax ${pct(s.tax_rate, 1)}`, "Cum. net", "Rules"];
  const l = new Set(["Date", "Phase", "Status", "Rules"]);
  let html = `<thead><tr>${head.map((h) => `<th class="${l.has(h) ? "l" : ""}">${h}</th>`).join("")}</tr></thead><tbody>`;
  let prev = null;
  for (const r of S.plan.rows) {
    const rc = [r.is_actual ? "actual" : "", r.loss_breach ? "breach" : "", prev && prev !== r.phase ? "phase-start" : ""].join(" ");
    prev = r.phase;
    const phaseLbl = r.phase === "Eval" ? "Eval" : r.funded_day <= s.buffer_days ? `Buffer ${r.funded_day}/${s.buffer_days}` : "Funded · payouts";
    html += `<tr class="${rc}"><td class="num">${r.day_num}</td><td class="l">${r.weekday} ${sd(r.date)}${r.holiday_adjacent ? '<span class="tag">holiday-adj</span>' : ""}</td>
      <td class="num">${m2(r.planned)}</td>
      <td class="num"><input type="number" step="1" data-pdate="${r.date}" value="${r.planned_override ?? ""}" placeholder="–" class="sm"></td>
      <td class="num">${r.is_actual ? `<b class="${cls(r.actual)}">${m2(r.actual)}</b> <span class="dim">(${r.actual_accounts})</span>` : '<span class="dim">–</span>'}</td>
      <td class="num ${cls(r.effective)}">${m2(r.effective)}</td><td class="num ${cls(r.fleet_pnl)}">${money(r.fleet_pnl)}</td>
      <td class="l">${phaseLbl}</td><td class="num">${m2(r.phase_cum)}</td><td class="num">${r.remaining > 0 ? m2(r.remaining) : '<span class="dim">$0.00</span>'}</td>
      <td class="l">${badge(r.status)}</td>
      <td class="num ${cls(r.tdy_net)}">${r.tdy_net ? m2(r.tdy_net) : "–"}</td><td class="num ${cls(r.mffu_net)}">${r.mffu_net ? m2(r.mffu_net) : "–"}</td>
      <td class="num"><b>${r.total_net ? m2(r.total_net) : "–"}</b></td><td class="num">${r.tax_reserve ? m2(r.tax_reserve) : "–"}</td><td class="num">${money(r.cum_net)}</td>
      <td class="l"><a href="#" data-rules="${r.date}">${r.rules_done}/${r.rules_total}</a></td></tr>`;
  }
  const sum = (k) => S.plan.rows.reduce((a, r) => a + r[k], 0);
  html += `</tbody><tfoot><tr><td></td><td class="l">TOTAL</td><td></td><td></td><td></td><td class="num">${m2(sum("effective"))}</td><td class="num">${money(sum("fleet_pnl"))}</td><td colspan="4"></td>
    <td class="num">${m2(sum("tdy_net"))}</td><td class="num">${m2(sum("mffu_net"))}</td><td class="num">${m2(sum("total_net"))}</td><td class="num">${m2(sum("tax_reserve"))}</td><td></td><td></td></tr></tfoot>`;
  $("#dailyTable").innerHTML = html;
  if (fDate) { const el = $(`#dailyTable input[data-pdate="${fDate}"]`); if (el) { el.value = fVal; el.focus(); } }
}

// ================= RULEBOOK =================
function renderRules() {
  const rows = S.plan.rows;
  $("#ruleDay").innerHTML = rows.map((r) => `<option value="${r.date}" ${r.date === ruleDay ? "selected" : ""}>Day ${r.day_num} · ${r.weekday} ${sd(r.date)}</option>`).join("");
  const row = rows.find((r) => r.date === ruleDay);
  const done = S.checklist[ruleDay] || {};
  const items = S.checklist_items.filter((it) => !it.holiday_only || row.holiday_adjacent);
  $("#ruleBadge").innerHTML = `${badge(row.status)} &nbsp; ${row.rules_done}/${row.rules_total} rules checked` + (row.holiday_adjacent ? ' · <b class="tag">holiday-adjacent: 9:30–11:00 ET focus</b>' : "");
  $("#checklist").innerHTML = items.map((it) => `<li><input type="checkbox" id="ck_${it.key}" data-item="${it.key}" ${done[it.key] ? "checked" : ""}><label for="ck_${it.key}">${esc(it.label)}</label></li>`).join("");
  $("#heat").innerHTML = rows.map((r) => {
    const p = r.rules_total ? r.rules_done / r.rules_total : 0;
    const color = p === 1 ? css("--green") : p > 0 ? css("--amber") : css("--line");
    return `<div class="cell ${r.date === ruleDay ? "sel" : ""}" data-day="${r.date}" style="border-left:4px solid ${color}"><div class="d">${r.weekday} ${sd(r.date)}</div><div class="p">${Math.round(p * 100)}%</div></div>`;
  }).join("");
  const x = S.execution, s = S.settings;
  $("#bracketTable").innerHTML = `<thead><tr><th class="l">Leg</th><th>Points</th><th>Gross ($${x.dollars_per_point}/pt)</th><th>Net of comm.</th></tr></thead><tbody>
    <tr><td class="l">Stop loss</td><td class="num">−${s.stop_pts}</td><td class="num neg">${m2(x.stop_gross)}</td><td class="num neg">${m2(x.stop_net)}</td></tr>
    <tr><td class="l">Auto-breakeven trigger</td><td class="num">+${s.breakeven_trigger_pts}</td><td class="num">${m2(x.be_trigger_unrealized)} unrealized</td><td class="num">stop → +${s.breakeven_offset_pts} pt (${m2(x.be_lock_net)})</td></tr>
    <tr><td class="l">Take profit</td><td class="num">+${s.take_profit_pts}</td><td class="num pos">${m2(x.tp_gross)}</td><td class="num pos">${m2(x.tp_net)}</td></tr>
    <tr><td class="l">Reward : risk</td><td class="num">${x.rr.toFixed(2)} R</td><td class="num" colspan="2">Tick = ${m2(x.tick_value)}/contract · commission RT ${m2(x.commission_rt)} (${s.contracts} MNQ) ⚠</td></tr></tbody>`;
  $("#sizingTable").innerHTML = `<thead><tr><th>MNQ</th><th>$/pt</th><th>Stop (net)</th><th>TP (net)</th><th>Pts for ${money(s.planned_net_eval)} net</th></tr></thead><tbody>
    ${x.sizing_table.map((z) => `<tr ${z.contracts === s.contracts ? 'style="font-weight:700"' : ""}><td class="num">${z.contracts}${z.contracts === s.contracts ? " ★" : ""}</td>
      <td class="num">${m2(z.per_point)}</td><td class="num neg">${m2(z.stop)}</td><td class="num pos">${m2(z.tp)}</td><td class="num">${z.pts_for_target.toFixed(1)}</td></tr>`).join("")}</tbody>`;
}

// ================= SETTINGS =================
const SETTINGS_GROUPS = [
  ["December plan", [["planned_net_eval", "Planned net: eval"], ["planned_net_buffer", "Planned net: buffer"], ["planned_net_funded", "Planned net: funded"], ["daily_max_loss", "Daily max loss / acct"], ["gross_target_low", "Gross target low"], ["gross_target_high", "Gross target high"]]],
  ["Plan phase rules", [["eval_target", "Eval target / acct"], ["consistency_limit_pct", "Eval consistency limit % ⚠"], ["buffer_days", "Buffer-building days"], ["buffer_required", "Funded buffer"], ["lock_threshold", "Lock threshold"], ["lock_floor", "Locked floor"], ["starting_balance", "Starting balance"]]],
  ["Plan firms", [["tdy_accounts", "Tradeify accounts"], ["tdy_min_withdrawal", "Tradeify min payout"], ["tdy_split", "Tradeify split (0–1)"], ["mffu_accounts", "MFFU accounts"], ["mffu_min_withdrawal", "MFFU min payout"], ["mffu_split", "MFFU split (0–1)"]]],
  ["Taxes (estimates)", [["tax_rate", "Total reserve rate (0–1)"], ["state_tax_rate", "Oklahoma share (0–1) ⚠"]]],
  ["Risk monitor", [["risk_safe_stopouts", "SAFE if ≥ N stop-outs"], ["risk_danger_stopouts", "DANGER if < N stop-outs"]]],
  ["Capital", [["apex_payout_source", "Apex PA payout"], ["personal_take_home", "Personal take-home"], ["prop_allocation", "Prop allocation"], ["apex_pa_daily_pace", "Apex PA pace (context)"]]],
  ["MNQ execution", [["mnq_point_value", "$ / point"], ["contracts", "Contracts"], ["contracts_min", "Min contracts"], ["contracts_max", "Max contracts"], ["commission_rt_per_contract", "Comm. RT / contract ⚠"], ["stop_pts", "Stop pts"], ["breakeven_trigger_pts", "BE trigger pts"], ["breakeven_offset_pts", "BE offset pts"], ["take_profit_pts", "Take profit pts"]]],
];
function renderSettings() {
  if (document.activeElement?.closest?.("#settingsForm")) return;
  $("#settingsGrid").innerHTML = SETTINGS_GROUPS.map(([g, fields]) => `<fieldset><legend>${g}</legend>
    ${fields.map(([k, l]) => `<label>${l}<input type="number" step="any" name="${k}" value="${S.settings[k]}"></label>`).join("")}</fieldset>`).join("");
}

// ================= SIMULATOR =================
async function runSim(e) {
  e?.preventDefault();
  const f = new FormData($("#simForm"));
  const wr = String(f.get("win_rates")).split(/[,\s]+/).filter(Boolean).map(Number).filter((v) => v >= 0 && v <= 100).map((v) => v / 100);
  if (!wr.length) return toast("Enter at least one win rate");
  const res = await api("POST", "/api/simulate", { win_rates: wr, trading_days: +f.get("trading_days"), avg_win: +f.get("avg_win"), avg_loss: +f.get("avg_loss"), runs: +f.get("runs") });
  $("#simTable").innerHTML = `<thead><tr><th>Win rate</th><th>EV/day/acct</th><th>P(eval pass)</th><th>P(lock)</th><th>P(any payout)</th><th>Median 1st payout</th><th>Net payout p10 · median · p90</th><th>Take-home (after tax &amp; costs), median</th></tr></thead><tbody>
    ${res.map((r) => `<tr><td class="num"><b>${pct(r.win_rate)}</b></td><td class="num ${cls(r.expected_day_ev)}">${money(r.expected_day_ev)}</td><td class="num">${pct(r.p_eval_pass)}</td><td class="num">${pct(r.p_buffer_lock)}</td><td class="num">${pct(r.p_any_payout)}</td>
      <td class="num">${r.median_first_payout_day ? "Day " + Math.round(r.median_first_payout_day) : "–"}</td><td class="num">${money(r.net_payout.p10)} · <b>${money(r.net_payout.median)}</b> · ${money(r.net_payout.p90)}</td>
      <td class="num ${cls(r.take_home_after_costs.median)}"><b>${money(r.take_home_after_costs.median)}</b></td></tr>`).join("")}</tbody>`;
  const c = C();
  upsertChart("chSim", { type: "bar", data: { labels: res.map((r) => pct(r.win_rate)), datasets: [
    { label: "p10 net payout", data: res.map((r) => r.net_payout.p10), backgroundColor: c.acc + "55" },
    { label: "Median net payout", data: res.map((r) => r.net_payout.median), backgroundColor: c.acc },
    { label: "Median take-home", data: res.map((r) => r.take_home_after_costs.median), backgroundColor: c.green },
  ] }, options: baseOpts() });
}

// ================= EVENTS =================
function gotoTab(name) { $(`.tab[data-tab="${name}"]`)?.click(); }
function bind() {
  $$(".tab").forEach((b) => b.addEventListener("click", () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
    try { localStorage.setItem("tab", b.dataset.tab); } catch (_) {}
    Object.values(charts).forEach((c) => c.resize());
  }));
  document.addEventListener("click", (e) => {
    const g = e.target.closest("[data-goto]"); if (g) { e.preventDefault(); gotoTab(g.dataset.goto); }
    const h = e.target.closest(".hcell[data-acct]"); if (h) { gotoTab("accounts"); $("#acctChartSel").value = h.dataset.acct; renderAcctChart(); }
    if (!e.target.closest(".menu")) $$("details.menu").forEach((d) => d.removeAttribute("open"));
  });
  // dashboard
  $("#kindSeg").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; rp.kind = b.dataset.kind; loadReport(); });
  $("#prevP").addEventListener("click", () => { rp.anchor = R.prev; loadReport(); });
  $("#nextP").addEventListener("click", () => { rp.anchor = R.next; loadReport(); });
  $("#todayP").addEventListener("click", () => { rp.anchor = todayIso(); loadReport(); });
  $("#groupSel").addEventListener("change", (e) => { rp.group = e.target.value; loadReport(); });
  $("#exportReport").addEventListener("click", (e) => { e.preventDefault(); location.href = `/export/report.csv?kind=${rp.kind}&anchor=${rp.anchor}&group=${encodeURIComponent(rp.group)}`; });
  // journal
  $("#jModeSeg").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; if (editEntry) cancelEdit(); jMode = b.dataset.mode; renderJournal(); });
  $("#jGroup").addEventListener("change", () => { renderAcctChecks(); jPreview(); });
  $("#jAcctChecks").addEventListener("change", jPreview);
  $("#jForm").addEventListener("input", (e) => { if (e.target.name === "net_pnl") jPreview(); });
  $("#jForm").addEventListener("submit", submitJournal);
  $(".quick").addEventListener("click", (e) => { const b = e.target.closest("[data-q]"); if (!b) return; $("#jForm").net_pnl.value = b.dataset.q; jPreview(); });
  $("#jCancel").addEventListener("click", cancelEdit);
  ["fFrom", "fTo", "fAcct", "fGroup"].forEach((id) => $("#" + id).addEventListener("change", renderJTable));
  $("#fClear").addEventListener("click", () => { ["fFrom", "fTo", "fAcct", "fGroup"].forEach((id) => ($("#" + id).value = "")); renderJTable(); });
  $("#jTable").addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-edit]"); if (ed) return startEditEntry(+ed.dataset.edit);
    const d = e.target.closest("[data-delentry]"); if (d && confirm("Delete this journal entry?")) await mutate("DELETE", `/api/entries/${d.dataset.delentry}`, null, "Entry deleted");
  });
  // accounts
  $("#acctChartSel").addEventListener("change", renderAcctChart);
  $("#acctTable").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.acct) return;
    await mutate("PUT", `/api/accounts/${el.dataset.acct}`, { [el.dataset.f]: el.value }, "Account updated");
  });
  $("#acctTable").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-delacct]"); if (!b) return;
    if (confirm("Delete this account? (Only possible if it has no entries or payouts. Otherwise set status to closed.)")) await mutate("DELETE", `/api/accounts/${b.dataset.delacct}`, null, "Account deleted");
  });
  $("#acctAdd").addEventListener("submit", async (e) => {
    e.preventDefault(); const o = Object.fromEntries(new FormData(e.target));
    const tpl = o.start_phase === "eval" ? { drawdown_type: "EOD trailing", max_drawdown: 1000, eval_target: 1500, buffer_required: 1100, buffer_days: 5, min_withdrawal: 250, split: 0.9, daily_loss_limit: 200 }
      : { drawdown_type: "intraday trailing", max_drawdown: 1500, buffer_required: 1600, buffer_days: 0, min_withdrawal: 500, split: 1.0 };
    await mutate("POST", "/api/accounts", { ...tpl, ...o, size: +o.size, purchase_date: todayIso(), status: "active", sort: S.accounts.length + 1 }, "Account added. Review its rules in the table");
    e.target.reset();
  });
  // payouts
  $("#pForm").addEventListener("input", (e) => { if (e.target.name === "net") netDirty = e.target.value !== ""; pPreview(); });
  $("#pForm").addEventListener("change", (e) => { if (e.target.name === "account_id") { netDirty = false; pPreview(); } });
  $("#pForm").addEventListener("submit", submitPayout);
  $("#pCancel").addEventListener("click", cancelPayoutEdit);
  $("#eligible").addEventListener("click", (e) => {
    const b = e.target.closest("[data-prefill]"); if (!b) return;
    const a = S.account_states.find((x) => x.id === +b.dataset.prefill); const f = $("#pForm");
    const lastDay = a.series.length ? a.series[a.series.length - 1].date : todayIso();
    cancelPayoutEdit(); f.account_id.value = a.id; f.gross.value = a.withdrawable.toFixed(2);
    f.date.value = lastDay > todayIso() ? lastDay : todayIso(); pPreview(); f.scrollIntoView({ behavior: "smooth" });
  });
  $("#pTable").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.pay) return;
    const body = { [el.dataset.f]: el.value };
    if (el.dataset.f === "status" && el.value === "paid") { const p = S.payouts.find((x) => x.id === +el.dataset.pay); if (!p.paid_date) body.paid_date = todayIso(); }
    await mutate("PUT", `/api/payouts/${el.dataset.pay}`, body, "Payout updated");
  });
  $("#pTable").addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-editpay]"); if (ed) return startEditPayout(+ed.dataset.editpay);
    const d = e.target.closest("[data-delpay]"); if (d && confirm("Delete this payout record?")) await mutate("DELETE", `/api/payouts/${d.dataset.delpay}`, null, "Payout deleted");
  });
  // tax
  $("#taxYear").addEventListener("change", async (e) => { taxYear = +e.target.value; S = await api("GET", "/api/state"); renderAll(); });
  $("#tpForm").addEventListener("submit", async (e) => {
    e.preventDefault(); const o = Object.fromEntries(new FormData(e.target));
    await mutate("POST", "/api/tax-payments", { ...o, tax_year: taxYear, period: +o.period, amount: +o.amount }, "Tax payment recorded");
    e.target.amount.value = ""; e.target.notes.value = "";
  });
  $("#tpTable").addEventListener("click", async (e) => { const d = e.target.closest("[data-deltp]"); if (d && confirm("Delete this tax payment?")) await mutate("DELETE", `/api/tax-payments/${d.dataset.deltp}`); });
  // costs
  $("#costTable").addEventListener("change", async (e) => {
    const el = e.target; if (!el.dataset.cost) return;
    const v = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value;
    await mutate("PUT", `/api/expenses/${el.dataset.cost}`, { [el.dataset.f]: v });
  });
  $("#costTable").addEventListener("click", async (e) => { const b = e.target.closest("[data-del]"); if (b && confirm("Delete this expense?")) await mutate("DELETE", `/api/expenses/${b.dataset.del}`, null, "Expense deleted"); });
  $("#costForm").addEventListener("submit", async (e) => {
    e.preventDefault(); const o = Object.fromEntries(new FormData(e.target));
    await mutate("POST", "/api/expenses", o, "Expense recorded"); e.target.description.value = ""; e.target.unit_cost.value = ""; e.target.vendor.value = "";
  });
  $("#connTable").addEventListener("change", async (e) => { const el = e.target; if (el.dataset.conn) await mutate("PUT", `/api/connections/${el.dataset.conn}`, { [el.dataset.f]: el.value }); });
  // plan
  $("#viewSeg").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; planView = b.dataset.view; $$("#viewSeg button").forEach((x) => x.classList.toggle("on", x === b)); renderPlan(); });
  $("#phasePlan").addEventListener("submit", async (e) => {
    e.preventDefault(); const o = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)]));
    document.activeElement?.blur(); await mutate("PUT", "/api/settings", o, "Plan updated");
  });
  $("#clearOv").addEventListener("click", async () => mutate("POST", "/api/days/clear-overrides", null, "Day overrides cleared"));
  let ovT = null;
  $("#dailyTable").addEventListener("input", (e) => {
    const el = e.target; if (!el.dataset.pdate) return;
    if (el.value !== "" && isNaN(Number(el.value))) return;
    clearTimeout(ovT);
    ovT = setTimeout(() => mutate("PUT", `/api/days/${el.dataset.pdate}`, { planned_override: el.value === "" ? null : Number(el.value) }), 250);
  });
  $("#dailyTable").addEventListener("click", (e) => { const a = e.target.closest("[data-rules]"); if (!a) return; e.preventDefault(); ruleDay = a.dataset.rules; renderRules(); gotoTab("rules"); });
  $("#simForm").addEventListener("submit", runSim);
  // rules
  $("#ruleDay").addEventListener("change", (e) => { ruleDay = e.target.value; renderRules(); });
  $("#heat").addEventListener("click", (e) => { const c = e.target.closest("[data-day]"); if (c) { ruleDay = c.dataset.day; renderRules(); } });
  $("#checklist").addEventListener("change", async (e) => { const el = e.target; if (el.dataset.item) await mutate("PUT", `/api/checklist/${ruleDay}`, { item: el.dataset.item, checked: el.checked }); });
  // settings
  $("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault(); const body = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)]));
    document.activeElement?.blur(); await mutate("PUT", "/api/settings", body, "Settings saved: everything recalculated"); runSim();
  });
  $("#themeBtn").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = cur; try { localStorage.setItem("theme", cur); } catch (_) {}
    renderAll(); renderDashboard(); runSim();
  });
}

(async function init() {
  let theme = null, tab = null;
  try { theme = localStorage.getItem("theme"); tab = localStorage.getItem("tab"); } catch (_) {}
  if (!theme && window.matchMedia("(prefers-color-scheme: light)").matches) theme = "light";
  if (theme) document.documentElement.dataset.theme = theme;
  bind();
  S = await api("GET", "/api/state");
  renderAll();
  await loadReport();
  runSim();
  if (tab) gotoTab(tab);
})();
