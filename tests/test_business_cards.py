"""Business cards are accepted without treating contact numbers as identity IDs."""
import json

import pytest

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.excel import export_run_excel
from test_excel_export import read_rows


def parse_card(texts):
    return KTPParser().parse(OCRResult('mock', 'fictional', 'sample_001', success=True,
        lines=[OCRLine(text, .98, []) for text in texts]))


@pytest.mark.parametrize('title', ['KARTU NAMA', 'BUSINESS CARD', 'NAME CARD'])
def test_business_card_without_any_number_is_ready(title):
    extraction = parse_card([title, 'Nama: BUDI CONTOH', 'Pekerjaan: DIREKTUR'])
    assert extraction.document_type == 'kartu_nama'
    assert extraction.data.nik is None
    assert extraction.data.nama_lengkap == 'BUDI CONTOH'
    assert ExtractionResult.from_dict(extraction.to_dict()).document_type == 'kartu_nama'
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    assert 'MISSING_PRIORITY_FIELD' not in result.review_reasons
    row, issues = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['status'] == 'READY'
    assert row['document_type'] == 'KARTU NAMA'
    assert row['nik'] is row['no_sim'] is None
    assert not issues


def test_titleless_business_card_has_name_and_contact_evidence():
    result = KTPValidator().validate(parse_card([
        'Nama: BUDI CONTOH', 'Email: budi@example.invalid', 'Telp: 081234567890']))
    assert result.extraction.document_type == 'kartu_nama'
    assert result.validation_status == 'READY'
    assert result.extraction.data.nik is None


def test_contact_number_is_never_exported_as_nik():
    result = KTPValidator().validate(parse_card([
        'KARTU NAMA', 'Nama: BUDI CONTOH', 'No: 081234567890', 'Telp: 0000000000000000']))
    assert result.validation_status == 'READY'
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['nik'] is None


def test_business_card_without_readable_name_still_needs_review():
    result = KTPValidator().validate(parse_card(['KARTU NAMA', 'Telp: 081234567890']))
    assert result.extraction.document_type == 'kartu_nama'
    assert result.validation_status == 'NEEDS_REVIEW'


def test_business_card_name_on_next_row():
    result = KTPValidator().validate(parse_card(['KARTU NAMA', 'Nama:', 'BUDI CONTOH']))
    assert result.validation_status == 'READY'
    assert result.extraction.data.nama_lengkap == 'BUDI CONTOH'


def test_conflicting_business_card_names_need_review():
    result = KTPValidator().validate(parse_card([
        'KARTU NAMA', 'Nama: BUDI CONTOH', 'Nama: NAMA LAIN FIKTIF']))
    assert result.validation_status == 'NEEDS_REVIEW'
    assert result.extraction.data.nama_lengkap is None


def test_invoice_contact_details_do_not_turn_it_into_business_card():
    result = KTPValidator().validate(parse_card([
        'INVOICE', 'Nama: BUDI CONTOH', 'Email: budi@example.invalid', 'Telp: 081234567890']))
    assert result.validation_status == 'UNSUPPORTED'


def test_card_without_number_is_saved_in_ready_json_and_excel(tmp_path):
    result = KTPValidator().validate(parse_card(['KARTU NAMA', 'Nama: BUDI CONTOH']))
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'doc_1', 1, 'COMPLETED', result.validation_status,
        source_file='fictional.jpg', relative_path='fictional.jpg', structured=result.to_dict()))
    writer.close()
    writer.results.finalize(); writer.failed.finalize()
    rows = json.loads((tmp_path / 'results.json').read_text())
    assert rows[0]['status'] == 'READY'
    assert rows[0]['nik'] is None
    assert rows[0]['document_type'] == 'KARTU NAMA'
    paths, _ = export_run_excel(tmp_path)
    excel, _ = read_rows(paths['ready'])
    assert excel[1]['D'] == 'READY'
    assert 'H' not in excel[1]
    assert excel[1]['I'] == 'BUDI CONTOH'
