PYTHON ?= python3.11
VENV ?= .venv
PY = $(VENV)/bin/python
.PHONY: setup doctor test integration-test benchmark download-models
setup:
	PYTHON=$(PYTHON) VENV=$(VENV) sh scripts/setup.sh
doctor:
	$(PY) -m ktp_extractor.cli doctor
test:
	$(PY) -m pytest -m 'not integration' -q
integration-test:
	RUN_OCR_INTEGRATION=1 $(PY) -m pytest -m 'integration and not legacy' -q
# Historical Phase 0 tools, optional legacy dependency installation required.
benchmark:
	$(PY) -m ktp_extractor.legacy_cli benchmark --engine all --input data/samples --limit 100
download-models:
	$(PY) scripts/download_models.py

# Bounded development commands: no unbounded customer processing.
batch:
	$(PY) -m ktp_extractor.cli batch --input data/samples --workers 1 --limit 100
benchmark-batch:
	$(PY) -m ktp_extractor.cli benchmark-batch --input data/samples --workers 1,2,4,8 --limit 100 --repeat 3
