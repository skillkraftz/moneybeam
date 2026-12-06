"""The calendar page in a real browser (playwright; skipped where it is not installed), against made-up data.
Run: hyperbeam lab run --dir . -- uv run --with playwright pytest tests/test_ui_flows.py"""
import threading
import time

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402

from moneybeam.demo import SEED  # noqa: E402
from moneybeam.store import Store  # noqa: E402
from moneybeam.web import serve  # noqa: E402


@pytest.fixture
def site(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-06-10")
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    store = Store(tmp_path / "money.json")
    store.import_file(tmp_path / "seed.json")
    store.actual_upsert({"date": "2026-06-02", "amount": -12, "account": "chk", "description": "Lunch"})
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page(viewport={"width": 1280, "height": 1600})
        page.goto(f"http://127.0.0.1:{srv.server_address[1]}/")
        page.wait_for_selector("#status:not(:has-text('Loading'))")
        yield page, store
        br.close()
    srv.shutdown()


def slow(page, pattern, ms=300):
    def h(route):
        time.sleep(ms / 1000)
        route.continue_()
    page.route(pattern, h)


def test_refused_item_save_keeps_the_sheet_and_what_was_typed(site):
    page, store = site
    page.click("#addBill")
    page.fill("#fName", "Water")
    page.fill("#fAmount", "30")
    page.fill("#fDate", "2026-06-20")
    page.fill("#fEnd", "2026-06-01")  # the server refuses an end before the start
    page.click("#sheet button[type=submit]")
    page.wait_for_selector("#status.err")
    assert not page.is_hidden("#sheetBg") and page.input_value("#fName") == "Water" and page.input_value("#fAmount") == "30"
    assert not any(i["name"] == "Water" for i in store.money()["items"])
    page.fill("#fEnd", "")
    page.click("#sheet button[type=submit]")
    page.wait_for_selector("#sheetBg", state="hidden")
    assert any(i["name"] == "Water" for i in store.money()["items"])


def test_a_slow_older_answer_does_not_undo_a_newer_click(site):
    page, _ = site
    page.evaluate("""() => { const f = window.fetch; let n = 0;  // the first month answer arrives last
      window.fetch = (u, o) => String(u).startsWith('/api/state') && n++ === 0 ? new Promise((r) => setTimeout(r, 700)).then(() => f(u, o)) : f(u, o); }""")
    page.evaluate("document.getElementById('next').click(); document.getElementById('next').click()")
    page.wait_for_timeout(1500)
    assert "August 2026" in page.text_content("#monthLabel")


def test_editing_the_next_account_field_survives_the_reload(site):
    page, store = site
    slow(page, "**/api/state*")
    page.fill("#accn-chk", "Main checking")
    page.click("#accb-chk")  # moving on saves the name and reloads the table
    page.keyboard.press("Control+a")
    page.keyboard.type("777")
    page.wait_for_selector("#status:has-text('Saved')")
    assert page.input_value("#accb-chk") == "777" and page.evaluate("document.activeElement.id") == "accb-chk"
    page.click("#accg-chk")  # leaving it saves the balance: the new name must not be undone
    page.wait_for_function("document.getElementById('status').textContent === 'Saved.'")
    page.wait_for_timeout(800)
    acc = next(a for a in store.money()["accounts"] if a["id"] == "chk")
    assert (acc["name"], acc["balance"]) == ("Main checking", 777)


def test_double_click_on_make_a_scenario_opens_one_sheet(site):
    page, _ = site
    slow(page, "**/api/month-draft*")
    page.dblclick("#fromMonth")
    page.wait_for_selector("#mbdBg")
    page.wait_for_timeout(800)
    assert page.locator("#mbdBg").count() == 1


def test_a_failed_timeline_keeps_the_old_view_whole(site):
    page, store = site
    store.actual_upsert({"date": "2026-06-04", "amount": -3, "account": "chk", "description": "Gum"})  # new data, so the next load needs a new timeline
    before = page.text_content("#monthLabel")
    page.route("**/api/timeline*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":"boom"}'))
    page.click("#next")
    page.wait_for_selector("#status.err")
    assert page.text_content("#monthLabel") == before  # the month did not move without its chart


def test_import_that_worked_but_could_not_reload_says_so(site, tmp_path):
    page, store = site
    page.click("#importBtn") if page.locator("#importBtn").count() else page.click("text=Import")
    f = tmp_path / "a.json"
    f.write_text('{"account":"chk","transactions":[{"date":"2026-06-03","amount":-5,"account":"chk","description":"Coffee"}]}')
    page.set_input_files("#impFile", str(f))
    page.route("**/api/state*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":"down"}'))
    page.click("#impSheet button[type=submit]")
    page.wait_for_selector("#status.err")
    assert "import worked (1 added)" in page.text_content("#status") and "import worked" in page.text_content("#impOut") and "Not imported" not in page.text_content("#impOut")
    assert any(a["description"] == "Coffee" for a in store.money()["actuals"])


def test_sure_on_remove_account_disarms(site):
    page, _ = site
    page.click("#accTable .cDel button")
    assert page.text_content("#accTable .cDel button") == "Sure?"
    page.click("body", position={"x": 5, "y": 5})
    assert page.text_content("#accTable .cDel button") == "Remove"
    page.click("#accTable .cDel button")
    page.wait_for_function("document.querySelector('#accTable .cDel button').textContent === 'Remove'", timeout=6000)


def test_a_minus_in_the_item_amount_is_refused_with_a_message(site):
    page, store = site
    page.click("#addBill")
    page.fill("#fName", "Odd")
    page.fill("#fAmount", "-30")
    page.fill("#fDate", "2026-06-20")
    page.evaluate("document.getElementById('sheet').dispatchEvent(new Event('submit', {cancelable: true}))")
    assert "minus" in page.text_content("#status") and not page.is_hidden("#sheetBg")
    assert not any(i["name"] == "Odd" for i in store.money()["items"])

