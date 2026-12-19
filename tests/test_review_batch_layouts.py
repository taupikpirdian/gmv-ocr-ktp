"""Fictional observations matching failure patterns in the review batch."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from test_passport_layouts import line


def parse(lines):
    return KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock', 'fictional', 'sample_001', success=True, lines=lines))


@pytest.mark.parametrize('number_label,name_label', [
    ('Passport No. / 36A4 ef°j', 'Name /A:'),
    ('DOCUMENT Nol', 'Full Name'),
    ('Passport No.', 'NAMA LENGKAR / FULL NAME'),
    ('Passport No.', '# & Name'),
])
def test_translated_passport_labels_do_not_become_identity_values(number_label,name_label):
    result = parse([line('PASSPORT', 50, 50, 150),
        line(number_label, 700, 120, 240), line('A00000001', 700, 150, 200),
        line(name_label, 300, 210, 250), line('ORANG FIKTIF', 300, 240, 300)])
    assert result.data.nik == 'A00000001'
    assert result.data.nama_lengkap == 'ORANG FIKTIF'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_french_ocr_name_translation_and_parenthesized_footnotes():
    result = parse([line('PASSPORT', 50, 50, 150),
        line('Passport No: A00000001', 700, 120, 250),
        line('Nom /Surname (P)', 300, 200, 250), line('FAMILLE FICTIVE', 300, 230, 300),
        line('Prénoms /Given nomes (4)', 300, 280, 280), line('PRENOM FICTIF', 300, 310, 300)])
    assert result.data.nama_lengkap == 'PRENOM FICTIF FAMILLE FICTIVE'


def test_hong_kong_names_take_printed_latin_rendition_after_language_separator():
    result = parse([line('PASSPORT', 50, 50, 150),
        line('Passport No: A00000001', 700, 120, 250),
        line('SURNAME', 300, 200, 250), line('I / FAMILLE', 300, 230, 300),
        line('GIVEN NAMES', 300, 280, 280), line('JI / PRENOM FICTIF', 300, 310, 300)])
    assert result.data.nama_lengkap == 'PRENOM FICTIF FAMILLE'


def test_split_full_name_header_uses_first_fragment_as_column_anchor():
    result = parse([line('PASSPORT', 50, 50, 150),
        line('NO. PASPOR / PA', 900, 100, 110, height=12), line('NO', 1060, 100, 25, height=12),
        line('B 0000001', 900, 130, 180, height=37),
        line('NAMA LEI', 470, 200, 65, height=12),
        line('AR / FULL NAME', 560, 200, 110, height=12),
        line('ORANG FIKTIF', 488, 240, 250, height=26)])
    assert result.data.nik == 'B 0000001'
    assert result.data.nama_lengkap == 'ORANG FIKTIF'


@pytest.mark.parametrize('label,number', [
    ('NIK', '÷ 0000000101900001'), ('NIK', '# 0000000101900001'),
    ('NIK/NIS', '00.00.00/010190/0001')])
def test_ktp_number_removes_boundary_noise_and_printed_group_separators(label,number):
    result = parse([line('PROVINSI DKI JAKARTA', 200, 30, 500),
        line(label, 30, 110, 130), line(number, 250, 110, 400),
        line('Nama: ORANG FIKTIF', 30, 170, 600), line('Agama: ISLAM', 30, 240, 600)])
    assert result.data.nik == '0000000101900001'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_ktp_number_does_not_absorb_tall_observation_in_distant_column():
    result = parse([line('PROVINSI DKI JAKARTA', 200, 30, 500),
        line('NIK', 30, 110, 130), line(': 0000000101900001', 250, 110, 400),
        line('199,650,000.00', 1100, 40, 80, height=300),
        line('Nama: ORANG FIKTIF', 30, 200, 600), line('Agama: ISLAM', 30, 260, 600)])
    assert result.data.nik == '0000000101900001'


def test_overlapping_header_does_not_replace_number_with_city_and_name_is_recovered():
    result = parse([line('PROVINSI DKI JAKARTA', 500, 30, 550, height=70),
        line('NIK', 80, 140, 100, height=70),
        line('JAKARTA BARAT', 600, 100, 450, height=85),
        line(': 0000004101900001', 300, 160, 700, height=100),
        line(': ORANG FIKTIF', 400, 240, 400, height=60),
        line('KOTA FIKTIF, 01-01-1990', 400, 285, 500, height=60),
        line('Alamat: JL FIKTIF', 80, 380, 500), line('Agama: ISLAM', 80, 430, 500)])
    assert result.data.nik == '0000004101900001'
    assert result.data.nama_lengkap == 'ORANG FIKTIF'


def test_overlapping_birth_and_name_values_are_still_distinct_observations():
    result = parse([line('PROVINSI DKI JAKARTA', 250, 30, 400),
        line('NIK: 0000000101900001', 30, 100, 600),
        line('Hano', 30, 160, 60, height=30), line(': ORANG FIKTIF', 250, 158, 300, height=25),
        line(': KOTA FIKTIF, 01-01-1990', 250, 178, 350, height=25),
        line('Alamat: JL FIKTIF', 30, 240, 600), line('Agama: ISLAM', 30, 280, 600)])
    assert result.data.nama_lengkap == 'ORANG FIKTIF'


def test_empty_month_separator_noise_does_not_override_bilingual_agreement():
    from ktp_extractor.parsers.passport_dates import parse_passport_date
    assert parse_passport_date('24 4//APR 2027') == '2027-04-24'
    assert parse_passport_date('24 5//APR 2027') is None
