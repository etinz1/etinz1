"""CSV (computed values) and XLSX (live formulas driven by a Settings sheet) exports."""
from __future__ import annotations

import csv
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from .config import CHECKLIST_ITEMS, DEFAULT_SETTINGS

CSV_COLUMNS = [
    ("day_num", "Day"), ("date", "Date"), ("weekday", "Wkday"), ("planned", "Planned Net/Acct"),
    ("actual", "Actual Net/Acct"), ("effective", "Effective P&L/Acct"), ("fleet_pnl", "Fleet Daily P&L"),
    ("phase", "Phase"), ("phase_cum", "Cumulative Phase Profit"), ("remaining", "Eval/Buffer Remaining"),
    ("status", "Buffer Lock Status"), ("loss_breach", "Loss Breach"),
    ("tdy_gross_per_acct", "Tradeify Gross/Acct"), ("tdy_net", "Tradeify (5x) Net Payout"),
    ("mffu_gross_per_acct", "MFFU Gross/Acct"), ("mffu_net", "MFFU (2x) Net Payout"),
    ("total_net", "Total Net Payout"), ("tax_reserve", "Tax Reserve"), ("after_tax", "After-Tax Payout"),
    ("cum_net", "Cumulative Net Payout"),
]

SETTING_LABELS = {
    "planned_net_per_acct": "Planned net / account / day",
    "daily_max_loss": "Daily max loss / account (hard lockout)",
    "gross_target_low": "Gross target low", "gross_target_high": "Gross target high",
    "eval_target": "Eval profit target / account", "consistency_limit_pct": "Consistency limit %",
    "buffer_days": "Buffer-building days (no payouts)", "buffer_required": "Funded buffer required", "lock_threshold": "Lock threshold (funded profit)",
    "lock_floor": "Locked drawdown floor", "starting_balance": "Starting balance",
    "tdy_accounts": "Tradeify accounts", "tdy_min_withdrawal": "Tradeify min withdrawal",
    "tdy_split": "Tradeify profit split", "mffu_accounts": "MFFU accounts",
    "mffu_min_withdrawal": "MFFU min withdrawal", "mffu_split": "MFFU profit split",
    "tax_rate": "1099 tax reserve rate", "mnq_point_value": "MNQ $ / point", "contracts": "Contracts",
    "contracts_min": "Min contracts", "contracts_max": "Max contracts",
    "commission_rt_per_contract": "Commission RT / contract", "stop_pts": "Stop (pts)",
    "breakeven_trigger_pts": "Breakeven trigger (pts)", "breakeven_offset_pts": "Breakeven offset (pts)",
    "take_profit_pts": "Take profit (pts)", "apex_payout_source": "Apex PA payout (source)",
    "personal_take_home": "Personal take-home (untouched)", "prop_allocation": "Prop allocation",
    "apex_pa_daily_pace": "Apex PA daily pace (context only)",
}

HDR = Font(bold=True, color="FFFFFF")
HDR_FILL = PatternFill("solid", fgColor="1F3A5F")
INPUT_FILL = PatternFill("solid", fgColor="FFF4CC")
MONEY = '"$"#,##0.00;[Red]-"$"#,##0.00'


def export_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([h for _, h in CSV_COLUMNS])
    for r in rows:
        out = []
        for k, _ in CSV_COLUMNS:
            v = r[k]
            if k == "loss_breach":
                v = "BREACH" if v else ""
            elif k == "actual" and v is None:
                v = ""
            elif isinstance(v, float):
                v = round(v, 2)
            out.append(v)
        w.writerow(out)
    tot = lambda k: round(sum(r[k] for r in rows), 2)  # noqa: E731
    w.writerow(["TOTAL", "", "", "", "", tot("effective"), tot("fleet_pnl"), "", "", "", "", "",
                "", tot("tdy_net"), "", tot("mffu_net"), tot("total_net"), tot("tax_reserve"),
                tot("after_tax"), ""])
    return buf.getvalue()


def _header(ws, headers, row=1):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill = HDR, HDR_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = 32
    ws.freeze_panes = ws.cell(row=row + 1, column=3)


def export_xlsx(settings: dict, days: list[dict], costs: list[dict], connections: list[dict],
                checklist: dict, applicable_items: dict) -> bytes:
    wb = Workbook()

    # ---------------- Settings (named cells) ----------------
    ws = wb.active
    ws.title = "Settings"
    _header(ws, ["Parameter", "Value", "Name"])
    ws.freeze_panes = "A2"
    for i, key in enumerate(DEFAULT_SETTINGS, start=2):
        ws.cell(row=i, column=1, value=SETTING_LABELS.get(key, key))
        c = ws.cell(row=i, column=2, value=settings[key])
        c.fill = INPUT_FILL
        if key.endswith("_split") or key == "tax_rate":
            c.number_format = "0.0%"
        ws.cell(row=i, column=3, value=f"S_{key}")
        wb.defined_names[f"S_{key}"] = DefinedName(f"S_{key}", attr_text=f"Settings!$B${i}")
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 30

    # ---------------- Daily (live formulas) ----------------
    d = wb.create_sheet("Daily")
    heads = ["Day", "Date", "Wkday", "Planned Net/Acct", "Actual Net/Acct", "Effective P&L/Acct",
             "Fleet Daily P&L", "Phase", "Cumulative Phase Profit", "Eval/Buffer Remaining",
             "Locked?", "Buffer Lock Status", "Loss Breach", "Tradeify Gross/Acct",
             "Tradeify Withdrawn/Acct (to date)", "Tradeify (5x) Net Payout", "MFFU Gross/Acct",
             "MFFU Withdrawn/Acct (to date)", "MFFU (2x) Net Payout", "Total Net Payout",
             "Tax Reserve", "After-Tax Payout", "Cumulative Net Payout",
             "Cumulative After-Tax", "Notes"]
    _header(d, heads)
    first = 2
    last = first + len(days) - 1
    for idx, day in enumerate(days):
        r = first + idx
        p = r - 1
        is_first = idx == 0
        d.cell(r, 1, idx + 1)
        dc = d.cell(r, 2, date.fromisoformat(day["date"]))
        dc.number_format = "ddd mmm d"
        d.cell(r, 3, f'=TEXT(B{r},"ddd")')
        d.cell(r, 4, day["planned"]).fill = INPUT_FILL
        ac = d.cell(r, 5, day["actual"])
        ac.fill = INPUT_FILL
        d.cell(r, 6, f'=IF(E{r}="",D{r},E{r})')
        d.cell(r, 7, f"=F{r}*(S_tdy_accounts+S_mffu_accounts)")
        d.cell(r, 8, '="Eval"' if is_first else
               f'=IF(AND(H{p}="Eval",I{p}>=S_eval_target),"Funded",H{p})')
        d.cell(r, 9, f"=F{r}" if is_first else f"=IF(H{r}=H{p},I{p}+F{r},F{r})")
        d.cell(r, 10, f'=IF(H{r}="Eval",MAX(0,S_eval_target-I{r}),MAX(0,S_buffer_required-I{r}))')
        fday = f'COUNTIF(H${first}:H{r},"Funded")'   # funded session number
        lock_now = f'AND(H{r}="Funded",{fday}>=S_buffer_days,I{r}>=S_lock_threshold)'
        d.cell(r, 11, f"={lock_now}" if is_first else f"=OR(K{p},{lock_now})")
        d.cell(r, 12, f'=IF(H{r}="Eval",IF(I{r}>=S_eval_target,"EVAL PASSED","In Eval"),'
                      f'IF(K{r},"LOCKED ($"&TEXT(S_lock_floor,"#,##0")&")","Building Buffer"))')
        d.cell(r, 13, f'=IF(F{r}<-S_daily_max_loss,"BREACH","")')
        for gcol, wcol, ncol, key in (("N", "O", "P", "tdy"), ("Q", "R", "S", "mffu")):
            prev_w = "0" if is_first else f"{wcol}{p}"
            avail = f"(I{r}-S_buffer_required-{prev_w})"
            d[f"{gcol}{r}"] = (f'=IF(AND(H{r}="Funded",{fday}>S_buffer_days,F{r}>0,{avail}>=S_{key}_min_withdrawal),{avail},0)')
            d[f"{wcol}{r}"] = f"={prev_w}+{gcol}{r}"
            d[f"{ncol}{r}"] = f"={gcol}{r}*S_{key}_split*S_{key}_accounts"
        d[f"T{r}"] = f"=P{r}+S{r}"
        d[f"U{r}"] = f"=T{r}*S_tax_rate"
        d[f"V{r}"] = f"=T{r}-U{r}"
        d[f"W{r}"] = f"=T{r}" if is_first else f"=W{p}+T{r}"
        d[f"X{r}"] = f"=V{r}" if is_first else f"=X{p}+V{r}"
        d[f"Y{r}"] = day.get("notes") or ""
        for col in "DEFGIJNOPQRSTUVWX":
            d[f"{col}{r}"].number_format = MONEY
    tr = last + 1
    d.cell(tr, 1, "TOTAL").font = Font(bold=True)
    for col in "FGPSTUV":
        c = d[f"{col}{tr}"]
        c.value = f"=SUM({col}{first}:{col}{last})"
        c.font, c.number_format = Font(bold=True), MONEY
    rng = f"A{first}:Y{last}"
    d.conditional_formatting.add(rng, FormulaRule(formula=[f'$E{first}<>""'],
                                                  fill=PatternFill("solid", fgColor="E8F4EA")))
    d.conditional_formatting.add(f"M{first}:M{last}", CellIsRule(operator="equal", formula=['"BREACH"'],
                                 fill=PatternFill("solid", fgColor="F8D0D0")))
    widths = [5, 11, 6, 11, 11, 11, 12, 8, 12, 12, 8, 17, 9, 11, 12, 13, 11, 12, 13, 13, 12, 13, 13, 13, 30]
    for i, w in enumerate(widths, 1):
        d.column_dimensions[get_column_letter(i)].width = w

    # ---------------- Costs ----------------
    c = wb.create_sheet("Costs")
    _header(c, ["Date", "Category", "Description", "Qty", "Unit Cost", "Total"])
    c.freeze_panes = "A2"
    for i, row in enumerate(costs, start=2):
        c.cell(i, 1, row["date"]); c.cell(i, 2, row["category"]); c.cell(i, 3, row["description"])
        c.cell(i, 4, row["qty"]).fill = INPUT_FILL
        c.cell(i, 5, row["unit_cost"]).fill = INPUT_FILL
        c.cell(i, 5).number_format = MONEY
        c.cell(i, 6, f"=D{i}*E{i}").number_format = MONEY
    ce = max(2, len(costs) + 1)
    base = ce + 2
    labels = [
        ("Total spend", f"=SUM(F2:F{ce})"),
        ("Prop allocation", "=S_prop_allocation"),
        ("Remaining prop reserve cushion", f"=B{base + 1}-B{base}"),
        ("Apex PA payout (source)", "=S_apex_payout_source"),
        ("Personal take-home (untouched)", "=S_personal_take_home"),
    ]
    for j, (lab, f) in enumerate(labels):
        c.cell(base + j, 1, lab).font = Font(bold=True)
        cell = c.cell(base + j, 2, f)
        cell.number_format, cell.font = MONEY, Font(bold=True)
    wb.defined_names["TotalCosts"] = DefinedName("TotalCosts", attr_text=f"Costs!$B${base}")
    c.column_dimensions["A"].width = 32; c.column_dimensions["B"].width = 14
    c.column_dimensions["C"].width = 52

    # ---------------- Summary ----------------
    sm = wb.create_sheet("Summary", 1)
    _header(sm, ["KPI (month-end projection: actuals + plan)", "Value"])
    sm.freeze_panes = "A2"
    D = f"Daily!{{c}}{first}:{{c}}{last}"
    kp = [
        ("Gross fleet P&L (all phases)", f"=SUM({D.format(c='G')})"),
        ("Eval-phase fleet P&L", f'=SUMIF({D.format(c="H")},"Eval",{D.format(c="G")})'),
        ("Funded-phase fleet P&L", f'=SUMIF({D.format(c="H")},"Funded",{D.format(c="G")})'),
        ("Locked buffer capital (left in accounts)",
         f'=IF(Daily!H{last}="Funded",MAX(0,Daily!I{last}-Daily!O{last})*S_tdy_accounts'
         f'+MAX(0,Daily!I{last}-Daily!R{last})*S_mffu_accounts,0)'),
        ("Tradeify net payouts", f"=SUM({D.format(c='P')})"),
        ("MFFU net payouts", f"=SUM({D.format(c='S')})"),
        ("Total net payouts", "=B6+B7"),
        ("Tax reserve", "=B8*S_tax_rate"),
        ("After-tax payouts", "=B8-B9"),
        ("Total costs (evals + copier)", "=TotalCosts"),
        ("True after-tax take-home", "=B10-B11"),
        ("ROI on costs", "=IF(B11=0,0,B12/B11)"),
        ("Green days", f'=COUNTIF({D.format(c="F")},">0")'),
        ("Red days", f'=COUNTIF({D.format(c="F")},"<0")'),
        ("Payout days", f'=COUNTIF({D.format(c="T")},">0")'),
        ("Loss-limit breaches", f'=COUNTIF({D.format(c="M")},"BREACH")'),
        ("Current status (last day)", f"=Daily!L{last}"),
    ]
    for i, (lab, f) in enumerate(kp, start=2):
        sm.cell(i, 1, lab)
        cell = sm.cell(i, 2, f)
        cell.number_format = "0.0%" if "ROI" in lab else ("0" if "days" in lab or "breaches" in lab else MONEY)
    sm.column_dimensions["A"].width = 44; sm.column_dimensions["B"].width = 18

    # ---------------- Checklist ----------------
    ck = wb.create_sheet("Checklist")
    items = list(CHECKLIST_ITEMS)
    _header(ck, ["Date"] + [label for _, label in items] + ["Done", "Applicable", "Adherence"])
    ck.freeze_panes = "B2"
    n_items = len(items)
    done_col = get_column_letter(n_items + 2)
    app_col = get_column_letter(n_items + 3)
    for i, day in enumerate(days, start=2):
        ck.cell(i, 1, day["date"])
        ds = checklist.get(day["date"], {})
        appl = applicable_items[day["date"]]
        for j, (key, _) in enumerate(items, start=2):
            ck.cell(i, j, (1 if ds.get(key) else 0) if key in appl else "n/a")
        last_item = get_column_letter(n_items + 1)
        ck[f"{done_col}{i}"] = f"=SUM(B{i}:{last_item}{i})"
        ck[f"{app_col}{i}"] = f"=COUNT(B{i}:{last_item}{i})"
        adh = ck.cell(i, n_items + 4, f"=IF({app_col}{i}=0,0,{done_col}{i}/{app_col}{i})")
        adh.number_format = "0%"
    for j in range(2, n_items + 2):
        ck.column_dimensions[get_column_letter(j)].width = 14
    ck.column_dimensions["A"].width = 12

    # ---------------- Copier ----------------
    cp = wb.create_sheet("Copier")
    _header(cp, ["Conn", "Label", "Accounts", "Copy Group", "Role"])
    cp.freeze_panes = "A2"
    for i, cn in enumerate(connections, start=2):
        for j, k in enumerate(("slot", "label", "accounts", "copy_group", "role"), start=1):
            cp.cell(i, j, cn[k])
    for col, w in zip("ABCDE", (6, 28, 10, 26, 32)):
        cp.column_dimensions[col].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
