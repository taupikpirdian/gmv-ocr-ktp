"""Fictional Singapore ID: alphabetic identifier and a two-line Latin name."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, validate_record
from test_passport_layouts import line


def document(number='S0000001A', inline=True):
    observations = [line('REPUBLIC OF SINGAPORE', 100, 50, 500),
        line('IDENTITY CARD NO.' + (' ' + number if inline else ''), 100, 100, 500),
        line('Name', 300, 170, 80),
        line('ORANG BIN FIKTIF', 300, 210, 400, confidence=.96),
        line('CONTOH', 300, 240, 180, confidence=.95),
        line('نص تجريبي', 300, 280, 250),
        line('Race', 300, 310, 80), line('MALAY', 300, 340, 150),
        line('Date of Birth', 300, 380, 160), line('04-01-1973', 300, 410, 180)]
    if not inline: observations.append(line(number, 350, 130, 180))
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=observations)


@pytest.mark.parametrize('inline', [True, False])
def test_singapore_card_exports_as_other_with_complete_latin_name(inline):
    ocr = document(inline=inline)
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.nik == 'S0000001A'
    assert extraction.data.nama_lengkap == 'ORANG BIN FIKTIF CONTOH'
    assert extraction.field_confidence['nama_lengkap'] == .95
    assert {'ORANG BIN FIKTIF','CONTOH'}.issubset(
        {ocr.lines[i].text for i in extraction.field_sources['nama_lengkap']})
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert not result.field_fallbacks
    row, issues = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    assert (row['document_type'], row['nik'], row['status']) == ('LAINNYA', 'S0000001A', 'READY')
    assert not issues
    validate_record(row)
    assert KTPValidator().validate(ExtractionResult.from_dict(extraction.to_dict())).validation_status == 'READY'


@pytest.mark.parametrize('number', ['S000001A','S00000001A','S0000001?','S000OOO1A'])
def test_invalid_singapore_identifier_still_requires_review(number):
    extraction = KTPParser().parse(document(number))
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_singapore_number_format_does_not_apply_to_indonesian_ktp():
    ocr = document()
    ocr.lines = [line('PROVINSI DKI JAKARTA', 50, 50, 500),
        line('NIK: S0000001A', 50, 100, 500), line('Nama: ORANG FIKTIF', 50, 150, 500),
        line('Agama: ISLAM', 50, 200, 500)]
    assert KTPValidator().validate(KTPParser().parse(ocr)).validation_status == 'NEEDS_REVIEW'


def test_transliteration_noise_and_neighbouring_sex_label_do_not_contaminate_name_or_birth():
    ocr = document()
    ocr.lines[5].text = 'il sa j'
    ocr.lines += [line('Sex', 510, 380, 50), line('M', 510, 410, 30)]
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.nama_lengkap == 'ORANG BIN FIKTIF CONTOH'
    assert extraction.data.tanggal_lahir.isoformat() == '1973-01-04'


def test_foreign_identity_selection_never_imports_fields_from_other_card():
    from test_multiple_documents import combine
    from test_driver_licence_nsw import document as licence
    ocr = combine(licence().lines, document().lines)
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.nik == 'S0000001A'
    assert extraction.data.no_sim is None
    assert extraction.data.nama_lengkap == 'ORANG BIN FIKTIF CONTOH'
    assert KTPValidator().validate(extraction).validation_status == 'READY'
    assert all(ocr.lines[source].bounding_box[0][0] >= 1350
               for sources in extraction.field_sources.values() for source in sources)


def test_foreign_card_does_not_inherit_indonesian_ktp_priority():
    from test_multiple_documents import combine
    from test_driver_licence_nsw import document as licence
    driver = licence()
    for observation in driver.lines:
        observation.confidence = .99
    ocr = combine(document().lines, driver.lines)
    extraction = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)
    assert extraction.data.no_sim == '00001234'
    assert extraction.data.nik is None
    assert KTPValidator().validate(extraction).validation_status == 'READY'


def test_foreign_number_cannot_be_exported_as_indonesian_ktp():
    result = KTPValidator().validate(KTPParser().parse(document()))
    row, _ = GMVOutputMapper().map(result.to_dict(), 'sample_001.jpg')
    row['document_type'] = 'KTP'
    with pytest.raises(ValueError):
        validate_record(row)
