import pytest


@pytest.fixture(autouse=True)
def never_touch_real_data(tmp_path, monkeypatch):
    """Point HOME at a temp folder so nothing can reach ~/.local/share/moneybeam."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
