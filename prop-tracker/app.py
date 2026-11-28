"""December 2026 MNQ 25k Fleet Tracker — Flask entry point.

Run:  python app.py      then open http://127.0.0.1:5000
"""
from __future__ import annotations

import os

from flask import Flask, Response, jsonify, render_template, request

from tracker import db
from tracker.exporters import export_csv, export_xlsx
from tracker.service import applicable_items, full_state
from tracker.simulator import simulate

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def state():
    return jsonify(full_state())


@app.put("/api/days/<day>")
def update_day(day):
    db.update_day(day, request.get_json(force=True) or {})
    return jsonify(full_state())


@app.post("/api/days/plan-all")
def plan_all():
    db.set_all_planned(float((request.get_json(force=True) or {}).get("planned", 300)))
    return jsonify(full_state())


@app.post("/api/days/clear-actuals")
def clear_actuals():
    db.clear_actuals()
    return jsonify(full_state())


@app.put("/api/settings")
def update_settings():
    try:
        db.update_settings(request.get_json(force=True) or {})
    except (TypeError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(full_state())


@app.post("/api/costs")
def add_cost():
    db.add_cost(request.get_json(force=True) or {})
    return jsonify(full_state())


@app.put("/api/costs/<int:cid>")
def update_cost(cid):
    db.update_cost(cid, request.get_json(force=True) or {})
    return jsonify(full_state())


@app.delete("/api/costs/<int:cid>")
def delete_cost(cid):
    db.delete_cost(cid)
    return jsonify(full_state())


@app.put("/api/connections/<int:slot>")
def update_connection(slot):
    db.update_connection(slot, request.get_json(force=True) or {})
    return jsonify(full_state())


@app.put("/api/checklist/<day>")
def set_check(day):
    body = request.get_json(force=True) or {}
    try:
        db.set_check(day, body["item"], body.get("checked", False))
    except (KeyError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(full_state())


@app.post("/api/simulate")
def run_sim():
    b = request.get_json(force=True) or {}
    s = db.get_settings()
    total_costs = sum(c["total"] for c in db.get_costs())
    results = []
    for wr in b.get("win_rates", [0.65, 0.75, 0.85, 1.0]):
        results.append(simulate(
            s, float(wr), int(b.get("trading_days", 22)),
            float(b.get("avg_win", s["planned_net_per_acct"])),
            float(b.get("avg_loss", s["daily_max_loss"])),
            runs=int(b.get("runs", 2000)), seed=b.get("seed", 42), total_costs=total_costs))
    return jsonify(results)


@app.get("/export/daily.csv")
def csv_export():
    body = export_csv(full_state()["rows"])
    return Response(body, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=mnq_fleet_dec2026.csv"})


@app.get("/export/tracker.xlsx")
def xlsx_export():
    days = db.get_days()
    data = export_xlsx(db.get_settings(), days, db.get_costs(), db.get_connections(),
                       db.get_checklist(), {d["date"]: applicable_items(d["date"]) for d in days})
    return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=mnq_fleet_dec2026.xlsx"})


db.init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
