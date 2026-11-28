import importlib
import io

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


def test_state_and_actual_entry_recalculates(client):
    st = client.get("/api/state").get_json()
    assert len(st["rows"]) == 22
    assert st["cost_summary"]["total"] == pytest.approx(602)
    assert st["cost_summary"]["reserve_remaining"] == pytest.approx(398)
    base = st["kpis"]["projected"]["total_net"]

    st = client.put("/api/days/2026-12-15", json={"actual": 450}).get_json()
    row = next(r for r in st["rows"] if r["date"] == "2026-12-15")
    assert row["is_actual"] and row["tdy_gross_per_acct"] == 850
    assert st["kpis"]["last_actual_day"] == 11
    assert st["kpis"]["projected"]["total_net"] != base

    st = client.put("/api/days/2026-12-15", json={"actual": None}).get_json()
    assert st["kpis"]["projected"]["total_net"] == pytest.approx(base)


def test_checklist_costs_settings(client):
    st = client.put("/api/checklist/2026-12-01", json={"item": "flat", "checked": True}).get_json()
    assert st["rows"][0]["rules_done"] == 1 and st["rows"][0]["rules_total"] == 9
    dec24 = next(r for r in st["rows"] if r["date"] == "2026-12-24")
    assert dec24["rules_total"] == 10
    st = client.post("/api/costs", json={"date": "2027-01-01", "category": "Copier",
                                         "description": "Tradesyncer Jan", "qty": 1, "unit_cost": 99}).get_json()
    assert st["cost_summary"]["reserve_remaining"] == pytest.approx(299)
    st = client.put("/api/settings", json={"tax_rate": 0.30}).get_json()
    assert st["settings"]["tax_rate"] == 0.30


def test_exports_and_sim(client):
    r = client.get("/export/daily.csv")
    assert r.status_code == 200 and b"Buffer Lock Status" in r.data
    r = client.get("/export/tracker.xlsx")
    wb = load_workbook(io.BytesIO(r.data))
    assert {"Settings", "Summary", "Daily", "Costs", "Checklist", "Copier"} <= set(wb.sheetnames)
    assert str(wb["Daily"]["P11"].value).startswith("=")
    res = client.post("/api/simulate", json={"win_rates": [0.75, 1.0], "runs": 300}).get_json()
    assert res[1]["net_payout"]["median"] == pytest.approx(24660)
    assert 0 <= res[0]["p_eval_pass"] <= 1
