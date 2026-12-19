"""Fictional HK layout distinguishes the identity number from chip digits."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, validate_record
from test_passport_layouts import line


def document(number='A000001(2)'):
    return OCRResult('mock','fictional','sample_001',success=True,lines=[
        line('HONG KONG PERMANENT IDENTITY CARD',160,110,520,height=35),
        line('ORANG FIKTIF',110,180,250,confidence=.97,height=25),
        line('0700 0000 0000',280,225,250),
        line('Date of Birth',280,285,180), line('26-02-1970',280,315,180),
        line('Date of Issue',280,365,180), line('10-08-05',280,440,160),
        line(number,500,440,200,confidence=.95,height=30)])


@pytest.mark.parametrize('number', ['A000001(2)','AB000001(A)','A000001 (2)'])
def test_hong_kong_identity_exports_as_other_and_preserves_parenthesized_digit(number):
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(document(number))
    assert extraction.data.nik == number
    assert extraction.data.nama_lengkap == 'ORANG FIKTIF'
    assert extraction.field_confidence['nik'] == .95
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert not result.field_fallbacks
    row, issues = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    assert (row['document_type'],row['nik'],row['status']) == ('LAINNYA',number,'READY')
    assert not issues
    validate_record(row)
    assert KTPValidator().validate(ExtractionResult.from_dict(extraction.to_dict())).validation_status == 'READY'


@pytest.mark.parametrize('change', ['invalid_number','no_number','no_title','no_name'])
def test_incomplete_hk_identity_does_not_use_chip_number_or_dates(change):
    ocr = document()
    if change=='invalid_number':ocr.lines[-1].text='AOOOOO1(2)'
    elif change=='no_number':ocr.lines[-1].text=''
    elif change=='no_title':ocr.lines[0].text='UNREADABLE'
    else:ocr.lines[1].text=''
    assert KTPValidator().validate(KTPParser().parse(ocr)).validation_status != 'READY'


def test_conflicting_hk_identity_numbers_remain_in_review():
    ocr = document()
    ocr.lines.append(line('A000002(3)',500,442,200,height=30))
    extraction = KTPParser().parse(ocr)
    assert extraction.data.nik is None
    assert set(extraction.field_candidates['nik']) == {'A000001(2)','A000002(3)'}
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'
