import importlib.util
import os
from pathlib import Path
import pytest
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.pipeline import ExtractionPipeline

@pytest.mark.integration
@pytest.mark.parametrize("correction", [False,True])
def test_native_extraction(correction):
    if os.environ.get("RUN_OCR_INTEGRATION") != "1":
        pytest.skip("explicit native integration opt-in")
    path=Path("data/synthetic/phase1/document_001.png")
    if not path.exists():pytest.skip("run scripts/create_phase1_dataset.py first")
    pipeline=ExtractionPipeline(ExtractionConfig(language_correction=correction))
    result=pipeline.extract(path)
    assert result.status in {"extracted","partial","needs_review"},result.safe_summary()
    assert result.ocr_status == "success"
    assert result.document_type == "ktp"
    assert result.data.nik == "0000000000000000"
    assert "FIKTIF" in result.data.nama_lengkap.upper()
    assert result.language == "id-ID"
    request=pipeline.engine.request
    pipeline.engine.initialize()
    assert pipeline.engine.request is request
    assert pipeline.engine.config.profile == "accurate"


def test_default_lock_excludes_paddle():
    text=Path("requirements.lock").read_text().lower()
    assert "paddle" not in text
    assert "pyobjc-framework-vision==11.1" in text
    assert Path("requirements-legacy.lock").exists()



@pytest.mark.integration
def test_native_validation_after_single_extraction():
    from datetime import date
    if os.environ.get("RUN_OCR_INTEGRATION") != "1":pytest.skip("explicit native opt-in")
    path=Path("data/synthetic/phase1/document_001.png")
    if not path.exists():pytest.skip("generate fictional Phase 1 dataset first")
    pipeline=ExtractionPipeline()
    result=pipeline.extract_validated(path,reference_date=date(2026,12,15))
    assert result.extraction.language=="id-ID"
    assert result.validation_status in {"READY","NEEDS_REVIEW"}
    assert result.field_results["nik"].status=="valid"
    assert result.human_verification_status=="unreviewed"
    assert result.timing["validation_ms"]>=0
