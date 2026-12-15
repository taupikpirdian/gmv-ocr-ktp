PYTHON ?= python3.11
PY = .venv/bin/python
.PHONY: setup doctor download-models test benchmark
setup:
	PYTHON=$(PYTHON) sh scripts/setup.sh
doctor:
	$(PY) -m ktp_extractor.cli doctor
download-models:
	sh scripts/download_models.sh
test:
	$(PY) -m pytest -m 'not integration' -q
benchmark:
	$(PY) -m ktp_extractor.cli benchmark --engine all --input data/samples --limit 100
