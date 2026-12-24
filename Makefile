.PHONY: setup download build map rag-build app eval test test-ci all clean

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

rag-build:
	$(PYTHON) -m aging_hoosiers.rag.ingest_corpus
	$(PYTHON) -m aging_hoosiers.rag.retriever

app:
	.venv/bin/streamlit run app/streamlit_app.py

eval:
	$(PYTHON) -m aging_hoosiers.eval.run_eval

test-ci:
	$(PYTEST) -v -m "not requires_full_data"

test:
	$(PYTEST) -v

all: build map rag-build test
