"""Name prefixes determine the final Tipe column across saved exports."""
import json

import pytest

from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.exporters.excel import export_run_excel, XML_NS
from ktp_extractor.models.batch_result import BatchResult
from test_excel_export import read_rows


@pytest.mark.parametrize('name,expected', [
    ('PT CONTOH', 'BUSINESS'), ('PT. CONTOH', 'BUSINESS'),
    ('pt.contoh', 'BUSINESS'), ('  cv Contoh  ', 'BUSINESS'),
    ('CV. CONTOH', 'BUSINESS'), ('CV.CONTOH', 'BUSINESS'),
    ('BUDI CONTOH', 'INDIVIDUAL'), ('BUDI PT CONTOH', 'INDIVIDUAL'),
    ('PTON CONTOH', 'INDIVIDUAL'), ('CVANDRA CONTOH', 'INDIVIDUAL'),
    (None, 'INDIVIDUAL'),
])
def test_type_is_derived_from_name_prefix(name, expected):
    row, _ = GMVOutputMapper().map({'document_type': 'kartu_nama',
        'validation_status': 'READY', 'data': {'nama_lengkap': name}}, 'fictional.jpg')
    assert row['type'] == expected
    assert list(row)[-1] == 'type'


def test_final_tipe_column_in_ready_review_and_failed_workbooks(tmp_path):
    writer = JSONExportWriter(tmp_path)
    for index, (status, name) in enumerate([
            ('READY', 'PT. CONTOH'), ('NEEDS_REVIEW', 'CV CONTOH'), ('FAILED', 'BUDI CONTOH')]):
        writer.write(BatchResult(index, f'doc_{index}', 1,
            'FAILED' if status == 'FAILED' else 'COMPLETED', status,
            source_file=f'fictional_{index}.jpg', relative_path=f'fictional_{index}.jpg',
            structured={'document_type': 'kartu_nama', 'validation_status': status,
                        'data': {'nama_lengkap': name}}))
    writer.close()
    writer.results.finalize(); writer.failed.finalize()
    records = json.loads((tmp_path / 'results.json').read_text())
    assert [row['type'] for row in records] == ['BUSINESS', 'BUSINESS']
    assert all(list(row)[-1] == 'type' for row in records)
    failed = json.loads((tmp_path / 'failed.json').read_text())
    assert failed[0]['type'] == 'INDIVIDUAL'
    paths, _ = export_run_excel(tmp_path)
    for category, expected in [('ready', 'BUSINESS'), ('review', 'BUSINESS'), ('failed', 'INDIVIDUAL')]:
        rows, sheet = read_rows(paths[category])
        assert list(rows[0])[-1] == 'AG'
        assert rows[0]['AG'] == 'Tipe'
        assert rows[1]['AG'] == expected
        assert sheet.find(f'{{{XML_NS}}}autoFilter').attrib['ref'] == 'A1:AG2'
