"""Fictional Mandarin card layout with Latin name above a bottom-right ID."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, validate_record
from test_passport_layouts import line


def document(number='A100000001'):
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=[
        line('Min', 130, 190, 55, height=22), line('Qing', 240, 190, 60, height=22),
        line('Lin', 350, 190, 55, height=22), line('unreadable', 50, 250, 350),
        line('E45316', 140, 330, 270, height=28),
        line(number, 490, 400, 180, confidence=.95, height=32)])


def test_mandarin_layout_exports_bottom_right_identifier_as_other():
    ocr = document()
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.nik == 'A100000001'
    assert extraction.data.nama_lengkap == 'Min Qing Lin'
    assert extraction.field_confidence['nik'] == .95
    assert set(extraction.field_sources['nama_lengkap']) >= {0, 1, 2}
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert not result.field_fallbacks
    row, issues = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    assert (row['document_type'], row['nik'], row['status']) == ('LAINNYA', 'A100000001', 'READY')
    assert not issues
    validate_record(row)


@pytest.mark.parametrize('change', ['bad_number','number_above_name','missing_name','missing_date_context'])
def test_mandarin_card_does_not_pass_without_observed_layout_identity(change):
    ocr = document()
    if change=='bad_number':ocr.lines[-1].text='A1OOOOOOO1'
    elif change=='number_above_name':ocr.lines[-1]=line('A100000001',490,100,180)
    elif change=='missing_name':ocr.lines[0:3]=[]
    else:ocr.lines[4].text='UNREADABLE'
    assert KTPValidator().validate(KTPParser().parse(ocr)).validation_status != 'READY'


def test_two_bottom_right_numbers_remain_in_review():
    ocr = document()
    ocr.lines.append(line('A100000002', 490, 402, 180, height=32))
    extraction = KTPParser().parse(ocr)
    assert extraction.data.nik is None
    assert set(extraction.field_candidates['nik']) == {'A100000001', 'A100000002'}
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'
