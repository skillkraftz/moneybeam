# Standard hyperbeam verbs: the default for a uv project (`uv sync`) does not install the
# command or the service, so the real ones live here.
.PHONY: install update version help restart

install:
	uv run moneybeam install

update:
	uv run moneybeam update

version:
	uv run moneybeam version

help:
	uv run moneybeam help

restart:
	systemctl --user restart moneybeam.service
