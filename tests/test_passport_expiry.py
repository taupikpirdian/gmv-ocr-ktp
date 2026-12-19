"""Passport expiry follows its own labelled column and printed calendar date."""
import json

import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.excel import export_run_excel
from test_passport_layouts import line
from test_excel_export import read_rows


def extract_expiry(expiry, label='Date of expiry', extra=()):
    observations = [
        line('PASSPORT', 50, 50, 150),
        line('Passport No: A00000001', 700, 100, 250),
        line('Name: NAMA FIKTIF', 300, 180, 300),
        line('Date of birth', 300, 260, 150), line('09 SEP 1957', 300, 290, 180),
        line('Date of issue', 300, 360, 180), line('07 SEP 2015', 300, 390, 180),
        line(label, 650, 360, 220, confidence=.40),
        line(expiry, 650, 390, 180, confidence=.97), *extra,
    ]
    return KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock', 'fictional', 'sample_001', success=True, lines=observations))


@pytest.mark.parametrize('label,printed,expected', [
    ('Tarikh Tamat / Date of Expiry', '07 MAR 2021', '2021-03-07'),
    ('Date of expiry', '29 AUG 2023', '2023-08-29'),
    ('Expiry date', '29 August 2023', '2023-08-29'),
    ('Date of expiration', '29/08/2023', '2023-08-29'),
    ('Expiration date', '2023-08-29', '2023-08-29'),
])
def test_passport_expiry_is_normalized_from_labelled_value(label, printed, expected):
    extraction = extract_expiry(printed, label)
    assert extraction.data.berlaku_hingga == expected
    assert extraction.field_confidence['berlaku_hingga'] == .97
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['valid_until'] == expected
    assert row['is_lifetime'] is False


def test_invalid_calendar_expiry_is_not_repaired():
    extraction = extract_expiry('31 FEB 2023')
    assert extraction.data.berlaku_hingga is None
    assert any(w.field == 'berlaku_hingga' and w.code == 'INVALID_DATE_FORMAT' for w in extraction.warnings)
    row, _ = GMVOutputMapper().map(KTPValidator().validate(extraction).to_dict(), 'fictional.jpg')
    assert row['valid_until'] is None


@pytest.mark.parametrize('printed', ['29 A0G 2023', '29 AUG 23', '29 AUG 2023 30 AUG 2023'])
def test_uncertain_passport_expiry_is_not_guessed(printed):
    extraction = extract_expiry(printed)
    assert extraction.data.berlaku_hingga is None
    row, _ = GMVOutputMapper().map(KTPValidator().validate(extraction).to_dict(), 'fictional.jpg')
    assert row['valid_until'] is None


def test_conflicting_expiry_dates_are_omitted():
    extraction = extract_expiry('29 AUG 2023', extra=[
        line('Date of expiry: 30 AUG 2023', 650, 450, 300)])
    assert extraction.data.berlaku_hingga is None
    assert set(extraction.field_candidates['berlaku_hingga']) == {'2023-08-29', '2023-08-30'}
    row, _ = GMVOutputMapper().map(KTPValidator().validate(extraction).to_dict(), 'fictional.jpg')
    assert row['valid_until'] is None


def test_passport_expiry_survives_json_and_excel_export(tmp_path):
    result = KTPValidator().validate(extract_expiry('29 AUG 2023'))
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'doc_1', 1, 'COMPLETED', result.validation_status,
        source_file='fictional.jpg', relative_path='fictional.jpg', structured=result.to_dict()))
    writer.close()
    writer.results.finalize(); writer.failed.finalize()
    record = json.loads((tmp_path / 'results.json').read_text())[0]
    assert record['valid_until'] == '2023-08-29'
    paths, _ = export_run_excel(tmp_path)
    rows, _ = read_rows(paths['ready'])
    assert rows[1]['AB'] == '2023-08-29'


@pytest.mark.parametrize('printed,expected', [
    ('24 4月/APR 2027', '2027-04-24'),
    ('24 4F/APR 2027', '2027-04-24'),
    ('31 MAR/MAR 2026', '2026-03-31'),
    ('18 CZE/JUN 2019', '2019-06-18'),
])
def test_multilingual_month_values(printed, expected):
    assert extract_expiry(printed).data.berlaku_hingga == expected


@pytest.mark.parametrize('printed', ['24 5月/APR 2027', '18 JUN/JUL 2019'])
def test_conflicting_printed_months_are_not_selected(printed):
    assert extract_expiry(printed).data.berlaku_hingga is None


def test_french_expiry_translation_and_field_counter_are_only_labels():
    extraction = extract_expiry('31 MAR/MAR 2026',
        'Data di scadenza. Date of expiry. Date d’expiration. (8)')
    assert extraction.data.berlaku_hingga == '2026-03-31'


def test_english_expiry_label_with_french_translation_has_no_inline_value():
    assert extract_expiry('31 MAR/MAR 2026',
        'Date of expiry. Date d’expiration. (8)').data.berlaku_hingga == '2026-03-31'


def test_expiry_uses_fragment_geometry_when_vertical_text_reorders_rows():
    observations = [
        line('PASSPORT', 50, 50, 150), line('Passport No: A00000001', 700, 100, 250),
        line('Name: NAMA FIKTIF', 300, 200, 300),
        line('Date of expiry', 630, 480, 170, height=20),
        line('HEBEI', 320, 500, 130, height=25),
        line('24 4月/APR 2027', 630, 500, 210, height=25),
        line('000000000X', 940, 460, 18, height=120),
        line("# M 4 / Bearer\'s signature", 630, 545, 250),
    ]
    result = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock', 'fictional', 'sample_001', success=True, lines=observations))
    assert result.data.berlaku_hingga == '2027-04-24'
    assert set(result.field_sources['berlaku_hingga']) == {3, 5}
