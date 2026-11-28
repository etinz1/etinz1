"""MNQ Prop Trading Journal: Flask entry point.

Run:  python app.py      then open http://127.0.0.1:5000
"""
from __future__ import annotations

import os
from datetime import date

from flask import Flask, Response, jsonify, render_template, request

from tracker import db
from tracker.exporters import (export_csv, export_expenses_csv, export_journal_csv, export_payouts_csv,
                               export_report_csv, export_xlsx)
from tracker.service import applicable_items, full_state, report
from tracker.simulator import simulate

app = Flask(__name__)


def body() -> dict:
    return request.get_json(force=True, silent=True) or {}


def state():
    ty = request.args.get("tax_year", type=int)
    return jsonify(full_state(ty))


@app.errorhandler(ValueError)
def bad_value(e):
    return jsonify({"error": str(e)}), 400


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def get_state():
    return state()


@app.get("/api/report")
def get_report():
    kind = request.args.get("kind", "month")
    anchor = request.args.get("anchor") or date.today().isoformat()
    group = request.args.get("group", "all")
    return jsonify(report(kind, anchor, group))


# ---------- accounts ----------
@app.post("/api/accounts")
def add_account():
    db.add_account(body())
    return state()


@app.put("/api/accounts/<int:aid>")
def update_account(aid):
    db.update_account(aid, body())
    return state()


@app.delete("/api/accounts/<int:aid>")
def delete_account(aid):
    db.delete_account(aid)
    return state()


# ---------- journal ----------
@app.post("/api/entries")
def add_entry():
    db.add_entry(body())
    return state()


@app.post("/api/entries/bulk")
def add_entries_bulk():
    b = body()
    ids = [int(i) for i in b.get("account_ids", [])]
    if not ids:
        raise ValueError("choose at least one account")
    db.add_entries_bulk(b.get("date"), ids, b.get("fields", {}), bool(b.get("replace", True)))
    return state()


@app.get("/api/entries/existing")
def existing_entries():
    ids = [int(i) for i in request.args.get("ids", "").split(",") if i]
    return jsonify({"count": db.entries_on(request.args.get("date", ""), ids)})


@app.put("/api/entries/<int:eid>")
def update_entry(eid):
    db.update_entry(eid, body())
    return state()


@app.delete("/api/entries/<int:eid>")
def delete_entry(eid):
    db.delete_entry(eid)
    return state()


# ---------- payouts ----------
@app.post("/api/payouts")
def add_payout():
    db.add_payout(body())
    return state()


@app.put("/api/payouts/<int:pid>")
def update_payout(pid):
    db.update_payout(pid, body())
    return state()


@app.delete("/api/payouts/<int:pid>")
def delete_payout(pid):
    db.delete_payout(pid)
    return state()


# ---------- expenses ----------
@app.post("/api/expenses")
def add_expense():
    db.add_expense(body())
    return state()


@app.put("/api/expenses/<int:xid>")
def update_expense(xid):
    db.update_expense(xid, body())
    return state()


@app.delete("/api/expenses/<int:xid>")
def delete_expense(xid):
    db.delete_expense(xid)
    return state()


# ---------- tax payments ----------
@app.post("/api/tax-payments")
def add_tax_payment():
    db.add_tax_payment(body())
    return state()


@app.delete("/api/tax-payments/<int:tid>")
def delete_tax_payment(tid):
    db.delete_tax_payment(tid)
    return state()


# ---------- plan / settings / copier / checklist ----------
@app.put("/api/days/<day>")
def update_day(day):
    db.update_day(day, body())
    return state()


@app.post("/api/days/clear-overrides")
def clear_overrides():
    db.clear_overrides()
    return state()


@app.put("/api/settings")
def update_settings():
    db.update_settings(body())
    return state()


@app.put("/api/connections/<int:slot>")
def update_connection(slot):
    db.update_connection(slot, body())
    return state()


@app.put("/api/checklist/<day>")
def set_check(day):
    b = body()
    if "item" not in b:
        raise ValueError("item is required")
    db.set_check(day, b["item"], b.get("checked", False))
    return state()


@app.post("/api/simulate")
def run_sim():
    b = body()
    s = db.get_settings()
    from tracker.config import GROUP_FLEET, GROUP_SHARED
    costs = sum(x["total"] for x in db.get_expenses() if x["group_name"] in (GROUP_FLEET, GROUP_SHARED))
    return jsonify([
        simulate(s, float(wr), int(b.get("trading_days", 22)),
                 float(b.get("avg_win", s["planned_net_eval"])), float(b.get("avg_loss", s["daily_max_loss"])),
                 runs=int(b.get("runs", 2000)), seed=b.get("seed", 42), total_costs=costs)
        for wr in b.get("win_rates", [0.65, 0.75, 0.85, 1.0])
    ])


# ---------- exports ----------
def _csv(text: str, name: str) -> Response:
    return Response(text, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@app.get("/export/journal.csv")
def csv_journal():
    return _csv(export_journal_csv(full_state()["entries"]), "journal.csv")


@app.get("/export/payouts.csv")
def csv_payouts():
    return _csv(export_payouts_csv(full_state()["payouts"]), "payouts.csv")


@app.get("/export/expenses.csv")
def csv_expenses():
    return _csv(export_expenses_csv(full_state()["expenses"]), "expenses.csv")


@app.get("/export/plan.csv")
def csv_plan():
    return _csv(export_csv(full_state()["plan"]["rows"]), "dec2026_plan.csv")


@app.get("/export/report.csv")
def csv_report():
    r = report(request.args.get("kind", "month"), request.args.get("anchor") or date.today().isoformat(),
               request.args.get("group", "all"))
    return _csv(export_report_csv(r), f"report_{r['kind']}_{r['start']}.csv")


@app.get("/export/tracker.xlsx")
def xlsx_export():
    st = full_state()
    days = st["plan"]["rows"]
    data = export_xlsx(st, {d["date"]: applicable_items(d["date"]) for d in days})
    return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=trading_journal.xlsx"})


db.init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
