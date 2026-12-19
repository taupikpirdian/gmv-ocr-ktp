import json
from pathlib import Path

import pytest

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator


@pytest.mark.parametrize('label', ['NIR','NIX','VIK','NI','IK','MIK'])
def test_ktp_damaged_nik_label_in_identity_header(label):
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    next(row for row in payload['lines'] if row['text'].startswith('NIK'))['text']=label+' : 0000000000000000'
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nik=='0000000000000000'


def test_ktp_mik_label_with_joined_provinsi_dki_header():
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    next(row for row in payload['lines'] if row['text'].startswith('PROVINSI'))['text']='PROVINSIDKI JAKARTA'
    next(row for row in payload['lines'] if row['text'].startswith('KOTA'))['text']='JAKARTA UTARA'
    next(row for row in payload['lines'] if row['text'].startswith('NIK'))['text']='MIK : 0000000000000000'
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nik=='0000000000000000'
    assert result.extraction.data.provinsi=='DKI JAKARTA'


@pytest.mark.parametrize('label', ['Namo','Nare','N uma','ma'])
def test_ktp_damaged_name_label_between_identifier_and_birth(label):
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    next(row for row in payload['lines'] if row['text'].startswith('Nama'))['text']=label+' : BUDI FIKTIF'
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'


@pytest.mark.parametrize('number', ['* 0000000000000000','0000000000000000.', '00.0000.000000.0000'])
def test_numeric_identifier_punctuation_preserves_all_digits(number):
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    next(row for row in payload['lines'] if row['text'].startswith('NIK'))['text']='NIK : '+number
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nik=='0000000000000000'


def test_numbered_sim_layout_extracts_identifier_and_name():
    lines=['INDONESIA DRIVING LICENSE','SURAT IZIN MENGEMUDI C','0012-3456-789012',
           '1. BUDI FIKTIF','2. BANDUNG, 01-01-1990','3. O - PRIA',
           '4. JL CONTOH NO 1','RT.01/02 KEL CONTOH','KOTA BANDUNG',
           '5. KARYAWAN SWASTA','6. METROJAYA','01-01-2030']
    extraction=KTPParser().parse(OCRResult('mock','none','sample_001',success=True,
        lines=[OCRLine(text,1.,[]) for text in lines]))
    result=KTPValidator().validate(extraction)
    assert result.validation_status=='READY'
    assert extraction.data.no_sim=='00123456789012'
    assert extraction.data.nama_lengkap=='BUDI FIKTIF'
    assert extraction.data.tanggal_lahir.isoformat()=='1990-01-01'


def test_legacy_sim_label_slash_and_number_trailing_period():
    extraction=KTPParser().parse(OCRResult('mock','none','sample_001',success=True,lines=[
        OCRLine(text,1.,[]) for text in ['SURAT IZIN MENGEMUDI','Nama: BUDI FIKTIF',
            'No. S/M: 001234567890.','Berlaku s/d: 01-01-2030']]))
    assert KTPValidator().validate(extraction).validation_status=='READY'
    assert extraction.data.no_sim=='001234567890'


def test_ktp_values_without_labels_are_mapped_from_identity_rows():
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    identifier=next(row for row in payload['lines'] if row['text'].startswith('NIK'))
    identifier['text']='0000000000000000'
    identifier['bounding_box']=[[330,115],[950,115],[950,139],[330,139]]
    name=next(row for row in payload['lines'] if row['text'].startswith('Nama'))
    name['text']='BUDI FIKTIF'
    name['bounding_box']=[[330,155],[950,155],[950,179],[330,179]]
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nik=='0000000000000000'
    assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'


def test_readable_identity_values_do_not_require_high_confidence(validation_extraction):
    validation_extraction.field_confidence['nik']=.3
    validation_extraction.field_confidence['nama_lengkap']=None
    result=KTPValidator().validate(validation_extraction)
    assert result.validation_status=='READY'
    assert result.field_results['nik'].ocr_confidence==.3
    assert result.field_results['nama_lengkap'].ocr_confidence is None
    assert not result.review_reasons


def test_unlabelled_name_uses_other_supported_ktp_fields_as_context():
    payload=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    payload['lines']=[row for row in payload['lines'] if row['text'].startswith(
        ('PROVINSI','KOTA','NIK','Nama','Tempat','Alamat','Kel/Desa','Agama'))]
    name=next(row for row in payload['lines'] if row['text'].startswith('Nama'))
    name['text']='BUDI FIKTIF'
    name['bounding_box']=[[330,155],[950,155],[950,179],[330,179]]
    result=KTPValidator().validate(KTPParser().parse(OCRResult.from_dict(payload)))
    assert result.validation_status=='READY'
    assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'


def test_narna_label_with_damaged_province_keeps_separate_name_value():
    from test_passport_layouts import line
    ocr = OCRResult('mock', 'fictional', 'sample_001', success=True, lines=[
        line('INSI UNI FICTION', 290, 20, 200),
        line('KOTA FIKTIF', 260, 50, 200),
        line('NIK', 20, 80, 60), line(': 0000000101900001', 150, 80, 330),
        line('Narna', 20, 120, 60, confidence=.3),
        line(': ORANG FIKTIF', 180, 120, 240, confidence=.97),
        line('Jenis kelamin: LAKI-LAKI', 20, 170, 350),
        line('Alamat: JL FIKTIF', 20, 210, 400),
        line('Agama: ISLAM', 20, 250, 300),
        line('Kewarganegaraan: WNI', 20, 290, 350),
    ])
    extraction = KTPParser().parse(ocr)
    assert extraction.data.nama_lengkap == 'ORANG FIKTIF'
    assert extraction.field_confidence['nama_lengkap'] == .97
    assert KTPValidator().validate(extraction).validation_status == 'READY'
