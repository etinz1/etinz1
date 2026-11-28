import csv
import importlib
import io
import os
import shutil
import subprocess
import tempfile

import pytest
from openpyxl import load_workbook


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_DB", str(tmp_path / "t.db"))
    import tracker.db as db
    importlib.reload(db)
    import tracker.service as service
    importlib.reload(service)
    import app as app_module
    importlib.reload(app_module)
    return app_module.app.test_client()


def ids_in(st, group):
    return [a["id"] for a in st["accounts"] if a["group_name"] == group and a["status"] == "active"]


def test_seed_state(client):
    st = client.get("/api/state").get_json()
    assert len(st["accounts"]) == 9
    names = {a["name"]: a for a in st["accounts"]}
    assert names["APEX-25K"]["status"] == "pending" and names["APEX-50K"]["status"] == "active"
    assert st["cost_summary"]["total"] == pytest.approx(701)
    assert st["tax"]["periods"][3]["income"] == 2000          # Apex payout counts as 2026 income
    assert st["plan"]["kpis"]["projected"]["total_net"] == pytest.approx(24660)


def test_bulk_log_feeds_ledger_plan_and_report(client):
    st = client.get("/api/state").get_json()
    fleet = ids_in(st, "25k Fleet")
    days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]
    for d in days:
        st = client.post("/api/entries/bulk", json={"date": d, "account_ids": fleet,
                                                   "fields": {"net_pnl": 300, "commissions": 4.5}}).get_json()
    assert len(st["entries"]) == 35
    tdy1 = next(a for a in st["account_states"] if a["name"] == "TDY-1")
    assert tdy1["passed_on"] == "2026-12-07"
    assert st["plan"]["rows"][0]["actual"] == 300 and st["plan"]["rows"][0]["actual_accounts"] == 7
    # replace one day
    st = client.post("/api/entries/bulk", json={"date": "2026-12-07", "account_ids": fleet,
                                               "fields": {"net_pnl": 250}, "replace": True}).get_json()
    assert len(st["entries"]) == 35
    rep = client.get("/api/report?kind=week&anchor=2026-12-01&group=25k Fleet").get_json()
    assert rep["stats"]["net_pnl"] == pytest.approx(300 * 7 * 4)          # Mon Nov 30 - Sun Dec 6
    rep = client.get("/api/report?kind=month&anchor=2026-12-01&group=all").get_json()
    assert rep["stats"]["net_pnl"] == pytest.approx(300 * 7 * 4 + 250 * 7)


def test_payout_tax_fields_and_expense_flow(client):
    st = client.get("/api/state").get_json()
    apex = next(a for a in st["accounts"] if a["name"] == "APEX-50K")
    st = client.post("/api/payouts", json={"date": "2026-12-20", "account_id": apex["id"], "gross": 1000,
                                           "status": "paid"}).get_json()
    p = next(x for x in st["payouts"] if x["date"] == "2026-12-20")
    assert p["net"] == 1000 and p["tax_save"] == pytest.approx(355) and p["safe_to_spend"] == pytest.approx(645)
    st = client.post("/api/expenses", json={"date": "2026-12-05", "category": "Data/Platform",
                                            "description": "Rithmic", "unit_cost": 25}).get_json()
    assert st["cost_summary"]["total"] == pytest.approx(726)
    xid = next(x["id"] for x in st["expenses"] if x["description"].startswith("Apex PA 25k"))
    st = client.put(f"/api/expenses/{xid}", json={"status": "paid"}).get_json()
    assert st["tax"]["periods"][3]["deductible"] == pytest.approx(503 + 25 + 99)
    st = client.post("/api/tax-payments", json={"date": "2027-01-10", "tax_year": 2026, "period": 4,
                                                "jurisdiction": "Federal", "amount": 500}).get_json()
    assert st["tax"]["periods"][3]["paid_federal"] == 500


def test_validation_errors(client):
    assert client.post("/api/entries", json={"date": "2026-12-01"}).status_code == 400
    st = client.get("/api/state").get_json()
    aid = st["accounts"][0]["id"]
    client.post("/api/entries", json={"date": "2026-12-01", "account_id": aid, "net_pnl": 10})
    assert client.delete(f"/api/accounts/{aid}").status_code == 400


def _recalc(xlsx_bytes, tmp):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        pytest.skip("LibreOffice not installed")
    p = os.path.join(tmp, "t.xlsx")
    with open(p, "wb") as f:
        f.write(xlsx_bytes)
    subprocess.run([soffice, "--headless", "--convert-to",
                    'csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1',
                    "--outdir", tmp, p], check=True, capture_output=True, timeout=180)

    def sheet(name):
        path = os.path.join(tmp, f"t-{name}.csv")
        if not os.path.exists(path):
            pytest.skip("LibreOffice build lacks per-sheet CSV export")
        with open(path, newline="") as f:
            return list(csv.reader(f))
    return sheet


def num(v):
    v = (v or "").replace("$", "").replace(",", "").strip()
    return float(v) if v not in ("", "-") else 0.0


def test_exports_and_xlsx_formulas_match_app(client):
    st = client.get("/api/state").get_json()
    fleet = ids_in(st, "25k Fleet")
    for d, v in [("2026-12-01", 300), ("2026-12-02", -150), ("2026-12-03", 300)]:
        client.post("/api/entries/bulk", json={"date": d, "account_ids": fleet, "fields": {"net_pnl": v}})
    apex = next(a for a in st["accounts"] if a["name"] == "APEX-50K")
    client.post("/api/payouts", json={"date": "2026-12-10", "account_id": apex["id"], "gross": 800, "status": "paid"})
    st = client.get("/api/state").get_json()
    for path in ("journal", "payouts", "expenses", "plan"):
        assert client.get(f"/export/{path}.csv").status_code == 200
    r = client.get("/export/report.csv?kind=month&anchor=2026-12-01&group=all")
    assert b"TOTAL December 2026" in r.data
    data = client.get("/export/tracker.xlsx").data
    wb = load_workbook(io.BytesIO(data))
    assert {"Journal", "Payouts", "Expenses", "Tax", "Periods", "Accounts", "Plan"} <= set(wb.sheetnames)
    with tempfile.TemporaryDirectory() as tmp:
        sheet = _recalc(data, tmp)
        plan = sheet("Plan")
        for row, line in zip(st["plan"]["rows"], plan[1:]):
            assert line[11] == row["status"], row["date"]
            assert num(line[3]) == pytest.approx(row["planned"]), row["date"]
            assert num(line[15]) == pytest.approx(row["tdy_net"]), row["date"]
            assert num(line[18]) == pytest.approx(row["mffu_net"]), row["date"]
        tax = sheet("Tax")
        p4 = st["tax"]["periods"][3]
        row4 = next(l for l in tax if l and l[0].startswith("Period 4"))
        assert num(row4[4]) == pytest.approx(p4["income"])
        assert num(row4[5]) == pytest.approx(p4["deductible"])
        assert num(row4[9]) == pytest.approx(p4["est_due"])
        per = sheet("Periods")
        dec = next(l for l in per if l and l[0] == "2026-12-01" and l[1] == "2026-12-31")
        rep = client.get("/api/report?kind=month&anchor=2026-12-01&group=all").get_json()["stats"]
        assert num(dec[2]) == pytest.approx(rep["net_pnl"])
        assert num(dec[3]) == pytest.approx(rep["trading_days"])
        assert num(dec[6]) == pytest.approx(rep["payouts_net"])
        assert num(dec[7]) == pytest.approx(rep["expenses_paid"])
        assert num(dec[11]) == pytest.approx(rep["after_tax_take_home"])


def test_sim(client):
    res = client.post("/api/simulate", json={"win_rates": [0.75, 1.0], "runs": 300}).get_json()
    assert res[1]["net_payout"]["median"] == pytest.approx(24660)
