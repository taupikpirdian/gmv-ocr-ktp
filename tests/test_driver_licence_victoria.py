"""Fictional Victoria layouts keep both name lines and leading licence zeroes."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, validate_record
from test_passport_layouts import line


def document(number='000001234', name=('GIVEN FIKTIF','FAMILY')):
    observations = [line('DRIVER LICENCE', 300, 90, 300, height=30),
        line('VICTORIA AUSTRALIA', 280, 120, 320, height=24),
        line('LICENCE NO.', 630, 150, 130, height=22),
        line('16 CONTOH ST', 120, 220, 250), line('FICTION VIC 3000',120,250,300),
        line('LICENCE EXPIRY', 120, 290, 190), line('16-05-2020',120,315,200),
        line('DATE OF BIRTH', 350, 290, 180), line('27-06-1983',350,315,200),
        line('LICENCE TYPE',120,355,180), line('CAR',120,380,70),
        line('CONDITIONS',350,355,180), line('S',350,380,30),
        line('27061983',590,410,160)]
    observations += [line(text,120,140+index*24,250,confidence=.97-index*.01,height=26)
                     for index,text in enumerate(name)]
    if number is not None:observations.append(line(number,630,170,150,confidence=.94,height=24))
    return OCRResult('mock','fictional','sample_001',success=True,lines=observations)


@pytest.mark.parametrize('default', [True,False])
@pytest.mark.parametrize('name', [('GIVEN FIKTIF','FAMILY'),('GIVEN C','FAMILY')])
def test_victoria_licence_exports_as_sim_with_complete_name_and_nine_digit_number(default,name):
    ocr = document(name=name)
    extraction = KTPParser(ExtractionConfig() if default else ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.no_sim == '000001234'
    assert extraction.data.nama_lengkap == ' '.join(name)
    assert extraction.field_confidence['no_sim'] == .94
    assert extraction.field_confidence['nama_lengkap'] == .96
    assert set(name).issubset({ocr.lines[i].text for i in extraction.field_sources['nama_lengkap']})
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert not result.field_fallbacks
    row, issues = GMVOutputMapper().map(result.to_dict(),'sample_001.jpg')
    assert (row['document_type'],row['no_sim'],row['status']) == ('SIM','000001234','READY')
    assert not issues
    validate_record(row)
    if not default:assert row['valid_until'] == '2020-05-16'
    assert KTPValidator().validate(ExtractionResult.from_dict(extraction.to_dict())).validation_status == 'READY'


@pytest.mark.parametrize('number', [None,'00001234','0000001234','O00001234'])
def test_missing_or_invalid_victoria_number_does_not_use_birth_digits(number):
    extraction = KTPParser().parse(document(number))
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_two_victoria_licence_numbers_remain_a_conflict():
    ocr = document()
    ocr.lines.append(line('LICENCE NO: 000005678',630,210,260))
    extraction = KTPParser().parse(ocr)
    assert extraction.data.no_sim is None
    assert set(extraction.field_candidates['no_sim']) == {'000001234','000005678'}
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'
