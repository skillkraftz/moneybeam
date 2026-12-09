"""Audit 12-09, smaller items: cross-process lock, edited import rows, corrupt file, version, README."""
import http.client
import json
import multiprocessing
import threading
from pathlib import Path

import pytest

from moneybeam import __version__
from moneybeam.store import DataUnreadable, Store
from moneybeam.web import serve

SEED = {"categories": [{"name": "Rent", "color": "#111111"}],
        "accounts": [{"name": "Checking", "kind": "checking", "balance": 100, "asOf": "2026-06-01"}],
        "items": []}
ROWS = {"account": "checking", "transactions": [{"date": "2026-06-02", "amount": -5, "description": "Coffee"}]}


@pytest.fixture
def store(tmp_path):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    s = Store(tmp_path / "money.json")
    s.import_file(tmp_path / "seed.json")
    return s


def _add(path, n):
    s = Store(path)
    for i in range(n):
        s.upsert("categories", {"name": f"c{i}-{path[-3:]}", "color": "#222222"})


def test_two_processes_writing_do_not_lose_rows(store):
    with store.lock:
        with store.lock:  # still re-entrant in one thread
            pass
    ctx = multiprocessing.get_context("fork")
    ps = [ctx.Process(target=_add, args=(str(store.path), 15)) for _ in range(4)]
    for p in ps:
        p.start()
    for p in ps:
        p.join()
    assert len(store.money()["categories"]) == 1 + 60


def test_edited_imported_row_is_not_imported_again(store):
    store.import_actuals(ROWS)
    row = store.money()["actuals"][0]
    store.actual_upsert({**row, "description": "Coffee at Joe's"})
    res = store.import_actuals({**ROWS, "statementEnd": "2026-06-30"})
    assert res["added"] == 0 and res["skipped"] == 1
    assert len(store.money()["actuals"]) == 1


def test_corrupt_file_is_unreadable_not_bad_request(store):
    store.path.write_text("{not json")
    with pytest.raises(DataUnreadable):
        store.money()


def test_corrupt_file_answers_500_with_plain_words(store):
    store.path.write_text("{not json")
    srv = serve(store, 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port)
        c.request("GET", "/api/state")
        r = c.getresponse()
        body = json.loads(r.read())
        assert r.status == 500 and "data file" in body["error"] and "Restore" in body["error"] and "bad request" not in body["error"]
    finally:
        srv.shutdown()


def test_version_says_which_code_it_is():
    assert __version__.startswith("0.1.0")


def test_docs_do_not_contradict_and_readme_lists_pages():
    root = Path(__file__).parent.parent
    assert "not recorded unless" in (root / "docs/actuals-format.md").read_text()
    readme = (root / "README.md").read_text()
    assert "/spend" in readme and "Work income" in readme
