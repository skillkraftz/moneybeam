"""The Plan page in a real browser at phone width (made-up data)."""
import threading

import json
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402

from moneybeam.store import Store  # noqa: E402
from test_plan import MADE_UP  # noqa: E402
from moneybeam.web import serve  # noqa: E402


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-12-09")
    store = Store(tmp_path / "money.json")
    store.save_area("plan", json.loads(json.dumps(MADE_UP)))
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page(viewport={"width": 390, "height": 900})
        page.goto(f"http://127.0.0.1:{srv.server_address[1]}/plan")
        page.wait_for_selector(".row")
        yield page, store
        br.close()
    srv.shutdown()


def test_seeded_list_and_hero(site):
    page, _ = site
    assert page.locator(".row").count() == 4
    assert "$2,168" in page.inner_text("#left") or "2,168.02" in page.inner_text("#left")
    assert "Close to the floor" in page.inner_text("#pill")  # 2,168.02 is within $250 of the floor
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_mark_paid_edit_amount_and_add(site):
    page, store = site
    page.check("[data-paid=windshield]")
    page.wait_for_function("document.querySelector('.row.paid')")
    page.fill("[data-amt=rg-e]", "400")
    page.press("[data-amt=rg-e]", "Tab")
    page.wait_for_function("document.querySelector('#left').textContent.includes('2,200')")
    assert "Close to the floor" in page.inner_text("#pill")
    page.fill("#aName", "Tires")
    page.fill("#aAmt", "300")
    page.fill("#aDue", "2026-12-28")
    page.click("#addForm button")
    page.wait_for_selector("[data-amt=tires]")
    assert "Below the floor" in page.inner_text("#pill")
    p = store.plan()
    assert next(x for x in p["payments"] if x["id"] == "windshield")["paid"] and len(p["payments"]) == 5


def test_inline_edit_house_fund_floor_checking(site):
    page, store = site
    assert "not entered" in page.inner_text("#chk")
    assert page.get_attribute("[data-edit=houseFund]", "inputmode") is None  # a button until tapped
    page.click("[data-edit=houseFund]")
    assert page.get_attribute("input[data-field=houseFund]", "inputmode") == "decimal"
    page.fill("input[data-field=houseFund]", "3500")
    page.press("input[data-field=houseFund]", "Enter")
    page.wait_for_function("document.querySelector('#left').textContent.includes('2,413')")
    assert store.plan()["houseFund"] == 3500
    assert "updated" in page.inner_text("#upd")
    page.click("[data-edit=floor]")
    page.fill("input[data-field=floor]", "2500")
    page.press("input[data-field=floor]", "Tab")  # blur saves
    page.wait_for_function("document.querySelector('#pill').textContent.includes('Below')")
    assert store.plan()["floor"] == 2500
    page.click("[data-edit=checking]")
    page.fill("input[data-field=checking]", "100")
    page.press("input[data-field=checking]", "Enter")
    page.wait_for_function("document.querySelector('#left').textContent.includes('2,513')")
    assert store.plan()["checking"] == 100
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.click("[data-edit=checking]")
    page.fill("input[data-field=checking]", "")
    page.press("input[data-field=checking]", "Enter")
    page.wait_for_function("document.querySelector('#chk').textContent.includes('not entered')")
    assert store.plan()["checking"] is None


def test_paid_date_and_after_line(site):
    page, store = site
    assert "$3,255" in page.inner_text("#now")  # house fund now, nothing subtracted
    assert "after the 4 unpaid payments" in page.inner_text("#after") and "2,168" in page.inner_text("#after")
    assert "amber" in page.get_attribute("#after", "class")  # the floor colour sits on the after-figure
    for p in store.plan()["payments"]:
        page.check(f"[data-paid={p['id']}]")
        page.wait_for_selector(f".row.paid[data-id={p['id']}]")
    page.wait_for_function("document.querySelectorAll('.row.paid').length === 4")
    assert "all paid" in page.inner_text("#after").lower()
    assert "$3,255" in page.inner_text("#now")
    assert page.input_value("[data-paidon=windshield]") == "2026-12-09"
    page.fill("[data-paidon=windshield]", "2026-12-05")
    page.press("[data-paidon=windshield]", "Tab")
    page.wait_for_function("document.querySelector('#status').textContent.startsWith('0 unpaid')")
    page.reload()
    page.wait_for_selector(".row")
    assert page.input_value("[data-paidon=windshield]") == "2026-12-05"
    assert next(p for p in store.plan()["payments"] if p["id"] == "windshield")["paidOn"] == "2026-12-05"
