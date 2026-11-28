"""CSV exports (values) and the XLSX workbook (live formulas driven by a Settings sheet)."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from .config import CHECKLIST_ITEMS, DEFAULT_SETTINGS, GROUP_FLEET, GROUP_SHARED
from .periods import tax_periods

HDR = Font(bold=True, color="FFFFFF")
HDR_FILL = PatternFill("solid", fgColor="1F3A5F")
INPUT_FILL = PatternFill("solid", fgColor="FFF4CC")
SECTION = Font(bold=True, size=12)
MONEY = '"$"#,##0.00;[Red]-"$"#,##0.00'
DATE_FMT = "yyyy-mm-dd"


def _d(s: str | None):
    return date.fromisoformat(s) if s else None


# =====================================================================
# CSV
# =====================================================================
def _write_csv(header, rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([round(v, 2) if isinstance(v, float) else ("" if v is None else v) for v in r])
    return buf.getvalue()


PLAN_COLUMNS = [
    ("day_num", "Day"), ("date", "Date"), ("weekday", "Wkday"), ("planned", "Planned Net/Acct"),
    ("actual", "Actual Net/Acct (journal avg)"), ("effective", "Effective P&L/Acct"), ("fleet_pnl", "Fleet Daily P&L"),
    ("phase", "Phase"), ("phase_cum", "Cumulative Phase Profit"), ("remaining", "Eval/Buffer Remaining"),
    ("status", "Buffer Lock Status"), ("loss_breach", "Loss Breach"),
    ("tdy_gross_per_acct", "Tradeify Gross/Acct"), ("tdy_net", "Tradeify Net Payout"),
    ("mffu_gross_per_acct", "MFFU Gross/Acct"), ("mffu_net", "MFFU Net Payout"),
    ("total_net", "Total Net Payout"), ("tax_reserve", "Tax Reserve"), ("after_tax", "After-Tax Payout"),
    ("cum_net", "Cumulative Net Payout"),
]


def export_csv(rows: list[dict]) -> str:
    """December plan table."""
    out = []
    for r in rows:
        out.append(["BREACH" if (k == "loss_breach" and r[k]) else ("" if k == "loss_breach" else r[k])
                    for k, _ in PLAN_COLUMNS])
    tot = lambda k: sum(r[k] for r in rows)  # noqa: E731
    out.append(["TOTAL", "", "", "", "", tot("effective"), tot("fleet_pnl"), "", "", "", "", "", "",
                tot("tdy_net"), "", tot("mffu_net"), tot("total_net"), tot("tax_reserve"), tot("after_tax"), ""])
    return _write_csv([h for _, h in PLAN_COLUMNS], out)


def export_journal_csv(entries) -> str:
    cols = ["date", "account", "group_name", "net_pnl", "commissions", "contracts", "trades", "wins", "losses",
            "peak_pnl", "low_pnl", "instrument", "session", "setup", "mistakes", "followed_plan", "notes"]
    rows = [[e.get(c) for c in cols] + ["BREACH" if e.get("loss_breach") else ""] for e in entries]
    return _write_csv(cols + ["loss_breach"], rows)


def export_payouts_csv(payouts) -> str:
    cols = ["date", "paid_date", "account", "firm", "group_name", "gross", "net", "status", "tax_save",
            "safe_to_spend", "method", "notes"]
    return _write_csv(cols, [[p.get(c) for c in cols] for p in payouts])


def export_expenses_csv(expenses) -> str:
    cols = ["date", "category", "vendor", "description", "group_name", "account", "qty", "unit_cost", "total",
            "status", "deductible", "notes"]
    return _write_csv(cols, [[x.get(c) for c in cols] for x in expenses])


REPORT_COLS = [("label", "Period"), ("net_pnl", "Net P&L"), ("commissions", "Commissions"),
               ("trading_days", "Trading days"), ("green_days", "Green days"), ("red_days", "Red days"),
               ("best_day", "Best day"), ("worst_day", "Worst day"), ("max_drawdown", "Max drawdown"),
               ("trades", "Trades"), ("wins", "Wins"), ("losses", "Losses"), ("loss_breaches", "Loss breaches"),
               ("payouts_gross", "Payouts gross"), ("payouts_net", "Payouts net (received)"),
               ("payouts_pending_net", "Payouts pending"), ("expenses_paid", "Expenses paid"),
               ("expenses_deductible", "Deductible"), ("net_cash", "Net cash"), ("tax_reserve", "Tax reserve"),
               ("est_tax_on_profit", "Est. tax on profit"), ("safe_to_spend", "Safe to spend"),
               ("after_tax_take_home", "After-tax take-home")]


def export_report_csv(rep: dict) -> str:
    rows = [[b.get(k) for k, _ in REPORT_COLS] for b in rep["breakdown"]]
    rows.append([f"TOTAL {rep['label']} ({rep['group']})"] + [rep["stats"].get(k) for k, _ in REPORT_COLS[1:]])
    return _write_csv([h for _, h in REPORT_COLS], rows)


# =====================================================================
# XLSX
# =====================================================================
SETTING_LABELS = {
    "planned_net_eval": "Planned net / acct: eval", "planned_net_buffer": "Planned net / acct: buffer phase",
    "planned_net_funded": "Planned net / acct: funded (after buffer)",
    "daily_max_loss": "Daily max loss / account", "gross_target_low": "Gross target low",
    "gross_target_high": "Gross target high", "eval_target": "Eval profit target / account",
    "consistency_limit_pct": "Eval consistency limit % (eval only)", "buffer_days": "Buffer-building days",
    "buffer_required": "Funded buffer required", "lock_threshold": "Lock threshold",
    "lock_floor": "Locked drawdown floor", "starting_balance": "Starting balance",
    "tdy_accounts": "Tradeify accounts", "tdy_min_withdrawal": "Tradeify min withdrawal",
    "tdy_split": "Tradeify split", "mffu_accounts": "MFFU accounts", "mffu_min_withdrawal": "MFFU min withdrawal",
    "mffu_split": "MFFU split", "tax_rate": "Tax reserve rate (total)", "state_tax_rate": "Oklahoma share of rate",
    "risk_safe_stopouts": "SAFE if cushion >= N stop-outs", "risk_danger_stopouts": "DANGER if cushion < N stop-outs",
    "mnq_point_value": "MNQ $/point", "contracts": "Contracts", "contracts_min": "Min contracts",
    "contracts_max": "Max contracts", "commission_rt_per_contract": "Commission RT / contract",
    "stop_pts": "Stop (pts)", "breakeven_trigger_pts": "BE trigger (pts)", "breakeven_offset_pts": "BE offset (pts)",
    "take_profit_pts": "Take profit (pts)", "apex_payout_source": "Apex PA payout (source)",
    "personal_take_home": "Personal take-home", "prop_allocation": "Prop allocation",
    "apex_pa_daily_pace": "Apex PA daily pace (context)",
}


def _header(ws, headers, row=1, freeze_col=1):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill = HDR, HDR_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = 32
    ws.freeze_panes = ws.cell(row=row + 1, column=freeze_col)


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _name(wb, name, ref):
    wb.defined_names[name] = DefinedName(name, attr_text=ref)


def export_xlsx(st: dict, applicable_items: dict) -> bytes:
    s = st["settings"]
    wb = Workbook()

    # ---------------- Settings ----------------
    ws = wb.active
    ws.title = "Settings"
    _header(ws, ["Parameter", "Value", "Name"])
    for i, key in enumerate(DEFAULT_SETTINGS, start=2):
        ws.cell(i, 1, SETTING_LABELS.get(key, key))
        c = ws.cell(i, 2, s[key])
        c.fill = INPUT_FILL
        if key.endswith("_split") or key in ("tax_rate", "state_tax_rate"):
            c.number_format = "0.00%"
        ws.cell(i, 3, f"S_{key}")
        _name(wb, f"S_{key}", f"Settings!$B${i}")
    _widths(ws, [42, 14, 30])
    note = len(DEFAULT_SETTINGS) + 3
    ws.cell(note, 1, "All figures are estimates. Yellow cells are inputs; everything else is a formula.").font = Font(italic=True)

    accounts = {a["id"]: a for a in st["accounts"]}

    # ---------------- Journal ----------------
    j = wb.create_sheet("Journal")
    jh = ["Date", "Week start", "Month", "Quarter", "Account", "Group", "Net P&L", "Commissions", "Gross P&L",
          "Contracts", "Trades", "Wins", "Losses", "Session", "Setup", "Mistakes", "Followed plan", "Notes",
          "Daily loss limit", "Loss breach"]
    _header(j, jh, freeze_col=2)
    entries = st["entries"]
    jl = max(2, len(entries) + 1)
    for r, e in enumerate(entries, start=2):
        j.cell(r, 1, _d(e["date"])).number_format = DATE_FMT
        j[f"B{r}"] = f"=A{r}-WEEKDAY(A{r},3)"
        j[f"C{r}"] = f"=DATE(YEAR(A{r}),MONTH(A{r}),1)"
        j[f"D{r}"] = f'="Q"&ROUNDUP(MONTH(A{r})/3,0)&" "&YEAR(A{r})'
        j[f"B{r}"].number_format = DATE_FMT
        j[f"C{r}"].number_format = "mmm yyyy"
        j.cell(r, 5, e["account"]); j.cell(r, 6, e["group_name"])
        j.cell(r, 7, e["net_pnl"]).fill = INPUT_FILL
        j.cell(r, 8, e["commissions"] or 0)
        j[f"I{r}"] = f"=G{r}+H{r}"
        for col, k in zip(range(10, 19), ["contracts", "trades", "wins", "losses", "session", "setup", "mistakes",
                                          "followed_plan", "notes"]):
            j.cell(r, col, e.get(k))
        j.cell(r, 19, (accounts.get(e["account_id"]) or {}).get("daily_loss_limit") or 0)
        j[f"T{r}"] = f'=IF(AND(S{r}>0,G{r}<-S{r}),"BREACH","")'
        for col in "GHIS":
            j[f"{col}{r}"].number_format = MONEY
    _widths(j, [11, 11, 10, 9, 11, 11, 11, 11, 11, 9, 8, 7, 7, 11, 14, 14, 9, 30, 10, 9])
    J = lambda col: f"Journal!${col}$2:${col}${jl}"  # noqa: E731

    # ---------------- Payouts ----------------
    p = wb.create_sheet("Payouts")
    _header(p, ["Requested", "Cash date", "Account", "Firm", "Group", "Gross", "Net received", "Status",
                f"Save for tax", "Safe to spend", "Method", "Notes"], freeze_col=2)
    pays = st["payouts"]
    pl = max(2, len(pays) + 1)
    for r, x in enumerate(pays, start=2):
        p.cell(r, 1, _d(x["date"])).number_format = DATE_FMT
        p.cell(r, 2, _d(x.get("paid_date") or x["date"])).number_format = DATE_FMT
        p.cell(r, 3, x["account"]); p.cell(r, 4, x["firm"]); p.cell(r, 5, x["group_name"])
        p.cell(r, 6, x["gross"]).fill = INPUT_FILL
        p.cell(r, 7, x["net"]).fill = INPUT_FILL
        p.cell(r, 8, x["status"])
        p[f"I{r}"] = f'=IF(H{r}="denied",0,G{r}*S_tax_rate)'
        p[f"J{r}"] = f'=IF(H{r}="denied",0,G{r}-I{r})'
        p.cell(r, 11, x.get("method")); p.cell(r, 12, x.get("notes"))
        for col in "FGIJ":
            p[f"{col}{r}"].number_format = MONEY
    _widths(p, [11, 11, 11, 10, 11, 12, 13, 10, 12, 13, 10, 40])
    P = lambda col: f"Payouts!${col}$2:${col}${pl}"  # noqa: E731

    # ---------------- Expenses ----------------
    x = wb.create_sheet("Expenses")
    _header(x, ["Date", "Category", "Vendor", "Description", "Group", "Account", "Qty", "Unit cost", "Total",
                "Status", "Deductible (1/0)", "Notes"], freeze_col=2)
    exps = st["expenses"]
    xl = max(2, len(exps) + 1)
    for r, e in enumerate(exps, start=2):
        x.cell(r, 1, _d(e["date"])).number_format = DATE_FMT
        for col, k in zip(range(2, 7), ["category", "vendor", "description", "group_name", "account"]):
            x.cell(r, col, e.get(k))
        x.cell(r, 7, e["qty"]).fill = INPUT_FILL
        x.cell(r, 8, e["unit_cost"]).fill = INPUT_FILL
        x[f"I{r}"] = f"=G{r}*H{r}"
        x.cell(r, 10, e["status"]); x.cell(r, 11, int(e.get("deductible") or 0)); x.cell(r, 12, e.get("notes"))
        for col in "HI":
            x[f"{col}{r}"].number_format = MONEY
    X = lambda col: f"Expenses!${col}$2:${col}${xl}"  # noqa: E731
    b = xl + 2
    block = [
        ("Total (paid + planned)", f"=SUM({X('I')})"),
        ("Paid", f'=SUMIFS({X("I")},{X("J")},"paid")'),
        ("Planned", f'=SUMIFS({X("I")},{X("J")},"planned")'),
        ("Prop allocation", "=S_prop_allocation"),
        ("Startup prop reserve left", f"=B{b + 3}-B{b}"),
        ("25k fleet + shared costs (plan)", f'=SUMIFS({X("I")},{X("E")},"{GROUP_FLEET}")+SUMIFS({X("I")},{X("E")},"{GROUP_SHARED}")'),
    ]
    for k, (lab, f) in enumerate(block):
        x.cell(b + k, 1, lab).font = Font(bold=True)
        c = x.cell(b + k, 2, f)
        c.number_format, c.font = MONEY, Font(bold=True)
    _name(wb, "PlanCosts", f"Expenses!$B${b + 5}")
    _widths(x, [11, 12, 12, 44, 11, 11, 6, 10, 11, 9, 10, 30])

    # ---------------- Tax payments ----------------
    tp = wb.create_sheet("TaxPayments")
    _header(tp, ["Date", "Tax year", "Period", "Jurisdiction", "Amount", "Notes"])
    tpays = st["tax_payments"]
    tl = max(2, len(tpays) + 1)
    for r, t in enumerate(tpays, start=2):
        tp.cell(r, 1, _d(t["date"])).number_format = DATE_FMT
        tp.cell(r, 2, t["tax_year"]); tp.cell(r, 3, t["period"]); tp.cell(r, 4, t["jurisdiction"])
        tp.cell(r, 5, t["amount"]).number_format = MONEY
        tp.cell(r, 6, t.get("notes"))
    _widths(tp, [11, 9, 8, 12, 12, 40])
    TP = lambda col: f"TaxPayments!${col}$2:${col}${tl}"  # noqa: E731

    # ---------------- Tax (formulas) ----------------
    t = wb.create_sheet("Tax")
    year = st["tax"]["year"]
    t["A1"] = f"Estimated taxes {year}: cash basis (payout received date). ESTIMATES ONLY."
    t["A1"].font = SECTION
    th = ["Period", "Start", "End", "Due", "Income (net payouts)", "Deductible expenses", "YTD income",
          "YTD deductible", "YTD est. liability", "Est. due this period", "Federal (1040-ES)",
          "Oklahoma (OW-8-ES)", "Paid federal", "Paid Oklahoma", "Remaining", "Reserve rule (35.5% of income)"]
    _header(t, th, row=3, freeze_col=2)
    for i, per in enumerate(tax_periods(year)):
        r = 4 + i
        t.cell(r, 1, per["label"])
        for col, k in ((2, "start"), (3, "end"), (4, "due")):
            t.cell(r, col, per[k]).number_format = DATE_FMT
        t[f"E{r}"] = (f'=SUMIFS({P("G")},{P("H")},"paid",{P("B")},">="&B{r},{P("B")},"<="&C{r})')
        t[f"F{r}"] = (f'=SUMIFS({X("I")},{X("J")},"paid",{X("K")},1,{X("A")},">="&B{r},{X("A")},"<="&C{r})')
        t[f"G{r}"] = f"=E{r}" if i == 0 else f"=G{r - 1}+E{r}"
        t[f"H{r}"] = f"=F{r}" if i == 0 else f"=H{r - 1}+F{r}"
        t[f"I{r}"] = f"=MAX(0,G{r}-H{r})*S_tax_rate"
        t[f"J{r}"] = f"=I{r}" if i == 0 else f"=I{r}-I{r - 1}"
        t[f"L{r}"] = f"=IF(S_tax_rate=0,0,J{r}*MIN(S_state_tax_rate,S_tax_rate)/S_tax_rate)"
        t[f"K{r}"] = f"=J{r}-L{r}"
        t[f"M{r}"] = f'=SUMIFS({TP("E")},{TP("B")},{year},{TP("C")},{per["period"]},{TP("D")},"Federal")'
        t[f"N{r}"] = f'=SUMIFS({TP("E")},{TP("B")},{year},{TP("C")},{per["period"]},{TP("D")},"Oklahoma")'
        t[f"O{r}"] = f"=J{r}-M{r}-N{r}"
        t[f"P{r}"] = f"=E{r}*S_tax_rate"
        for col in "EFGHIJKLMNOP":
            t[f"{col}{r}"].number_format = MONEY
    t["A9"] = "TOTAL"
    t["A9"].font = Font(bold=True)
    for col in "EFJKLMNOP":
        t[f"{col}9"] = f"=SUM({col}4:{col}7)"
        t[f"{col}9"].number_format, t[f"{col}9"].font = MONEY, Font(bold=True)
    t["A11"] = "Tax money that should be in savings now (reserve rule - payments made)"
    t["E11"] = f"=P9-M9-N9"
    t["E11"].number_format, t["E11"].font = MONEY, Font(bold=True)
    t["A12"] = ("Prop-firm payouts are usually 1099 contractor income (ordinary income + self-employment tax), "
                "not Section 1256 60/40. Confirm with a tax professional.")
    t["A12"].font = Font(italic=True)
    _widths(t, [24, 11, 11, 11, 14, 14, 13, 13, 14, 14, 14, 14, 12, 12, 12, 16])

    # ---------------- Periods (formulas) ----------------
    pr = wb.create_sheet("Periods")
    pr["A1"] = "Period summaries (formulas over Journal, Payouts, Expenses)"
    pr["A1"].font = SECTION
    all_dates = [e["date"] for e in entries] + [y.get("paid_date") or y["date"] for y in pays] + \
                [e["date"] for e in exps if e.get("date")]
    dmin = _d(min(all_dates)) if all_dates else date(2026, 12, 1)
    dmax = max(_d(max(all_dates)) if all_dates else date(2026, 12, 31), date(2026, 12, 31))
    cols = ["Period start", "Period end", "Net P&L (accounts)", "Trading days", "Green acct-days",
            "Red acct-days", "Payouts net (received)", "Expenses paid", "Net cash", "Tax reserve",
            "Safe to spend", "After-tax take-home"]
    row = 3

    def section(title, periods):
        nonlocal row
        pr.cell(row, 1, title).font = SECTION
        row += 1
        for i, h in enumerate(cols, 1):
            c = pr.cell(row, i, h)
            c.font, c.fill = HDR, HDR_FILL
            c.alignment = Alignment(wrap_text=True, horizontal="center")
        row += 1
        for (ps, pe) in periods:
            r = row
            pr.cell(r, 1, ps).number_format = DATE_FMT
            pr.cell(r, 2, pe).number_format = DATE_FMT
            rng = f'{J("A")},">="&A{r},{J("A")},"<="&B{r}'
            pr[f"C{r}"] = f"=SUMIFS({J('G')},{rng})"
            pr[f"D{r}"] = (f'=SUMPRODUCT(({J("A")}>=A{r})*({J("A")}<=B{r})/'
                           f'COUNTIFS({J("A")},{J("A")}&""))' if entries else "=0")
            pr[f"E{r}"] = f'=COUNTIFS({rng},{J("G")},">0")'
            pr[f"F{r}"] = f'=COUNTIFS({rng},{J("G")},"<0")'
            pr[f"G{r}"] = f'=SUMIFS({P("G")},{P("H")},"paid",{P("B")},">="&A{r},{P("B")},"<="&B{r})'
            pr[f"H{r}"] = f'=SUMIFS({X("I")},{X("J")},"paid",{X("A")},">="&A{r},{X("A")},"<="&B{r})'
            pr[f"I{r}"] = f"=G{r}-H{r}"
            pr[f"J{r}"] = f"=G{r}*S_tax_rate"
            pr[f"K{r}"] = f"=G{r}-J{r}"
            pr[f"L{r}"] = f"=G{r}-J{r}-H{r}"
            for col in "CGHIJKL":
                pr[f"{col}{r}"].number_format = MONEY
            row += 1
        row += 1

    def months(a, z):
        out, d = [], a.replace(day=1)
        while d <= z:
            nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            out.append((d, nxt - timedelta(days=1)))
            d = nxt
        return out

    wk0 = dmin - timedelta(days=dmin.weekday())
    weeks, d = [], wk0
    while d <= dmax:
        weeks.append((d, d + timedelta(days=6)))
        d += timedelta(days=7)
    quarters = sorted({(date(m.year, (m.month - 1) // 3 * 3 + 1, 1)) for m, _ in months(dmin, dmax)})
    qranges = [(q, months(date(q.year, q.month + 2, 1), date(q.year, q.month + 2, 1))[0][1]) for q in quarters]
    yranges = [(date(y, 1, 1), date(y, 12, 31)) for y in range(dmin.year, dmax.year + 1)]
    section("Weekly (Mon-Sun)", weeks)
    section("Monthly", months(dmin, dmax))
    section("Quarterly (calendar)", qranges)
    section("Yearly", yranges)
    _widths(pr, [12, 12, 15, 10, 10, 10, 15, 13, 13, 13, 13, 15])

    # ---------------- Accounts snapshot ----------------
    ac = wb.create_sheet("Accounts")
    ah = ["Account", "Firm", "Program", "Group", "Status", "Phase / label", "Balance", "Drawdown floor",
          "Cushion", "Stop-outs left", "Risk", "Withdrawable now", "Payout eligible", "Lifetime P&L",
          "Payouts gross", "Payouts net (paid)", "Eval consistency %"]
    _header(ac, ah, freeze_col=2)
    for r, a in enumerate(st["account_states"], start=2):
        vals = [a["name"], a["firm"], a["program"], a["group_name"], a["status"], a["label"], a["balance"],
                a["floor"], a["cushion"], round(a["stopouts"], 1), a["risk"], a["withdrawable"],
                "YES" if a["eligible"] else "", a["lifetime_pnl"], a["payouts_gross"], a["payouts_net_paid"],
                round(a["eval_consistency_pct"], 1)]
        for c, v in enumerate(vals, 1):
            cell = ac.cell(r, c, v)
            if c in (7, 8, 9, 12, 14, 15, 16):
                cell.number_format = MONEY
    ac.cell(len(st["account_states"]) + 3, 1,
            "Snapshot at export time. Drawdown/phase logic is computed by the app from your journal.").font = Font(italic=True)
    _widths(ac, [11, 10, 16, 11, 9, 30, 12, 12, 11, 9, 9, 13, 9, 12, 12, 13, 10])

    # ---------------- Plan (December projection, live formulas) ----------------
    d_ = wb.create_sheet("Plan")
    heads = ["Day", "Date", "Wkday", "Planned Net/Acct", "Actual Net/Acct (journal avg)", "Effective P&L/Acct",
             "Fleet Daily P&L", "Phase", "Cumulative Phase Profit", "Eval/Buffer Remaining",
             "Locked?", "Buffer Lock Status", "Loss Breach", "Tradeify Gross/Acct",
             "Tradeify Withdrawn/Acct (to date)", "Tradeify Net Payout", "MFFU Gross/Acct",
             "MFFU Withdrawn/Acct (to date)", "MFFU Net Payout", "Total Net Payout",
             "Tax Reserve", "After-Tax Payout", "Cumulative Net Payout", "Cumulative After-Tax", "Notes",
             "Planned override"]
    _header(d_, heads, freeze_col=3)
    days = st["plan"]["rows"]
    first, last = 2, 1 + len(days)
    for idx, day in enumerate(days):
        r, pv = first + idx, first + idx - 1
        is_first = idx == 0
        fday = f'COUNTIF(H${first}:H{r},"Funded")'
        d_.cell(r, 1, idx + 1)
        d_.cell(r, 2, _d(day["date"])).number_format = "ddd mmm d"
        d_.cell(r, 3, f'=TEXT(B{r},"ddd")')
        d_[f"D{r}"] = (f'=IF(Z{r}<>"",Z{r},IF(H{r}="Eval",S_planned_net_eval,'
                       f'IF({fday}<=S_buffer_days,S_planned_net_buffer,S_planned_net_funded)))')
        d_.cell(r, 5, day["actual"]).fill = INPUT_FILL
        d_.cell(r, 6, f'=IF(E{r}="",D{r},E{r})')
        d_.cell(r, 7, f"=F{r}*(S_tdy_accounts+S_mffu_accounts)")
        d_.cell(r, 8, '="Eval"' if is_first else f'=IF(AND(H{pv}="Eval",I{pv}>=S_eval_target),"Funded",H{pv})')
        d_.cell(r, 9, f"=F{r}" if is_first else f"=IF(H{r}=H{pv},I{pv}+F{r},F{r})")
        d_.cell(r, 10, f'=IF(H{r}="Eval",MAX(0,S_eval_target-I{r}),MAX(0,S_buffer_required-I{r}))')
        lock_now = f'AND(H{r}="Funded",{fday}>=S_buffer_days,I{r}>=S_lock_threshold)'
        d_.cell(r, 11, f"={lock_now}" if is_first else f"=OR(K{pv},{lock_now})")
        d_.cell(r, 12, f'=IF(H{r}="Eval",IF(I{r}>=S_eval_target,"EVAL PASSED","In Eval"),'
                       f'IF(K{r},"LOCKED ($"&TEXT(S_lock_floor,"#,##0")&")","Building Buffer"))')
        d_.cell(r, 13, f'=IF(F{r}<-S_daily_max_loss,"BREACH","")')
        for gcol, wcol, ncol, key in (("N", "O", "P", "tdy"), ("Q", "R", "S", "mffu")):
            prev_w = "0" if is_first else f"{wcol}{pv}"
            avail = f"(I{r}-S_buffer_required-{prev_w})"
            d_[f"{gcol}{r}"] = (f'=IF(AND(H{r}="Funded",{fday}>S_buffer_days,F{r}>0,'
                                f'{avail}>=S_{key}_min_withdrawal),{avail},0)')
            d_[f"{wcol}{r}"] = f"={prev_w}+{gcol}{r}"
            d_[f"{ncol}{r}"] = f"={gcol}{r}*S_{key}_split*S_{key}_accounts"
        d_[f"T{r}"] = f"=P{r}+S{r}"
        d_[f"U{r}"] = f"=T{r}*S_tax_rate"
        d_[f"V{r}"] = f"=T{r}-U{r}"
        d_[f"W{r}"] = f"=T{r}" if is_first else f"=W{pv}+T{r}"
        d_[f"X{r}"] = f"=V{r}" if is_first else f"=X{pv}+V{r}"
        d_[f"Y{r}"] = day.get("notes") or ""
        d_.cell(r, 26, day.get("planned_override")).fill = INPUT_FILL
        for col in "DEFGIJNOPQRSTUVWXZ":
            d_[f"{col}{r}"].number_format = MONEY
    tr = last + 1
    d_.cell(tr, 1, "TOTAL").font = Font(bold=True)
    for col in "FGPSTUV":
        c = d_[f"{col}{tr}"]
        c.value, c.font, c.number_format = f"=SUM({col}{first}:{col}{last})", Font(bold=True), MONEY
    d_.conditional_formatting.add(f"A{first}:Z{last}", FormulaRule(formula=[f'$E{first}<>""'],
                                  fill=PatternFill("solid", fgColor="E8F4EA")))
    d_.conditional_formatting.add(f"M{first}:M{last}", CellIsRule(operator="equal", formula=['"BREACH"'],
                                  fill=PatternFill("solid", fgColor="F8D0D0")))
    _widths(d_, [5, 11, 6, 11, 12, 11, 12, 8, 12, 12, 8, 17, 9, 11, 12, 13, 11, 12, 13, 13, 12, 13, 13, 13, 24, 11])

    # ---------------- Plan Summary ----------------
    sm = wb.create_sheet("Plan Summary")
    _header(sm, ["KPI (Dec plan: journal actuals + plan)", "Value"])
    D = f"Plan!{{c}}{first}:{{c}}{last}"
    kp = [
        ("Gross fleet P&L (all phases)", f"=SUM({D.format(c='G')})"),
        ("Eval-phase fleet P&L", f'=SUMIF({D.format(c="H")},"Eval",{D.format(c="G")})'),
        ("Funded-phase fleet P&L", f'=SUMIF({D.format(c="H")},"Funded",{D.format(c="G")})'),
        ("Locked buffer capital (left in accounts)",
         f'=IF(Plan!H{last}="Funded",MAX(0,Plan!I{last}-Plan!O{last})*S_tdy_accounts'
         f'+MAX(0,Plan!I{last}-Plan!R{last})*S_mffu_accounts,0)'),
        ("Tradeify net payouts", f"=SUM({D.format(c='P')})"),
        ("MFFU net payouts", f"=SUM({D.format(c='S')})"),
        ("Total net payouts", "=B6+B7"),
        ("Tax reserve", "=B8*S_tax_rate"),
        ("After-tax payouts", "=B8-B9"),
        ("Fleet + shared costs", "=PlanCosts"),
        ("True after-tax take-home", "=B10-B11"),
        ("ROI on costs", "=IF(B11=0,0,B12/B11)"),
    ]
    for i, (lab, f) in enumerate(kp, start=2):
        sm.cell(i, 1, lab)
        sm.cell(i, 2, f).number_format = "0.0%" if "ROI" in lab else MONEY
    _widths(sm, [44, 18])

    # ---------------- Checklist ----------------
    ck = wb.create_sheet("Checklist")
    items = list(CHECKLIST_ITEMS)
    _header(ck, ["Date"] + [label for _, label in items] + ["Done", "Applicable", "Adherence"], freeze_col=2)
    n_items = len(items)
    done_col, app_col = get_column_letter(n_items + 2), get_column_letter(n_items + 3)
    last_item = get_column_letter(n_items + 1)
    for i, day in enumerate(days, start=2):
        ck.cell(i, 1, day["date"])
        ds = st["checklist"].get(day["date"], {})
        appl = applicable_items[day["date"]]
        for jx, (key, _) in enumerate(items, start=2):
            ck.cell(i, jx, (1 if ds.get(key) else 0) if key in appl else "n/a")
        ck[f"{done_col}{i}"] = f"=SUM(B{i}:{last_item}{i})"
        ck[f"{app_col}{i}"] = f"=COUNT(B{i}:{last_item}{i})"
        ck.cell(i, n_items + 4, f"=IF({app_col}{i}=0,0,{done_col}{i}/{app_col}{i})").number_format = "0%"
    for jx in range(2, n_items + 2):
        ck.column_dimensions[get_column_letter(jx)].width = 14

    # ---------------- Copier ----------------
    cp = wb.create_sheet("Copier")
    _header(cp, ["Conn", "Label", "Accounts", "Copy Group", "Role"])
    for i, cn in enumerate(st["connections"], start=2):
        for jx, k in enumerate(("slot", "label", "accounts", "copy_group", "role"), start=1):
            cp.cell(i, jx, cn[k])
    _widths(cp, [6, 32, 10, 26, 32])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
