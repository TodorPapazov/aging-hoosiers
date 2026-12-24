.PHONY: setup download build map test all clean

PYTHON := .venv/bin/python
PYTEST := .venv/bin/pytest

setup:
	uv venv .venv
	uv pip install --python $(PYTHON) -e ".[dev]"

download:
	$(PYTHON) -m aging_hoosiers.download

build:
	$(PYTHON) -m aging_hoosiers.ingest_stats_indiana
	$(PYTHON) -m aging_hoosiers.ingest_census
	$(PYTHON) -m aging_hoosiers.ingest_cms
	$(PYTHON) -m aging_hoosiers.ingest_workforce
	$(PYTHON) -m aging_hoosiers.build_mart

map:
	$(PYTHON) -m aging_hoosiers.viz_map

test:
	$(PYTEST) -v

all: build map test
