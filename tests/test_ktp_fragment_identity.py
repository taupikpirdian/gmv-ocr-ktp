import pytest
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from test_passport_layouts import line


def document(label='эта', *, tall=False, name='ORANG FIKTIF', birth=True):
    lines = [line('PROVINSI DKI JAKARTA', 260, 50, 300),
        line('JAKARTA UTARA', 300, 80, 200),
        line('IK', 80, 110, 40), line(': 0000000101900001', 190, 110, 330, height=30)]
    if label:
        lines.append(line('Tampal/Tg Lahir' if tall else label, 80, 155, 140,
                          confidence=.3, height=45 if tall else 18))
    lines.append(line(': ' + name, 235, 160, 180, confidence=.97, height=18))
    if birth:
        lines.append(line(': JAKARTA, 01-01-1990', 235, 182, 220, height=18))
    lines += [line('Alamat: JL FIKTIF', 80, 230, 330),
        line('Kel/Desa: FIKTIF', 80, 270, 330),
        line('Kecamatan: FIKTIF', 80, 310, 330),
        line('Agama: ISLAM', 80, 350, 330)]
    return OCRResult('mock','fictional','sample_001',success=True,lines=lines)


@pytest.mark.parametrize('label,tall', [('эта',False), ('',False), ('Tampal/Tg Lahir',True)])
def test_name_is_read_from_value_fragments_between_nik_and_birth(label,tall):
    ocr=document(label,tall=tall)
    result=KTPParser().parse(ocr)
    assert result.data.nama_lengkap == 'ORANG FIKTIF'
    assert result.data.tanggal_lahir.isoformat() == '1990-01-01'
    assert result.data.tempat_lahir == 'JAKARTA'
    assert result.field_confidence['nama_lengkap'] == .97
    assert KTPValidator().validate(result).validation_status == 'READY'


@pytest.mark.parametrize('name', ['JL FIKTIF', 'LAKI-LAKI', 'ISLAM', 'KARYAWAN SWASTA'])
def test_other_identity_values_are_not_recovered_as_names(name):
    assert KTPParser().parse(document(name=name)).data.nama_lengkap is None


def test_no_fragment_name_recovery_without_observed_birth_date():
    assert KTPParser().parse(document(birth=False)).data.nama_lengkap is None


def damaged_header(*, clipped=False, number='0000004101900001', name='ORANG FIKTIF', birth=True):
    lines = [line('PROVINSI DKI JAKARTA', 300, 50, 550, height=60),
             line('JAKARTA BARAT', 400, 110, 400, height=60),
             line(': ' + number, 170 if clipped else 410, 200, 690, height=60),
             line(': ' + name, 240 if clipped else 500, 290, 330, confidence=.96, height=45)]
    if not clipped:
        # A tall, unreadable observation replaces several printed label rows.
        lines.append(line('culh', 180, 180, 230, confidence=.25, height=270))
    if birth:
        lines.append(line('at/Tgl Lahir : KOTA FIKTIF, 01-01-1990' if clipped else
                          ': KOTA FIKTIF, 01-01-1990',
                          20 if clipped else 500, 340, 680 if clipped else 350, height=45))
    lines += [line('Gol. Darah', 800, 400, 150),
              line(': PEREMPUAN', 240 if clipped else 500, 395, 260, height=40),
              line('Agama: ISLAM', 20, 550, 500),
              line('Pekerjaan: WIRASWASTA', 20, 600, 550)]
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=lines)


@pytest.mark.parametrize('clipped', [False, True])
def test_missing_nik_and_name_labels_use_header_values_and_neighbouring_birth(clipped):
    import random
    ocr = damaged_header(clipped=clipped)
    random.Random(35).shuffle(ocr.lines)
    result = KTPParser().parse(ocr)
    assert result.document_type == 'ktp'
    assert result.data.nik == '0000004101900001'
    assert result.data.nama_lengkap == 'ORANG FIKTIF'
    assert result.data.tempat_lahir == 'KOTA FIKTIF'
    assert result.field_confidence['nama_lengkap'] == .96
    assert {ocr.lines[i].text for i in result.field_sources['nik']} >= {': 0000004101900001'}
    assert KTPValidator().validate(result).validation_status == 'READY'


@pytest.mark.parametrize('number', ['000000410190001', '00000041019000011', 'O000004101900001'])
def test_header_recovery_does_not_repair_incomplete_or_lettered_numbers(number):
    result = KTPParser().parse(damaged_header(number=number))
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status != 'READY'


@pytest.mark.parametrize('name', ['JL FIKTIF', 'PEREMPUAN', 'WIRASWASTA'])
def test_header_recovery_does_not_use_other_fields_as_name(name):
    result = KTPParser().parse(damaged_header(name=name))
    assert result.data.nama_lengkap is None
    assert KTPValidator().validate(result).validation_status != 'READY'


def test_header_recovery_requires_neighbouring_birth_evidence():
    result = KTPParser().parse(damaged_header(birth=False))
    assert result.data.nama_lengkap is None


def test_header_recovery_keeps_multiple_numbers_in_review():
    ocr = damaged_header()
    ocr.lines.append(line(': 0000004101900002', 410, 210, 690, height=60))
    result = KTPParser().parse(ocr)
    assert result.data.nik is None
    assert set(result.field_candidates['nik']) == {'0000004101900001', '0000004101900002'}
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


@pytest.mark.parametrize('change', ['no_header', 'no_boxes', 'wrong_column', 'name_label_only'])
def test_unlabelled_header_recovery_requires_complete_spatial_identity_evidence(change):
    ocr = damaged_header()
    if change == 'no_header':
        ocr.lines[0].text = 'UNREADABLE'
    elif change == 'no_boxes':
        for observation in ocr.lines:
            observation.bounding_box = []
    elif change == 'wrong_column':
        ocr.lines[3] = line(': ORANG FIKTIF', 1150, 290, 330, height=45)
    else:
        ocr.lines[3].text = 'Nama'
    result = KTPParser().parse(ocr)
    assert KTPValidator().validate(result).validation_status != 'READY'
