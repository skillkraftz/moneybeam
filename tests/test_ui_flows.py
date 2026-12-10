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



CSV_DMY = "date,amount,description\n13/06/2026,-5,Coffee\n03/06/2026,-7,Tea\n"


def _open_import(page, tmp_path, text, name="a.csv"):
    page.click("#importBtn")
    f = tmp_path / name
    f.write_text(text)
    page.set_input_files("#impFile", str(f))


def test_import_screen_defaults_to_month_first_and_sends_nothing_extra(site, tmp_path):
    page, store = site
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/imports" in r.url and r.method == "POST" else None)
    _open_import(page, tmp_path, "date,amount,description\n06/03/2026,-5,Coffee\n")
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut:not([hidden])")
    assert seen and "dateOrder" not in seen[0]
    assert page.input_value("#impOrder") == "MDY"
    out = page.text_content("#impOut")
    assert "1 row added" in out and "0 duplicates skipped" in out and "0 zero-amount rows skipped" in out
    assert page.locator("#impOut .reimport").count() == 0


def test_day_first_choice_is_sent_as_dateorder(site, tmp_path):
    page, store = site
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/imports" in r.url and r.method == "POST" else None)
    _open_import(page, tmp_path, "date,amount,description\n06/03/2026,-5,Coffee\n")
    page.select_option("#impAcc", "chk")
    page.select_option("#impOrder", "DMY")
    page.click("#impGo")
    page.wait_for_selector("#impOut:not([hidden])")
    assert "dateOrder=DMY" in seen[0]
    assert any(a["date"] == "2026-03-06" for a in store.money()["actuals"])


def test_result_shows_zero_rows_duplicates_and_warning_with_reimport(site, tmp_path):
    page, store = site
    _open_import(page, tmp_path, CSV_DMY + "05/06/2026,0,Nothing\n")
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut .reimport")
    out = page.text_content("#impOut")
    assert "1 zero-amount row skipped" in out and "1 row looks day-first (like 13/06/2026)" in out and "Re-import as day first" in out
    dates = {a["date"] for a in store.money()["actuals"] if a.get("source", "").startswith("imp-")}
    assert dates == {"2026-06-13", "2026-03-06"}  # read month first, except the clear day-first row
    before = len(store.money()["imports"])
    page.click("#impOut .reimport")
    page.wait_for_function("document.querySelector('#impOut').textContent.includes('Re-imported, day first')")
    assert page.input_value("#impOrder") == "DMY"
    m = store.money()
    assert len(m["imports"]) == before  # the first batch was undone, a new one added
    dates = {a["date"] for a in m["actuals"] if a.get("source", "").startswith("imp-")}
    assert dates == {"2026-06-13", "2026-06-03"}
    assert page.locator("#impOut .reimport").count() == 0


def test_reimport_when_undo_fails_imports_nothing_more(site, tmp_path):
    page, store = site
    _open_import(page, tmp_path, CSV_DMY)
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut .reimport")
    n = len(store.money()["actuals"])
    page.route("**/api/imports/imp-*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":"nope"}'))
    page.click("#impOut .reimport")
    page.wait_for_function("document.querySelector('#impOut').textContent.includes('nothing was re-imported')")
    assert len(store.money()["actuals"]) == n


def _fake_import(page, warnings, details):
    import json
    body = {"account": "chk", "total": 2, "added": 2, "skipped": 0, "zeroSkipped": 0, "unknownCategories": [], "warnings": warnings,
            "warningDetails": details, "dryRun": False, "batch": None}
    page.route("**/api/imports?*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(body)))


def test_day_first_warning_is_worded_from_its_code_not_its_text(site, tmp_path):
    page, store = site
    _fake_import(page, ["some other wording entirely"], [{"code": "dmy-likely", "count": 1, "ambiguous": 3, "example": "13/06/2026"}])
    _open_import(page, tmp_path, "date,amount,description\n1/2/24,-5,A\n")
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut .reimport")
    out = page.text_content("#impOut")
    assert "1 row looks day-first (like 13/06/2026). If your bank writes day first, re-import as day first." in out
    assert "some other wording" not in out and "--date-order" not in out


def test_day_first_warning_plural(site, tmp_path):
    page, store = site
    _fake_import(page, ["x"], [{"code": "dmy-likely", "count": 3, "ambiguous": 1, "example": "13/06/2026"}])
    _open_import(page, tmp_path, "date,amount,description\n1/2/24,-5,A\n")
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut .reimport")
    assert "3 rows look day-first" in page.text_content("#impOut")


def test_uncoded_warning_shows_its_text_and_no_reimport_even_if_it_says_dmy(site, tmp_path):
    page, store = site
    _fake_import(page, ["please try DMY maybe"], [None])
    _open_import(page, tmp_path, "date,amount,description\n1/2/24,-5,A\n")
    page.select_option("#impAcc", "chk")
    page.click("#impGo")
    page.wait_for_selector("#impOut:not([hidden])")
    assert "Warning: please try DMY maybe" in page.text_content("#impOut")
    assert page.locator("#impOut .reimport").count() == 0


def test_where_the_money_goes_tick_and_save(site):
    page, store = site
    port = page.url.split(":")[2].split("/")[0]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"http://127.0.0.1:{port}/spend")
    page.wait_for_selector("#billList .row")
    assert page.inner_text("#beBox").count("break-even") >= 1
    assert page.locator("#whatif").is_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#billList .row", has_text="Streaming").click()
    page.wait_for_selector("#whatif:not([hidden])")
    assert "$216 a year" in page.inner_text("#whatif")
    n = len(store.money()["items"])
    page.click("#whatif button.primary")
    page.wait_for_selector("#savedNote:has-text('Saved')")
    m = store.money()
    assert len(m["items"]) == n and "stream" in {i["id"] for i in m["items"]}  # the plan is untouched
    assert len(m["scenarios"]) == 1 and "stream" not in {i["id"] for i in m["scenarios"][0]["items"]}


def test_rge_page_table_chart_odd_month_and_no_sideways_scroll(site):
    from moneybeam.demo import _rge_bills
    page, store = site
    store.rge_import(_rge_bills(), [{"file": "x.pdf", "why": "not an RG&E bill (no statement date found)"}])
    port = page.url.split(":")[2].split("/")[0]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"http://127.0.0.1:{port}/rge")
    page.wait_for_selector("#tbl tbody")
    assert page.locator("#tbl tbody").count() == 11
    assert page.locator("#tbl tbody.oddRow").count() == 2  # January's gas (a winter month next to one) and July's
    assert "Jul 26" in page.inner_text("#oddBox")
    assert page.locator("#figs svg").count() == 3 and page.locator("#figs rect").count() == 44
    assert "Past due now" in page.inner_text("#dueBox") and "x.pdf" in page.inner_text("#badBox")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("nav.top a[href='/']")
    page.wait_for_selector("#status:not(:has-text('Loading'))")
