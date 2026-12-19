"""Fictional passports reproduce multi-column layouts without storing real IDs."""
import random

import pytest

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator


def line(text, x, y, width, confidence=.98, height=20):
    return OCRLine(text, confidence, [[x, y], [x + width, y],
                                     [x + width, y + height], [x, y + height]])


def parse(lines):
    random.Random(12).shuffle(lines)
    ocr = OCRResult('mock', 'fictional', 'sample_001', success=True, lines=lines)
    return ocr, KTPParser().parse(ocr)


def test_passport_number_in_middle_column_and_separate_surname():
    ocr, result = parse([
        line('PASSPORT', 80, 80, 100),
        line('REPUBLIC OF FICTION', 350, 110, 350),
        line('11111111', 70, 200, 230),
        line('Passport No: X00000001', 340, 200, 250),
        line('FOREIGN TEXT', 720, 200, 240),
        line('Surname: FAMILY FIKTIF', 340, 260, 300),
        line('Name: GIVEN FIKTIF', 340, 320, 300),
        line("Father\'s Name: OTHER FIKTIF", 340, 380, 350),
    ])
    assert result.document_type == 'paspor'
    assert result.data.nik == 'X00000001'
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'
    assert KTPValidator().validate(result).validation_status == 'READY'
    assert [ocr.lines[i].text for i in result.field_sources['nik']] == ['Passport No: X00000001']
    assert set(ocr.lines[i].text for i in result.field_sources['nama_lengkap']) == {
        'Name: GIVEN FIKTIF', 'Surname: FAMILY FIKTIF'}


def test_passport_label_and_value_below_in_same_column():
    ocr, result = parse([
        line('MALAYSIA', 50, 90, 200),
        line('Pasport /', 310, 130, 80),
        line('Passport', 310, 155, 80),
        line('Jenis / Type', 400, 155, 90),
        line('Kod Negara / Country Code', 520, 155, 180),
        line('No. Pasport / Passport No.', 750, 155, 180, confidence=.50),
        line('P', 440, 180, 16), line('MYS', 575, 180, 50),
        line('A00000002', 770, 180, 130, confidence=.97),
        line('Nama / Name', 310, 230, 110),
        line('NAMA LENGKAP FIKTIF', 310, 255, 300),
        line('No. Pengenalan / Identity No.', 640, 290, 280),
        line('000000000000', 640, 315, 180),
    ])
    assert result.document_type == 'paspor'
    assert result.data.nik == 'A00000002'
    assert result.data.nama_lengkap == 'NAMA LENGKAP FIKTIF'
    assert result.field_confidence['nik'] == .97
    assert set(ocr.lines[i].text for i in result.field_sources['nik']) == {
        'No. Pasport / Passport No.', 'A00000002'}
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_missing_passport_number_does_not_take_type_or_country_code():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Type', 400, 150, 90), line('Country Code', 520, 150, 180),
        line('Passport No.', 750, 150, 180),
        line('P', 440, 180, 16), line('MYS', 575, 180, 50),
        line('Nama: NAMA FIKTIF', 310, 250, 300),
    ])
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_conflicting_numbers_in_separate_columns_are_not_silently_chosen():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Passport No: A00000001', 100, 150, 250),
        line('Passport No: B00000002', 600, 150, 250),
        line('Name: NAMA FIKTIF', 100, 220, 300),
    ])
    assert result.data.nik is None
    assert set(result.field_candidates['nik']) == {'A00000001', 'B00000002'}
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


@pytest.mark.parametrize('surname', ['Surname', 'Family name'])
def test_split_name_and_surname_values_preserve_all_value_sources(surname):
    ocr, result = parse([
        line('PASSPORT', 50, 40, 150),
        line('Passport No: A00000001', 300, 100, 250),
        line(surname + ':', 300, 160, 130, confidence=.50),
        line('FAMILY FIKTIF', 300, 190, 250, confidence=.94),
        line('Given names:', 300, 250, 130, confidence=.40),
        line('GIVEN FIKTIF', 300, 280, 250, confidence=.96),
    ])
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'
    assert result.field_confidence['nama_lengkap'] == .94
    assert len(result.field_sources['nama_lengkap']) == 4


def test_unlabelled_ids_and_mrz_do_not_compete_with_explicit_number():
    _, result = parse([
        line('PASSPORT', 50, 40, 150),
        line('Passport No: A00000001', 300, 100, 250),
        line('Name: NAMA FIKTIF', 300, 180, 250),
        line('0000000000000000', 300, 240, 250),
        line('B00000002<FICTION<<<<<<<<<<<<', 50, 500, 800),
    ])
    assert result.data.nik == 'A00000001'
    assert not result.field_candidates.get('nik')


def test_passport_title_in_middle_of_reconstructed_header_row():
    _, result = parse([
        line('REPUBLIC OF FICTION', 50, 50, 300), line('PASPORT', 600, 50, 160),
        line('11111111', 50, 130, 200), line('Passport No: A00000001', 400, 130, 300),
        line('Name: NAMA FIKTIF', 400, 210, 300),
    ])
    assert result.document_type == 'paspor'
    assert result.data.nik == 'A00000001'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_multilingual_labels_and_numbered_name_parts():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('documentnummer / document no. / no. du document', 700, 120, 400),
        line('A00000001', 700, 150, 160),
        line('3 naam / surname / nom', 300, 210, 300),
        line('FAMILY FIKTIF', 300, 240, 250),
        line('4 voornamen / given names / prénoms', 300, 300, 400),
        line('GIVEN FIKTIF', 300, 330, 250),
    ])
    assert result.data.nik == 'A00000001'
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_english_name_label_after_foreign_script():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('护照号码 / Passport No.', 700, 120, 300),
        line('A00000001', 700, 150, 160),
        line('姓名 / Name', 300, 210, 160),
        line('FAMILY, GIVEN FIKTIF', 300, 240, 300),
    ])
    assert result.data.nik == 'A00000001'
    assert result.data.nama_lengkap == 'FAMILY, GIVEN FIKTIF'


def test_dot_separated_labels_do_not_become_name_values():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Passaporto N. Passport No. Passeport N°', 700, 120, 400),
        line('A00000001', 700, 150, 160),
        line('Cognome. Surname. Nom. (1)', 300, 210, 300),
        line('FAMILY FIKTIF', 300, 240, 250),
        line('Nome. Given Names. Prénoms. (2)', 300, 300, 400),
        line('GIVEN FIKTIF', 300, 330, 250),
    ])
    assert result.data.nik == 'A00000001'
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'


@pytest.mark.parametrize('suffix', ['/ Passp', '/ Passport', '/ Passport N'])
def test_truncated_translation_does_not_become_passport_number(suffix):
    ocr, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('No. Pasport ' + suffix, 750, 110, 180, confidence=.40),
        line('A00000001', 770, 140, 160, confidence=.96),
        line('Nama: NAMA FIKTIF', 300, 220, 300),
    ])
    assert result.data.nik == 'A00000001'
    assert result.field_confidence['nik'] == .96
    assert KTPValidator().validate(result).validation_status == 'READY'


@pytest.mark.parametrize('combined_values', [False, True])
def test_merged_type_country_passport_header_uses_passport_column(combined_values):
    values = ([line('PA SGP A00000001', 300, 180, 300)] if combined_values else
              [line('PA', 300, 180, 30), line('SGP', 355, 180, 50), line('A00000001', 480, 180, 150)])
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Type Country Code Passport No', 300, 150, 280),
        *values,
        line('Name: NAMA FIKTIF', 300, 250, 300),
        line('National ID No', 300, 350, 140),
        line('S0000000A', 300, 380, 150),
    ])
    assert result.data.nik == 'A00000001'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_merged_header_with_two_possible_numbers_stays_in_review():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Type Country Code Passport No', 300, 150, 280),
        line('PA SGP A00000001 B00000002', 300, 180, 400),
        line('Name: NAMA FIKTIF', 300, 250, 300),
    ])
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_merged_header_does_not_export_unrecognized_metadata_as_number():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Type Country Code Passport No', 300, 150, 280),
        line('PA S6P A00000001', 300, 180, 300),
        line('Name: NAMA FIKTIF', 300, 250, 300),
    ])
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_name_label_with_ocr_noise_does_not_consume_noise_as_name():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Passport No: A00000001', 700, 150, 250),
        line('# Name', 320, 250, 80, height=16),
        line('f # F', 320, 278, 120),
        line('FAMILY, GIVEN FIKTIF', 320, 306, 300),
    ])
    assert result.data.nama_lengkap == 'FAMILY, GIVEN FIKTIF'


def test_long_multilingual_header_uses_number_label_position():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Tipo. Type, Type Codice Paese. Code of issuing State. '
             'Code du Pays émetteur, Passaporto N. Passport No. Passeport N°.', 300, 120, 650),
        line('P', 310, 155, 20), line('ITA', 410, 155, 50),
        line('A00000001', 730, 150, 180),
        line('Name: NAMA FIKTIF', 300, 230, 300),
    ])
    assert result.data.nik == 'A00000001'


def test_split_polish_number_label_and_accented_name_translation():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('NUMER PASZPO', 750, 140, 75, height=14),
        line('PORT No./PASSEPORT N°', 865, 140, 130, height=14),
        line('AV 0000001', 750, 165, 170),
        line('1. NAZWISKO/SURNAME/NOM', 350, 220, 300),
        line('FAMILY FIKTIF', 350, 250, 250),
        line('2. IMIONA/GIVEN NAMES/PRÊNOMS', 350, 310, 350),
        line('GIVEN FIKTIF', 350, 340, 250),
    ])
    assert result.data.nik == 'AV 0000001'
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'


def test_label_word_split_between_two_adjacent_ocr_observations():
    _, result = parse([
        line('PASSPORT', 50, 50, 150),
        line('Pass', 700, 140, 40), line('port No.', 745, 140, 90),
        line('A00000001', 700, 170, 170),
        line('Name: NAMA FIKTIF', 300, 250, 300),
    ])
    assert result.data.nik == 'A00000001'


def test_sri_lankan_name_labels_with_ocr_misread_surname():
    _, result = parse([
        line('PASSPORT', 50, 40, 150),
        line('Passport No: A00000001', 700, 100, 250),
        line('foreign / Sumame', 300, 160, 200),
        line('FAMILY FIKTIF', 300, 180, 250),
        line('foreign / Other Names', 300, 220, 230),
        line('GIVEN FIKTIF', 300, 240, 250),
        line('foreign / National Status', 300, 280, 250),
        line('FICTIONAL', 300, 300, 200),
    ])
    assert result.data.nama_lengkap == 'GIVEN FIKTIF FAMILY FIKTIF'
    assert KTPValidator().validate(result).validation_status == 'READY'
