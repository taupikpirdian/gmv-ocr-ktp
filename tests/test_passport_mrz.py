"""Field checks use the public ICAO specimen; no real identity fixture."""
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from test_passport_layouts import line

MRZ = 'L898902C36UTO7408122F1204159ZE184226B<<<<<10'


def parse(number='L898902C3', expiry='15 APR 2012', label='Date of expiry', mrz=MRZ, extra=()):
    lines = [line('PASSPORT', 50, 50, 150),
             line('Passport No: ' + number, 600, 120, 250),
             line('Name: ANNA MARIA ERIKSSON', 300, 200, 350),
             line(label, 300, 300, 250), line(expiry, 300, 330, 220),
             line(mrz, 50, 600, 900, confidence=.93), *extra]
    return KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock', 'fictional', 'specimen', success=True, lines=lines))


def test_mrz_selects_observed_number_with_matching_printed_expiry():
    result = parse(number='L8989O2C3')
    assert result.data.nik == 'L898902C3'
    assert result.field_confidence['nik'] == .93
    assert 5 in result.field_sources['nik']
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_matching_mrz_preserves_visual_number_spacing():
    assert parse(number='L 898902C3').data.nik == 'L 898902C3'


def test_truncated_expiry_label_uses_matching_observed_full_year_date():
    result = parse(label='10. DATA L')
    assert result.data.berlaku_hingga == '2012-04-15'
    assert set(result.field_sources['berlaku_hingga']) == {4, 5}


@pytest.mark.parametrize('offset', [9, 19, 27])
def test_failed_core_check_does_not_supply_number_or_expiry(offset):
    damaged = MRZ[:offset] + str((int(MRZ[offset]) + 1) % 10) + MRZ[offset + 1:]
    result = parse(number='L8989O2C3', label='10. DATA L', mrz=damaged)
    assert result.data.nik == 'L8989O2C3'
    assert result.data.berlaku_hingga is None


def test_unrelated_number_conflict_still_requires_review():
    result = parse(number='A00000001')
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_two_digit_year_is_not_expanded_from_mrz():
    assert parse(expiry='15 APR 12', label='10. DATA L').data.berlaku_hingga is None


def test_unmatched_printed_expiry_does_not_resolve_number_conflict():
    result = parse(number='L8989O2C3', expiry='16 APR 2012')
    assert result.data.nik is None


@pytest.mark.parametrize('damaged', [MRZ[:-1], MRZ + '<', MRZ.replace('0', 'O')])
def test_mrz_text_is_not_padded_or_character_repaired(damaged):
    assert parse(label='10. DATA L', mrz=damaged).data.berlaku_hingga is None


def test_century_is_not_selected_when_two_observed_years_match():
    result = parse(number='L8989O2C3', label='10. DATA L',
                   extra=[line('15 APR 1912', 300, 430, 220)])
    assert result.data.nik is None
    assert result.data.berlaku_hingga is None


def test_missing_printed_date_cannot_resolve_number_difference():
    result = parse(number='L8989O2C3', expiry='UNREADABLE', label='10. DATA L')
    assert result.data.nik is None
    assert result.data.berlaku_hingga is None


def test_optional_data_errors_do_not_change_independent_core_field_checks():
    damaged_optional = MRZ[:28] + 'A' + MRZ[29:]
    assert parse(number='L8989O2C3', mrz=damaged_optional).data.nik == 'L898902C3'


def test_different_mrz_records_do_not_resolve_visual_number():
    result = parse(number='L8989O2C3', extra=[
        line('HA672242<6YTO5802254M9601086<<<<<<<<<<<<<<08', 50, 650, 900)])
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


HEADER = 'P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<'


def unlabelled(visual_name=('ERIKSSON', 'ANNA MARIA'), number='L898902C3', mrz=MRZ, header=HEADER):
    observations = [line('PASSPORT', 50, 50, 150),
                    line(number, 700, 100, 200, confidence=.96),
                    *[line(text, 300, 180 + i * 40, 300, confidence=.97)
                      for i, text in enumerate(visual_name)],
                    line(header[:28], 50, 550, 580, confidence=.93),
                    line(header[28:], 640, 550, 300, confidence=.92),
                    line(mrz, 50, 600, 900, confidence=.94)]
    ocr = OCRResult('mock', 'fictional', 'specimen', success=True, lines=observations)
    return ocr, KTPParser().parse(ocr)


def test_missing_visual_labels_require_identical_printed_name_and_number():
    ocr, result = unlabelled()
    assert result.data.nik == 'L898902C3'
    assert result.data.nama_lengkap == 'ANNA MARIA ERIKSSON'
    assert KTPValidator().validate(result).validation_status == 'READY'
    assert result.field_confidence['nama_lengkap'] == .92
    assert {'ERIKSSON', 'ANNA MARIA'}.issubset(
        {ocr.lines[i].text for i in result.field_sources['nama_lengkap']})


def test_missing_number_label_with_unreadable_mrz_digit_retains_exact_visual_value():
    _, result = unlabelled(mrz=MRZ[:9] + 'O' + MRZ[10:], header=HEADER.replace('P<', 'PB', 1))
    assert result.data.nik == 'L898902C3'


@pytest.mark.parametrize('visual_name,number', [
    (('UNRELATED PERSON',), 'L898902C3'),
    ((), 'L898902C3'),
    (('ERIKSSON', 'ANNA MARIA'), 'L8989O2C3'),
    (('ERIKSSON', 'ANNA MARIA'), 'UNREADABLE'),
])
def test_mrz_does_not_supply_missing_or_different_printed_identity(visual_name, number):
    _, result = unlabelled(visual_name, number)
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


@pytest.mark.parametrize('mrz,header', [(MRZ[:-1], HEADER), (MRZ, HEADER.replace('UTO', 'ABC'))])
def test_unlabelled_identity_requires_complete_consistent_mrz_pair(mrz, header):
    _, result = unlabelled(mrz=mrz, header=header)
    assert result.data.nik is None
    assert result.data.nama_lengkap is None


@pytest.mark.parametrize('header,printed,expected', [
    (HEADER.replace('UTO', 'UT', 1), ('ERIKSSON, ANNA MARIA',), 'ERIKSSON, ANNA MARIA'),
    (HEADER.replace('MARIA', 'MAR1A'), ('ERIKSSON', 'ANNA MARIA'), 'ANNA MARIA ERIKSSON'),
])
def test_checked_mrz_number_corroborates_observed_name_with_damaged_mrz_header(header,printed,expected):
    ocr, _ = unlabelled(printed, header=header)
    ocr.lines[1].text = 'Passport No: L898902C3'
    result = KTPParser().parse(ocr)
    assert result.data.nama_lengkap == expected
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_damaged_header_name_does_not_use_unchecked_mrz_number():
    ocr, _ = unlabelled(('ERIKSSON', 'ANNA MARIA'), header=HEADER.replace('MARIA', 'MAR1A'),
                        mrz=MRZ[:9] + '0' + MRZ[10:])
    ocr.lines[1].text = 'Passport No: L898902C3'
    assert KTPParser().parse(ocr).data.nama_lengkap is None
