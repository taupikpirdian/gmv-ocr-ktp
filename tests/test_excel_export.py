"""Synthetic filenames and values only; verify the persisted OOXML cells."""
import csv
import json
import stat
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

from ktp_extractor.cli import app
from ktp_extractor.exporters.excel import ExcelWriter, XML_NS, export_run_excel
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.mapper import phone_from_filename
from ktp_extractor.models.batch_result import BatchResult


def read_rows(path):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
        sheet = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
    namespace = {'s': XML_NS}
    rows = []
    for row in sheet.findall('s:sheetData/s:row', namespace):
        values = {}
        for cell in row:
            assert cell.attrib['t'] == 'inlineStr'
            assert cell.find('s:f', namespace) is None
            values[cell.attrib['r'].rstrip('0123456789')] = cell.find('s:is/s:t', namespace).text
        rows.append(values)
    return rows, sheet


@pytest.mark.parametrize('filename,expected', [
    ('081234567890.jpg', '081234567890'),
    ('081234567890-1.JPG', '081234567890'),
    ('KTP_081234567890 (2).png', '081234567890'),
    ('6281234567890.jpeg', '6281234567890'),
    ('+6281234567890.jpg', '+6281234567890'),
    ('ktp_081234567890_081234567890.png', '081234567890'),
    ('ktp_081234567890_089876543210.png', None),
    ('3173000000000000.jpg', None),
    ('0812345678901234.jpg', None),
    ('0006281234567890.jpg', None),
    ('1234567.jpg', None), ('bg.jpg', None), ('08123.jpg', None),
    ('081234567890/not-a-phone.jpg', None),
])
def test_phone_from_filename(filename, expected):
    assert phone_from_filename(filename) == expected


def saved_run(directory, finalize_arrays=True):
    writer = JSONExportWriter(directory)
    cases = [
        ('READY', 'COMPLETED', 'a/081234567890-1.jpg', None, 'ktp'),
        ('NEEDS_REVIEW', 'COMPLETED', 'b/081234567890-1.jpg', None, 'sim'),
        ('FAILED', 'FAILED', '089876543210.jpg', 'CORRUPT_IMAGE', None),
        ('UNSUPPORTED', 'COMPLETED', '6281234567890.jpg', None, 'non_ktp'),
        ('READY', 'COMPLETED', 'unknown.jpg', None, 'unknown'),
        (None, 'CANCELLED', '+628111111111.jpg', None, None),
    ]
    for sequence, (status, job, source, error, document) in enumerate(cases):
        writer.write(BatchResult(sequence, f'doc_{sequence}', 1, job, status,
            source_file=source.split('/')[-1], relative_path=source, error_code=error,
            structured={'document_type': document, 'data': {'nik': '0000000000000000',
                'nama_lengkap': '=HYPERLINK("https://example.invalid")', 'rt': '001'},
                'review_reasons': ['MISSING_PRIORITY_FIELD'] if status == 'NEEDS_REVIEW' else []}))
    writer.close()
    if finalize_arrays:
        writer.results.finalize();writer.failed.finalize()
    return writer


def test_all_dispositions_phone_reason_and_text_cells(tmp_path):
    saved_run(tmp_path)
    paths, count = export_run_excel(tmp_path, expected_records=6)
    assert {key: path.name for key, path in paths.items()} == {
        'ready': 'ready_result.xlsx', 'review': 'review_result.xlsx', 'failed': 'failed_result.xlsx'}
    ready, sheet = read_rows(paths['ready'])
    review, _ = read_rows(paths['review'])
    failed, _ = read_rows(paths['failed'])
    assert [row['D'] for row in ready[1:]] == ['READY']
    assert [row['D'] for row in review[1:]] == ['NEEDS_REVIEW']
    assert [row['D'] for row in failed[1:]] == ['FAILED', 'UNSUPPORTED', 'FAILED', 'CANCELLED']
    rows = [ready[0], *ready[1:], *review[1:], *failed[1:]]
    assert count == 6 and len(rows) == 7
    assert rows[0]['C'] == 'No HP Nasabah'
    assert [row['D'] for row in rows[1:]] == [
        'READY', 'NEEDS_REVIEW', 'FAILED', 'UNSUPPORTED', 'FAILED', 'CANCELLED']
    assert rows[1]['C'] == rows[2]['C'] == '081234567890'
    assert rows[1]['B'] != rows[2]['B']
    assert rows[1]['B'] == 'identities/a/081234567890-1.jpg'
    assert rows[2]['B'] == 'identities/b/081234567890-1.jpg'
    assert rows[3]['C'] == '089876543210' and rows[3]['F'] == 'CORRUPT_IMAGE'
    assert 'Gambar rusak' in rows[3]['E']
    assert 'MISSING_PRIORITY_FIELD' in rows[2]['E']
    assert 'Nomor HP tidak ditemukan' in rows[5]['E']
    assert rows[1]['H'] == '0000000000000000'
    assert rows[1]['I'].startswith('HYPERLINK') and rows[1]['O'] == '001'
    assert rows[6]['C'] == '+628111111111'
    assert all(row['E'] for row in rows[1:])
    assert sheet.find(f'{{{XML_NS}}}autoFilter').attrib['ref'] == 'A1:AF2'
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in paths.values())
    assert not list(tmp_path.glob('*.tmp'))
    with pytest.raises(FileExistsError):
        export_run_excel(tmp_path)


def test_finalization_creates_excel_automatically(tmp_path):
    writer = saved_run(tmp_path, finalize_arrays=False)
    summary = {'status': 'COMPLETED', 'performance': {'elapsed_seconds': 1}, 'workers': 1,
        'summary': {'discovered': 6, 'processed': 5, 'pending': 0}}
    exported = writer.finalize(summary)
    assert exported['excel_files'] == {
        'ready': 'ready_result.xlsx', 'review': 'review_result.xlsx', 'failed': 'failed_result.xlsx'}
    assert exported['excel_records'] == 6
    assert sum(len(read_rows(tmp_path / name)[0])-1 for name in exported['excel_files'].values()) == 6
    assert not (tmp_path/'results.xlsx').exists()
    assert json.loads((tmp_path / 'results.json').read_text())[0]['phone_number'] == '081234567890'
    assert json.loads((tmp_path / 'failed.json').read_text())[0]['phone_number'] == '089876543210'


def test_partial_and_empty_export(tmp_path):
    writer = JSONExportWriter(tmp_path);writer.close()
    writer.results.finalize(partial=True);writer.failed.finalize(partial=True)
    paths, count = export_run_excel(tmp_path, partial=True, expected_records=0)
    assert {path.name for path in paths.values()} == {
        'ready_result.partial.xlsx', 'review_result.partial.xlsx', 'failed_result.partial.xlsx'}
    assert count == 0
    assert all(len(read_rows(path)[0]) == 1 for path in paths.values())


@pytest.mark.parametrize('kind', ['truncated', 'wrong_document', 'count'])
def test_mismatch_does_not_publish_excel(tmp_path, kind):
    saved_run(tmp_path)
    if kind == 'truncated':
        path = tmp_path / 'technical_results.jsonl'
        path.write_text('\n'.join(path.read_text().splitlines()[:-1]) + '\n')
    elif kind == 'wrong_document':
        path = tmp_path / 'manifest.csv'
        path.write_text(path.read_text().replace('doc_0', 'doc_other'))
    with pytest.raises(ValueError, match='EXPORT_'):
        export_run_excel(tmp_path, expected_records=7 if kind == 'count' else 6)
    assert not list(tmp_path.glob('*.xlsx'))
    assert not list(tmp_path.glob('*.tmp'))


def test_export_cli_without_ocr(tmp_path):
    saved_run(tmp_path)
    (tmp_path / 'batch_summary.json').write_text(json.dumps({
        'status': 'CANCELLED', 'storage': {'records_written': 6}}))
    result = CliRunner().invoke(app, ['export-excel', '--run', str(tmp_path)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)['records_written'] == 6
    assert (tmp_path / 'ready_result.partial.xlsx').exists()
    assert (tmp_path / 'review_result.partial.xlsx').exists()
    assert (tmp_path / 'failed_result.partial.xlsx').exists()


def test_mapper_review_goes_to_review_workbook(tmp_path):
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'sim', 1, 'COMPLETED', 'READY',
        source_file='fictional.jpg', relative_path='fictional.jpg',
        structured={'document_type': 'sim', 'validation_status': 'READY',
                    'data': {'nama_lengkap': 'NAMA FIKTIF'}}))
    writer.close()
    paths, count = export_run_excel(tmp_path, expected_records=1)
    assert count == 1
    assert len(read_rows(paths['ready'])[0]) == len(read_rows(paths['failed'])[0]) == 1
    rows, _ = read_rows(paths['review'])
    assert rows[1]['D'] == 'NEEDS_REVIEW'
    assert 'MISSING_PRIORITY_FIELD' in rows[1]['E']


def test_excel_religion_has_no_ocr_boundary_symbols(tmp_path):
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'fictional', 1, 'COMPLETED', 'READY',
        source_file='fictional.jpg', relative_path='fictional.jpg',
        structured={'document_type': 'ktp', 'validation_status': 'READY',
                    'data': {'agama': '* : BUDHA', 'nama_lengkap': "Dr. D'CONTOH, S.H.",
                             'pekerjaan': '_: KARYAWAN SWASTA'}}))
    writer.close()
    paths, _ = export_run_excel(tmp_path)
    rows, _ = read_rows(paths['ready'])
    assert rows[1]['U'] == 'BUDHA'
    assert rows[1]['I'] == "Dr. D'CONTOH, S.H."
    assert rows[1]['W'] == 'KARYAWAN SWASTA'


def test_excel_occupation_with_digits_is_left_blank(tmp_path):
    writer = JSONExportWriter(tmp_path)
    writer.write(BatchResult(1, 'fictional', 1, 'COMPLETED', 'READY',
        source_file='fictional.jpg', relative_path='fictional.jpg',
        structured={'document_type': 'ktp', 'validation_status': 'READY',
                    'data': {'pekerjaan': '08-02-20-12'}}))
    writer.close()
    paths, _ = export_run_excel(tmp_path)
    rows, _ = read_rows(paths['ready'])
    assert 'X' not in rows[1]


@pytest.mark.parametrize('saved_metadata', [False, True])
def test_excel_identity_path_includes_input_folder(tmp_path, saved_metadata):
    saved_run(tmp_path)
    input_path = '/original/input/2017'
    if saved_metadata:
        (tmp_path/'summary.json').write_text(json.dumps({'input_path': input_path}))
        paths, _ = export_run_excel(tmp_path)
    else:
        paths, _ = export_run_excel(tmp_path, input_path=input_path)
    ready, _ = read_rows(paths['ready'])
    failed, _ = read_rows(paths['failed'])
    assert ready[1]['B'] == 'identities/2017/a/081234567890-1.jpg'
    assert failed[1]['B'] == 'identities/2017/089876543210.jpg'
    assert ready[1]['A'] == '081234567890-1.jpg'
    with (tmp_path/'manifest.csv').open(newline='') as stream:
        assert next(csv.DictReader(stream))['relative_path'] == 'a/081234567890-1.jpg'


def test_xml_escape_control_characters_and_excel_limit(tmp_path):
    writer = ExcelWriter(tmp_path / 'results.xlsx')
    writer.append({'name': 'FIKTIF & <é>\x00', 'source_file': '=1+1.jpg'})
    writer.count = 1048575
    with pytest.raises(ValueError, match='EXCEL_ROW_LIMIT_EXCEEDED'):
        writer.append({})
    writer.count = 1
    path = writer.finalize()
    rows, _ = read_rows(path)
    assert rows[1]['I'] == 'FIKTIF & <é>'


def test_excel_has_one_identity_column_for_every_document_type(tmp_path):
    writer = JSONExportWriter(tmp_path)
    cases = [
        ('ktp', {'nik':'0000000000000001','no_sim':'001234567890'}, '0000000000000001'),
        ('sim', {'nik':'0000000000000002','no_sim':'001234567891'}, '001234567891'),
        ('sim_au_nsw', {'no_sim':'1234AB'}, '1234AB'),
        ('sim_au_vic', {'no_sim':'000001234'}, '000001234'),
        ('paspor', {'nik':'B 0000001'}, 'B 0000001'),
        ('ktp_sg', {'nik':'S0000001A'}, 'S0000001A'),
        ('identity_hk', {'nik':'A000001(2)'}, 'A000001(2)'),
        ('sim', {'nik':'0000000000000003'}, None),
        ('kartu_nama', {'nik':'0000000000000004','no_sim':'001234567890'}, None),
    ]
    for index,(kind,data,_) in enumerate(cases):
        writer.write(BatchResult(index,f'doc_{index}',1,'COMPLETED','READY',
            source_file=f'sample_{index:03d}.jpg',relative_path=f'sample_{index:03d}.jpg',
            structured={'document_type':kind,'validation_status':'READY',
                'data':{**data,'nama_lengkap':'ORANG FIKTIF'}}))
    writer.close()
    paths,count = export_run_excel(tmp_path,expected_records=len(cases))
    actual = {}
    for path in paths.values():
        rows,sheet = read_rows(path)
        headings = rows[0]
        assert list(headings.values()).count('No Identitas') == 1
        assert 'NIK' not in headings.values() and 'No. SIM' not in headings.values()
        identity_column = next(column for column,label in headings.items() if label=='No Identitas')
        source_column = next(column for column,label in headings.items() if label=='Nama File')
        for row in rows[1:]:
            actual[row[source_column]] = row.get(identity_column)
    assert count == len(cases)
    assert actual == {f'sample_{index:03d}.jpg': expected for index,(_,_,expected) in enumerate(cases)}
    # JSON continues to expose both source fields for compatibility.
    saved = json.loads(writer.results.finalize().read_text())
    assert saved[0]['nik']=='0000000000000001' and saved[0]['no_sim']=='001234567890'
    assert saved[1]['nik']=='0000000000000002' and saved[1]['no_sim']=='001234567891'
    writer.failed.finalize()
