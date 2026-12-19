"""Streaming XLSX export using standard-library OOXML, without loading OCR again."""
import csv
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from ktp_extractor.models.batch_result import BatchResult
from .mapper import map_batch_result, FIELD_MAPPING


COLUMNS = (
    ('source_file', 'Nama File'), ('relative_path', 'Lokasi File'),
    ('phone_number', 'No HP Nasabah'), ('status', 'Status'),
    ('description', 'Keterangan'), ('error_code', 'Kode Error'),
    ('document_type', 'Jenis Dokumen'), ('identity_number', 'No Identitas'), ('name', 'Nama Nasabah'),
    ('birthplace', 'Tempat Lahir'), ('birthdate', 'Tanggal Lahir'),
    ('gender', 'Jenis Kelamin'), ('blood_type', 'Golongan Darah'),
    ('address', 'Alamat'), ('rt', 'RT'), ('rw', 'RW'), ('village', 'Kelurahan/Desa'),
    ('district', 'Kecamatan'), ('city', 'Kabupaten/Kota'), ('province', 'Provinsi'),
    ('religion', 'Agama'), ('marital_status', 'Status Perkawinan'),
    ('occupation', 'Pekerjaan'), ('citizenship', 'Kewarganegaraan'),
    ('citizenship_source', 'Sumber Kewarganegaraan'),
    ('nationality_code', 'Kode Negara'), ('valid_until', 'Berlaku Hingga'),
    ('is_lifetime', 'Seumur Hidup'), ('issued_in', 'Tempat Penerbitan'),
    ('issued_at', 'Tanggal Penerbitan'), ('document_id', 'ID Dokumen'),
    ('type', 'Tipe'),
)
STATUS_DESCRIPTIONS = {
    'READY': 'Berhasil diekstrak; lolos pemeriksaan otomatis.',
    'NEEDS_REVIEW': 'Hasil scan perlu diperiksa kembali.',
    'FAILED': 'Scan gagal.',
    'UNSUPPORTED': 'Jenis dokumen belum didukung.',
    'CANCELLED': 'Pemrosesan dibatalkan; file belum selesai diproses.',
}
ERROR_DESCRIPTIONS = {
    'CORRUPT_IMAGE': 'Gambar rusak atau tidak dapat dibaca.',
    'IMAGE_READ_ERROR': 'Gambar tidak dapat dibaca.',
    'EMPTY_OCR_RESULT': 'Tidak ada teks yang dapat dibaca.',
    'OCR_ERROR': 'Pengenalan teks gagal.',
    'PARSER_ERROR': 'Penguraian data dokumen gagal.',
    'VALIDATION_ERROR': 'Validasi data gagal.',
    'DOCUMENT_TYPE_UNKNOWN': 'Jenis dokumen tidak dapat dipastikan.',
    'TASK_TIMEOUT': 'Waktu pemrosesan habis.',
}
XML_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
INVALID_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')


def description(result: BatchResult, row: dict, issues: list[dict]) -> str:
    parts = [STATUS_DESCRIPTIONS[row['status']]]
    if row['error_code']:
        parts.append(ERROR_DESCRIPTIONS.get(row['error_code'], row['error_code']))
    payload = result.structured or {}
    if row.get('citizenship_source') == 'USER_DEFAULT':
        parts.append('Kewarganegaraan memakai fallback WNI sesuai permintaan pengguna; nilai OCR asli tetap tersimpan.')
    if payload.get('field_omissions'):
        labels=dict(COLUMNS)
        labels.update(nik='No Identitas', no_sim='No Identitas')
        names=[labels[FIELD_MAPPING[name]] for name in payload['field_omissions'] if name in FIELD_MAPPING]
        parts.append('Kolom dikosongkan sesuai aturan pengguna: '+', '.join(names)+'.')
    if payload.get('field_fallbacks',{}).get('berlaku_hingga') and row.get('document_type') == 'KTP':
        parts.append('Masa berlaku KTP ditetapkan SEUMUR HIDUP sesuai aturan pengguna.')
    if payload.get('field_fallbacks',{}).get('berlaku_hingga') and row.get('document_type') == 'SIM':
        parts.append('Masa berlaku SIM memakai fallback 2 tahun dari tanggal pemrosesan: '+str(row.get('valid_until'))+'.')
    reasons = list(payload.get('review_reasons', []))
    for issue in [*payload.get('validation_issues', []), *payload.get('warnings', []), *issues]:
        if issue.get('code'):
            reasons.append(issue['code'] + (f" ({issue['field']})" if issue.get('field') else ''))
    if reasons:
        parts.append('Catatan validasi: ' + '; '.join(dict.fromkeys(reasons)) + '.')
    if row['phone_number'] is None:
        parts.append('Nomor HP tidak ditemukan atau ambigu pada nama file.')
    return ' '.join(parts)


def column_name(index: int) -> str:
    name = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


class ExcelWriter:
    """One text-only worksheet: IDs/phones retain zeroes and cannot become formulas."""
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists() or path.is_symlink():
            raise FileExistsError('OUTPUT_EXISTS')
        self.temporary = path.with_name('.' + path.name + '.' + uuid4().hex + '.tmp')
        fd = os.open(self.temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self.stream = os.fdopen(fd, 'wb')
        self.archive = ZipFile(self.stream, 'w', compression=ZIP_DEFLATED)
        self.archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>')
        self.archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
        self.archive.writestr('xl/workbook.xml',
            f'<workbook xmlns="{XML_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Hasil Scan" sheetId="1" r:id="rId1"/></sheets></workbook>')
        self.archive.writestr('xl/_rels/workbook.xml.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>')
        self.sheet = self.archive.open('xl/worksheets/sheet1.xml', 'w', force_zip64=True)
        self.sheet.write((f'<worksheet xmlns="{XML_NS}"><sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews><cols>'
            '<col min="1" max="4" width="23" customWidth="1"/>'
            '<col min="5" max="5" width="80" customWidth="1"/>'
            f'<col min="6" max="{len(COLUMNS)}" width="23" customWidth="1"/>'
            '</cols><sheetData>').encode())
        self.count = 0
        self.append(dict(COLUMNS), header=True)

    def append(self, row: dict, header: bool = False) -> None:
        number = 1 if header else self.count + 2
        if number > 1048576:
            raise ValueError('EXCEL_ROW_LIMIT_EXCEEDED')
        cells = []
        for index, (key, _) in enumerate(COLUMNS, 1):
            value = row.get(key)
            if key == 'identity_number' and not header:
                value = row.get('no_sim' if row.get('document_type') == 'SIM' else 'nik')
            if key == 'valid_until' and row.get('is_lifetime') is True:
                value = 'SEUMUR HIDUP'
            if value is None:
                continue
            if isinstance(value, bool):
                value = 'YA' if value else 'TIDAK'
            value = escape(INVALID_XML.sub('', str(value))[:32767])
            cells.append(f'<c r="{column_name(index)}{number}" t="inlineStr"><is><t xml:space="preserve">{value}</t></is></c>')
        self.sheet.write((f'<row r="{number}">' + ''.join(cells) + '</row>').encode('utf-8'))
        if not header:
            self.count += 1

    def finalize(self) -> Path:
        self.sheet.write((f'</sheetData><autoFilter ref="A1:{column_name(len(COLUMNS))}{self.count + 1}"/></worksheet>').encode())
        self.sheet.close()
        self.archive.close()
        self.stream.flush();os.fsync(self.stream.fileno());self.stream.close()
        if self.path.exists() or self.path.is_symlink():
            raise FileExistsError('OUTPUT_EXISTS')
        os.rename(self.temporary, self.path)
        return self.path

    def abort(self) -> None:
        try:
            self.sheet.close();self.archive.close()
        finally:
            self.stream.close()
            self.temporary.unlink(missing_ok=True)


def export_run_excel(directory: Path, partial: bool = False,
                     expected_records: int | None = None,
                     input_path: str | Path | None = None) -> tuple[dict[str, Path], int]:
    """Stream each mapped disposition into its own workbook, checking the audit join."""
    suffix = '.partial.xlsx' if partial else '.xlsx'
    paths = {category: directory / (category + '_result' + suffix)
             for category in ('ready', 'review', 'failed')}
    if any(path.exists() or path.is_symlink() for path in paths.values()):
        raise FileExistsError('OUTPUT_EXISTS')
    if input_path is None and (directory / 'summary.json').is_file():
        input_path = json.loads((directory / 'summary.json').read_text()).get('input_path')
    identity_root = Path('identities')
    if input_path:
        identity_root /= Path(input_path).name
    with (directory / 'manifest.csv').open(encoding='utf-8', newline='') as manifest, \
         (directory / 'technical_results.jsonl').open(encoding='utf-8') as technical:
        writers = {}
        published = []
        try:
            for category, path in paths.items():
                writers[category] = ExcelWriter(path)
            for context, line in zip_longest(csv.DictReader(manifest), technical):
                if context is None or line is None:
                    raise ValueError('EXPORT_RECORD_COUNT_MISMATCH')
                data = json.loads(line)
                if data['document_id'] != context['document_id']:
                    raise ValueError('EXPORT_DOCUMENT_MISMATCH')
                result = BatchResult(data['sequence'], data['document_id'], data['attempt'],
                    data['job_status'], data['validation_status'], error_code=data.get('error_code'),
                    structured=data.get('result'), source_file=context['source_file'],
                    relative_path=context['relative_path'])
                row, issues = map_batch_result(result)
                category = 'ready' if row['status'] == 'READY' else 'review' if row['status'] == 'NEEDS_REVIEW' else 'failed'
                writers[category].append({**row, 'relative_path': (identity_root / result.relative_path).as_posix(),
                    'document_id': result.document_id, 'description': description(result, row, issues)})
            count = sum(writer.count for writer in writers.values())
            if expected_records is not None and count != expected_records:
                raise ValueError('EXPORT_RECORD_COUNT_MISMATCH')
            for writer in writers.values():
                published.append(writer.finalize())
            return paths, count
        except BaseException:
            for writer in writers.values():
                if not writer.stream.closed:
                    writer.abort()
                else:
                    writer.temporary.unlink(missing_ok=True)
            for path in published:
                path.unlink()
            raise
