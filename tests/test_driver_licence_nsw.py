"""Fictional NSW layout: licence number and card number are distinct fields."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, validate_record
from test_passport_layouts import line


def document(number='00001234'):
    observations = [line('Driver Licence', 200, 40, 400),
        line('New South Wales, Australia', 180, 80, 450),
        line('ORANG FIKTIF', 60, 140, 350, confidence=.96),
        line('Card Number', 600, 140, 150), line('2 000 000 001', 570, 165, 180),
        line('33 CONTOH AVE', 60, 220, 350), line('FICTION NSW 2000', 60, 250, 350),
        line('Licence No.', 60, 300, 150),
        line('Licence Class', 60, 370, 150), line('C', 60, 400, 30),
        line('Date of Birth', 300, 440, 150), line('01 JAN 1990', 300, 465, 200),
        line('Expiry Date', 550, 440, 150), line('31 DEC 2030', 550, 465, 200)]
    if number is not None:observations.append(line(number, 60, 325, 180, confidence=.94))
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=observations)


def parse(ocr, default=False):
    return KTPParser(ExtractionConfig() if default else ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)


@pytest.mark.parametrize('default', [True, False])
def test_nsw_licence_exports_as_sim_and_uses_licence_number_not_card_number(default):
    ocr = document()
    extraction = parse(ocr, default)
    assert extraction.data.no_sim == '00001234'
    assert extraction.data.nama_lengkap == 'ORANG FIKTIF'
    assert extraction.field_confidence['no_sim'] == .94
    assert {'Licence No.', '00001234'}.issubset({ocr.lines[i].text for i in extraction.field_sources['no_sim']})
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert 'kewarganegaraan' not in result.field_fallbacks
    row, issues = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    assert (row['document_type'], row['no_sim'], row['status']) == ('SIM', '00001234', 'READY')
    assert not issues
    validate_record(row)
    if not default:
        assert row['valid_until'] == '2030-12-31'
    roundtrip = ExtractionResult.from_dict(extraction.to_dict())
    assert KTPValidator().validate(roundtrip).validation_status == 'READY'


@pytest.mark.parametrize('number', [None, '0001234', '000001234', 'OO001234'])
def test_nsw_missing_or_invalid_licence_number_is_not_replaced_with_card_number(number):
    result = KTPValidator().validate(parse(document(number)))
    assert result.validation_status == 'NEEDS_REVIEW'


def test_short_licence_rule_does_not_change_indonesian_sim_validation():
    ocr = document()
    ocr.lines = [line('SURAT IZIN MENGEMUDI', 50, 50, 500),
                 line('Nama: ORANG FIKTIF', 50, 100, 500),
                 line('No. SIM: 00001234', 50, 150, 500)]
    assert KTPValidator().validate(parse(ocr)).validation_status == 'NEEDS_REVIEW'


def test_two_explicit_licence_numbers_remain_in_review():
    ocr = document()
    ocr.lines += [line('Licence No: 00005678', 60, 520, 350)]
    result = parse(ocr)
    assert result.data.no_sim is None
    assert set(result.field_candidates['no_sim']) == {'00001234', '00005678'}
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_heavy_vehicle_title_and_country_watermark_noise_are_supported():
    ocr = document()
    ocr.lines[0].text = 'low S Heavy Vehicle Driver Licence po wa/ e'
    ocr.lines[1].text = 'New South Wales, Australias'
    extraction = parse(ocr)
    assert extraction.data.no_sim == '00001234'
    assert extraction.data.nama_lengkap == 'ORANG FIKTIF'
    assert KTPValidator().validate(extraction).validation_status == 'READY'


@pytest.mark.parametrize('default', [True, False])
def test_nsw_observed_alphanumeric_licence_is_preserved_without_digit_repair(default):
    extraction = parse(document('1234AB'), default=default)
    assert extraction.data.no_sim == '1234AB'
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    row, issues = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    assert (row['document_type'],row['no_sim'],row['status']) == ('SIM','1234AB','READY')
    assert not issues
    assert KTPValidator().validate(ExtractionResult.from_dict(extraction.to_dict())).validation_status == 'READY'


def test_nsw_alphanumeric_format_is_not_accepted_on_indonesian_sim():
    ocr = OCRResult('mock','fictional','sample_001',success=True,lines=[
        line('SURAT IZIN MENGEMUDI',50,50,500),line('Nama: ORANG FIKTIF',50,100,500),
        line('No. SIM: 1234AB',50,150,500)])
    assert KTPValidator().validate(parse(ocr)).validation_status == 'NEEDS_REVIEW'
