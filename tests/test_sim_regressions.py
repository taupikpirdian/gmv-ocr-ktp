from datetime import date

import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules, ReviewRules


def parse_sim(*body, default_fields=False, confidence=.98):
    lines = ['SURAT IZIN MENGEMUDI', 'Nama : BUDI CONTOH PRIA', *body]
    return KTPParser(ExtractionConfig() if default_fields else ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock', 'none', 'fictional_sim', success=True,
                  lines=[OCRLine(text, confidence, []) for text in lines]))


def test_sim_without_number_requires_review():
    result = KTPValidator().validate(parse_sim('Alamat : JL CONTOH'))
    assert result.validation_status == 'NEEDS_REVIEW'
    assert any(i.field == 'no_sim' and i.code == 'MISSING_PRIORITY_FIELD' for i in result.issues)


@pytest.mark.parametrize('number', ['ABC123456789', '123', '12345678901234567'])
def test_invalid_sim_number_requires_review(number):
    result = KTPValidator().validate(parse_sim('No. SIM : ' + number))
    assert result.validation_status == 'NEEDS_REVIEW'
    assert result.field_results['no_sim'].status == 'invalid'


def test_sim_number_confidence_is_required():
    rules=ValidationRules(review=ReviewRules(low_priority_field_confidence=True))
    extraction = parse_sim('No. SIM : 001234567890')
    extraction.field_confidence['no_sim'] = .85
    assert KTPValidator(rules).validate(extraction).validation_status == 'NEEDS_REVIEW'
    extraction.field_confidence['no_sim'] = None
    assert KTPValidator(rules).validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_default_scan_extracts_sim_number():
    extraction = parse_sim('No. SIM : 001234567890', default_fields=True)
    assert extraction.data.no_sim == '001234567890'
    assert extraction.status != 'needs_review'
    assert KTPValidator().validate(extraction).validation_status == 'READY'


@pytest.mark.parametrize('separator', ['', ':', '•', '-', '＝'])
def test_sim_fields_without_colon(separator):
    extraction = parse_sim(
        f'Alamat {separator} JL CONTOH', 'RT 01/02 KEL CONTOH',
        f'Tempat & {separator} BANDUNG', f'Tgl.Lahir {separator} 30-12-1989',
        f'Tinggi {separator} 173 cm', f'Pekerjaan {separator} SWASTA',
        f'No. SIM {separator} 001234567890', 'Berlaku s/d: 30-12-2028')
    assert extraction.data.no_sim == '001234567890'
    assert extraction.data.tanggal_lahir == date(1989, 12, 30)
    assert extraction.data.tempat_lahir == 'BANDUNG'
    assert extraction.data.pekerjaan == 'SWASTA'
    assert extraction.data.alamat == 'JL CONTOH RT 01/02 KEL CONTOH'
    assert KTPValidator().validate(extraction).validation_status == 'READY'


def test_sim_labels_followed_by_separate_value_rows():
    extraction = parse_sim('Tempat & : BANDUNG', 'Tgl. Lahir', '30-12-1989',
                           'No. SIM', '001234567890', 'Berlaku s/d: 30-12-2028')
    assert extraction.data.no_sim == '001234567890'
    assert extraction.data.tanggal_lahir == date(1989, 12, 30)


def test_sim_standalone_number_in_body_does_not_use_footer_number():
    extraction = parse_sim('Alamat : JL CONTOH', 'Pekerjaan : SWASTA',
                           '001234567890', 'Berlaku s/d: 30-12-2028',
                           'NRP 123456789012', '081234567890')
    assert extraction.data.no_sim == '001234567890'


def test_sim_empty_label_does_not_consume_next_field():
    extraction = parse_sim('Alamat:', 'Tempat & : BANDUNG', 'Tgl. Lahir',
                           'Tinggi : 170 cm', 'No. SIM', 'Berlaku s/d: 30-12-2028')
    assert extraction.data.no_sim is None
    assert extraction.data.tanggal_lahir is None
    assert extraction.data.alamat is None
    assert extraction.data.tempat_lahir == 'BANDUNG'


def test_sim_gender_word_inside_name_is_preserved():
    ocr = OCRResult('mock', 'none', 'fictional_sim', success=True, lines=[
        OCRLine('SURAT IZIN MENGEMUDI', .99, []),
        OCRLine('Nama : PRIA BUDI PRIA', .99, []),
        OCRLine('No. SIM : 001234567890', .99, [])])
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.nama_lengkap == 'PRIA BUDI'


def test_sim_quality_assesses_number_instead_of_nik():
    result = KTPValidator().validate(parse_sim('No. SIM : 001234567890'))
    assert result.quality['priority_fields'] == ['no_sim', 'nama_lengkap']
    assert result.quality['priority_field_completeness'] == 1


def test_export_does_not_trust_saved_ready_sim_without_number():
    from ktp_extractor.exporters.mapper import GMVOutputMapper, map_batch_result
    from ktp_extractor.models.batch_result import BatchResult
    payload = KTPValidator().validate(parse_sim('Alamat : JL CONTOH')).to_dict()
    payload['validation_status'] = 'READY'  # A result saved by the old validator.
    row, issues = GMVOutputMapper().map(payload, 'fictional.jpg')
    assert row['status'] == 'NEEDS_REVIEW'
    assert any(i['field'] == 'no_sim' for i in issues)
    result = BatchResult(1, 'doc', 1, 'COMPLETED', 'READY',
                         source_file='fictional.jpg', structured=payload)
    assert map_batch_result(result)[0]['status'] == 'NEEDS_REVIEW'


def test_expiry_is_not_reused_as_missing_sim_number():
    extraction = parse_sim('Berlaku s/d: 30-12-2028', 'No. SIM')
    assert extraction.data.no_sim is None
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_saved_ready_sim_with_invalid_number_is_suppressed_on_export():
    from ktp_extractor.exporters.mapper import GMVOutputMapper
    payload = KTPValidator().validate(parse_sim('No. SIM : ABC123456789')).to_dict()
    payload['validation_status'] = 'READY'
    payload['field_results'] = {}
    row, issues = GMVOutputMapper().map(payload, 'fictional.jpg')
    assert row['status'] == 'NEEDS_REVIEW'
    assert row['no_sim'] is None
    assert any(i['field'] == 'no_sim' for i in issues)


def test_footer_phone_is_not_a_sim_number_when_expiry_label_is_unreadable():
    extraction = parse_sim('Pekerjaan : SWASTA', 'TIDAK TERBACA',
                           'BANDUNG, 01-01-2020', 'DIRLANTAS POLDA', '081234567890')
    assert extraction.data.no_sim is None
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_conflicting_sim_numbers_require_review():
    extraction = parse_sim('No. SIM : 001234567890', 'No. SIM : 001234567891')
    result = KTPValidator().validate(extraction)
    assert extraction.data.no_sim is None
    assert result.validation_status == 'NEEDS_REVIEW'
    assert result.field_results['no_sim'].status == 'ambiguous'
