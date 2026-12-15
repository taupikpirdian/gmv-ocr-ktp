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
