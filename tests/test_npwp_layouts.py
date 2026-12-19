"""Unlabelled NPWP names need number/name/address layout evidence."""
import json

import pytest

from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.excel import export_run_excel
from test_excel_export import read_rows
from test_passport_layouts import line


def parse(name='PT. USAHA FIKTIF', *, split=False, extra=(), boxes=True,
          address='JL. CONTOH NO. 1', name_x=80, name_y=400):
    observations = [line('KEMENTERIAN KEUANGAN REPUBLIK INDONESIA', 200, 50, 900),
        line('DIREKTORAT JENDERAL PAJAK', 320, 140, 750)]
    if split:
        observations += [line('NPWP:', 80, 260, 140),
                         line('01.234.567.8-901.000', 300, 300, 570)]
    else:
        observations += [line('NPWP: 01.234.567.8-901.000', 80, 280, 800, height=45)]
    observations += [line(name, name_x, name_y, 800, confidence=.96, height=45),
        line(address, 80, name_y + 120, 900, height=40),
        line('KOTA FIKTIF, JAWA BARAT', 80, name_y + 175, 1000, height=40),
        line('TERDAFTAR: 22-02-2005', 80, name_y + 260, 500), *extra]
    if not boxes:
        for observation in observations:
            observation.bounding_box = []
    return KTPParser().parse(OCRResult('mock', 'fictional', 'sample_001',
                                     success=True, lines=observations))


@pytest.mark.parametrize('name,kind', [('PT. USAHA FIKTIF', 'BUSINESS'),
    ('CV USAHA FIKTIF', 'BUSINESS'), ('ORANG FIKTIF', 'INDIVIDUAL')])
@pytest.mark.parametrize('split', [False, True])
def test_npwp_unlabelled_name_survives_validation_and_mapping(name, kind, split):
    result = parse(name, split=split)
    assert result.data.nama_lengkap == name
    assert result.data.nik == '01.234.567.8-901.000'
    assert result.field_confidence['nama_lengkap'] == .96
    assert result.field_sources['nama_lengkap'] == ([2, 3, 4, 5] if split else [2, 3, 4])
    validated = KTPValidator().validate(result)
    assert validated.validation_status == 'READY'
    row, issues = GMVOutputMapper().map(validated.to_dict(), 'fictional.jpg')
    assert row['name'] == name and row['type'] == kind
    assert not issues


@pytest.mark.parametrize('name', ['JL. CONTOH', 'KOTA FIKTIF', 'TERDAFTAR',
    'DIREKTORAT JENDERAL PAJAK', 'KANTOR PELAYANAN PAJAK', 'PENERBIT: 441'])
def test_npwp_metadata_or_address_cannot_be_a_name(name):
    assert parse(name).data.nama_lengkap is None


@pytest.mark.parametrize('kwargs', [dict(boxes=False), dict(name_x=1000),
    dict(name_y=800), dict(address='KOTA FIKTIF')])
def test_unconfirmed_npwp_layout_stays_in_review(kwargs):
    validated = KTPValidator().validate(parse(**kwargs))
    assert validated.validation_status == 'NEEDS_REVIEW'
    assert validated.extraction.data.nama_lengkap is None


def test_explicit_npwp_name_is_preserved():
    result = parse(extra=[line('Nama: NAMA RESMI FIKTIF', 80, 750, 800)])
    assert result.data.nama_lengkap == 'NAMA RESMI FIKTIF'


def test_conflicting_npwp_numbers_do_not_enable_name_recovery():
    result = parse(extra=[line('NPWP: 98.765.432.1-901.000', 80, 750, 800)])
    assert result.data.nik is None
    assert result.data.nama_lengkap is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_recovered_npwp_business_name_survives_json_and_excel(tmp_path):
    validated = KTPValidator().validate(parse())
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'doc_1', 1, 'COMPLETED', validated.validation_status,
        source_file='fictional.jpg', relative_path='fictional.jpg', structured=validated.to_dict()))
    writer.close()
    writer.results.finalize(); writer.failed.finalize()
    record = json.loads((tmp_path / 'results.json').read_text())[0]
    assert (record['nik'], record['name'], record['type'], record['status']) == (
        '01.234.567.8-901.000', 'PT. USAHA FIKTIF', 'BUSINESS', 'READY')
    paths, _ = export_run_excel(tmp_path)
    rows, _ = read_rows(paths['ready'])
    assert rows[1]['H'] == '01.234.567.8-901.000'
    assert rows[1]['I'] == 'PT. USAHA FIKTIF'
    assert rows[1]['AF'] == 'BUSINESS'
