from datetime import date
import json
from pathlib import Path
import pytest
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser


@pytest.fixture
def validation_extraction():
    """Fictional authored OCR fixture; confidence values here are test inputs only."""
    fixture = Path(__file__).parent/"fixtures/complete_ktp.json"
    return KTPParser().parse(OCRResult.from_dict(json.loads(fixture.read_text())))


@pytest.fixture
def reference_date():
    return date(2026, 12, 15)
