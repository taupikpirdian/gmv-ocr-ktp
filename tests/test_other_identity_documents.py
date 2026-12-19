"""Fictional labelled documents exercise parser through persisted business output."""
import json

import pytest

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper, map_batch_result
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.excel import export_run_excel
from test_excel_export import read_rows


CASES = [
    ('e-KITAP', 'No. KITAP: 0A12/3456/XYZ', 'e_kitap', 'e-KITAP', '0A12/3456/XYZ'),
    ('PASPOR', 'No. Paspor: A0000123', 'paspor', 'PASPOR', 'A0000123'),
    ('PASSPORT', 'Passport No.: B0000456', 'paspor', 'PASPOR', 'B0000456'),
    ('NPWP', 'NPWP: 01.234.567.8-901.000', 'npwp', 'NPWP', '01.234.567.8-901.000'),
    ('NOMOR POKOK WAJIB PAJAK', 'NPWP: 0000123456789012', 'npwp', 'NPWP', '0000123456789012'),
    ('PASPOR / PASSPORT', 'No. Paspor / Passport No.: A0000123', 'paspor', 'PASPOR', 'A0000123'),
    ('KARTU IZIN TINGGAL TETAP', 'Nomor / Number: 0A12/3456/XYZ', 'e_kitap', 'e-KITAP', '0A12/3456/XYZ'),
    ('e-KITAP', 'No. KITAP: JBHAB42986', 'e_kitap', 'e-KITAP', 'JBHAB42986'),
    ('PASSPORT', 'Passport No.: E94738954', 'paspor', 'PASPOR', 'E94738954'),
    ('e-KITAP', 'NIORA: JBHAB42986', 'e_kitap', 'e-KITAP', 'JBHAB42986'),
    ('KITAS', 'NIORA: JBHAB42986', 'kitas', 'KITAS', 'JBHAB42986'),
    ('e-KITAS', 'No. NIORA: JBHAB42986', 'kitas', 'KITAS', 'JBHAB42986'),
    ('KARTU IZIN TINGGAL TERBATAS', 'NIORA: JBHAB42986', 'kitas', 'KITAS', 'JBHAB42986'),
    ('NPWP', 'NPWP: 66.105.600.2-443.000', 'npwp', 'NPWP', '66.105.600.2-443.000'),
    ('PASPOR', 'NO.PASSPOR/PASSPORT NO: B 0445355', 'paspor', 'PASPOR', 'B 0445355'),
]


def document(title, number, *, name=True, split=False):
    texts = [title]
    texts.extend(number.split(': ', 1) if split else [number])
    if name:
        texts.append('Nama / Full Name: NAMA FIKTIF')
    texts.append('Alamat: JL. FIKTIF NO. 1')
    return OCRResult('mock', 'fictional', 'sample_001', success=True,
                     lines=[OCRLine(text, .98, []) for text in texts])


@pytest.mark.parametrize('title,number,kind,export_kind,value', CASES)
@pytest.mark.parametrize('split', [False, True])
def test_other_identity_number_survives_validation_and_export(title, number, kind, export_kind, value, split):
    extraction = KTPParser().parse(document(title, number, split=split))
    assert extraction.document_type == kind
    assert extraction.data.nik == value
    assert extraction.data.nama_lengkap == 'NAMA FIKTIF'
    assert ExtractionResult.from_dict(extraction.to_dict()).data.nik == value
    validated = KTPValidator().validate(extraction)
    assert validated.validation_status == 'READY'
    row, issues = GMVOutputMapper().map(validated.to_dict(), 'fictional.jpg')
    assert row['document_type'] == export_kind
    assert row['nik'] == value
    assert row['no_sim'] is None
    assert not issues
    # A foreign permit/passport does not imply Indonesian citizenship.
    if kind in {'e_kitap', 'kitas', 'paspor'}:
        assert row['citizenship'] is None
    batch = BatchResult(1, 'doc_1', 1, 'COMPLETED', validated.validation_status,
                        source_file='fictional.jpg', structured=validated.to_dict())
    assert map_batch_result(batch)[0]['status'] == 'READY'


@pytest.mark.parametrize('title,number,kind,export_kind,value', CASES)
def test_number_saved_in_nik_column_in_json_and_excel(tmp_path, title, number, kind, export_kind, value):
    payload = KTPValidator().validate(KTPParser().parse(document(title, number))).to_dict()
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'doc_1', 1, 'COMPLETED', payload['validation_status'],
        source_file='fictional.jpg', relative_path='fictional.jpg', structured=payload))
    writer.close()
    writer.results.finalize(); writer.failed.finalize()
    rows = json.loads((tmp_path / 'results.json').read_text())
    assert rows[0]['nik'] == value
    assert rows[0]['document_type'] == export_kind
    paths, _ = export_run_excel(tmp_path)
    excel, _ = read_rows(paths['ready'])
    assert excel[1]['H'] == value


def test_conflicting_passport_numbers_stay_in_review():
    ocr = document('PASPOR', 'No. Paspor: A0000123')
    ocr.lines.append(OCRLine('No. Paspor: B0000456', .99, []))
    result = KTPValidator().validate(KTPParser().parse(ocr))
    assert result.validation_status == 'NEEDS_REVIEW'
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['nik'] is None


def test_passport_without_name_requires_review():
    result = KTPValidator().validate(KTPParser().parse(document('PASPOR', 'No. Paspor: A0000123', name=False)))
    assert result.validation_status == 'NEEDS_REVIEW'
    assert result.extraction.data.nik == 'A0000123'


def test_passport_number_is_not_repaired_during_export():
    row, _ = GMVOutputMapper().map({'document_type': 'paspor', 'validation_status': 'READY',
        'data': {'nik': 'A000?123', 'nama_lengkap': 'NAMA FIKTIF'}}, 'fictional.jpg')
    assert row['nik'] is None
    assert row['status'] == 'NEEDS_REVIEW'


def test_empty_passport_number_does_not_consume_name():
    extraction = KTPParser().parse(document('PASPOR', 'No. Paspor:'))
    assert extraction.data.nik is None
    assert extraction.data.nama_lengkap == 'NAMA FIKTIF'
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_number_confidence_comes_from_value_row():
    ocr = document('PASPOR', 'No. Paspor: A0000123', split=True)
    ocr.lines[1].confidence = .1
    result = KTPParser().parse(ocr)
    assert result.data.nik == 'A0000123'
    assert result.field_confidence['nik'] == .98


@pytest.mark.parametrize('kind,number', [('paspor', 'A0000123'), ('e_kitap', '0A12/3456'), ('npwp', '01.234.567.8-901.000')])
def test_alternate_number_formats_do_not_weaken_ktp_validation(kind, number):
    payload = {'document_type': 'ktp', 'validation_status': 'READY',
               'data': {'nik': number, 'nama_lengkap': 'NAMA FIKTIF'}}
    row, _ = GMVOutputMapper().map(payload, 'fictional.jpg')
    assert row['nik'] is None
    assert row['status'] == 'NEEDS_REVIEW'


def test_invoice_with_npwp_is_not_an_identity_document():
    ocr = document('INVOICE', 'NPWP: 01.234.567.8-901.000')
    result = KTPValidator().validate(KTPParser().parse(ocr))
    assert result.validation_status == 'UNSUPPORTED'
    assert result.extraction.data.nik is None


def test_kitas_uses_niora_instead_of_secondary_passport_number():
    ocr = document('KITAS', 'NIORA: JBHAB42986')
    ocr.lines.insert(2, OCRLine('No. Paspor: E94738954', .99, []))
    result = KTPParser().parse(ocr)
    assert result.document_type == 'kitas'
    assert result.data.nik == 'JBHAB42986'
    assert not result.field_candidates.get('nik')
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_conflicting_niora_values_require_review():
    ocr = document('KITAS', 'NIORA: JBHAB42986')
    ocr.lines.insert(2, OCRLine('NIORA: JBHAB42987', .99, []))
    result = KTPValidator().validate(KTPParser().parse(ocr))
    assert result.validation_status == 'NEEDS_REVIEW'
    assert result.extraction.data.nik is None
