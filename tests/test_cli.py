from moneybeam.cli import main
from moneybeam import __version__


def test_version(capsys):
    assert main(["version"]) == 0
    assert __version__ in capsys.readouterr().out


def test_help(capsys):
    assert main(["help"]) == 0
    assert "update" in capsys.readouterr().out
