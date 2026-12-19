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
