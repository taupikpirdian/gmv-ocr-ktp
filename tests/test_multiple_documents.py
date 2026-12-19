"""Mixed cards select one coherent document, with KTP taking precedence."""
from copy import deepcopy
import json
from pathlib import Path
import random

import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.parsers.card_selection import document_regions
from ktp_extractor.validators.ktp_validator import KTPValidator


def ktp(confidence=.70, missing=()):
    payload = json.loads((Path(__file__).parent / 'fixtures/complete_ktp.json').read_text())
    return [OCRLine(item['text'], confidence, item['bounding_box']) for item in payload['lines']
            if not item['text'].startswith(missing)]


def card(texts, confidence):
    return [OCRLine(text, confidence, [[40, 25 + index * 40], [1100, 25 + index * 40],
        [1100, 49 + index * 40], [40, 49 + index * 40]]) for index, text in enumerate(texts)]


def sim(confidence=.99):
    return card(['SURAT IZIN MENGEMUDI', 'Nama: NAMA SIM FIKTIF',
                 'Alamat: JL. SIM FIKTIF', 'No. SIM: 001234567890'], confidence)


def passport(confidence=.95, number='A00000001'):
    return card(['PASSPORT', 'Name: NAMA PASPOR FIKTIF', 'Passport No: ' + number], confidence)


def combine(first, second, layout='horizontal'):
    lines = deepcopy(first)
    for item in deepcopy(second):
        item.bounding_box = [[x + (1350 if layout == 'horizontal' else 0),
                              y + (800 if layout == 'vertical' else 0)] for x, y in item.bounding_box]
        lines.append(item)
    random.Random(12).shuffle(lines)
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=lines)


def parse(ocr):
    return KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(ocr)


@pytest.mark.parametrize('layout', ['horizontal', 'vertical'])
def test_ktp_has_priority_over_more_confident_sim(layout):
    ocr = combine(ktp(), sim(), layout)
    original = deepcopy(ocr.to_dict())
    result = parse(ocr)
    assert result.document_type == 'ktp'
    assert result.data.nik == '0000000000000000'
    assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
    assert result.data.no_sim is None
    assert result.data.alamat == 'JL. CONTOH NO. 10 BLOK A'
    assert KTPValidator().validate(result).validation_status == 'READY'
    assert all(ocr.lines[index].bounding_box[0][0 if layout == 'horizontal' else 1] <
               (1350 if layout == 'horizontal' else 800)
               for sources in result.field_sources.values() for index in sources)
    assert ocr.to_dict() == original


def test_selected_ktp_never_uses_sim_to_fill_missing_address():
    result = parse(combine(ktp(missing=('Alamat', 'BLOK')), sim()))
    assert result.document_type == 'ktp'
    assert result.data.alamat is None
    assert result.data.no_sim is None


def test_selected_ktp_is_still_validated_when_its_nik_is_missing():
    result = parse(combine(ktp(missing=('NIK',)), sim()))
    assert result.document_type == 'ktp'
    assert result.data.nik is None
    assert result.data.no_sim is None
    assert KTPValidator().validate(result).validation_status == 'NEEDS_REVIEW'


def test_without_ktp_selects_more_confident_readable_document():
    result = parse(combine(sim(.90), passport(.98)))
    assert result.document_type == 'paspor'
    assert result.data.nik == 'A00000001'
    assert result.data.nama_lengkap == 'NAMA PASPOR FIKTIF'
    assert result.data.no_sim is None
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_invalid_high_confidence_passport_loses_to_readable_sim():
    result = parse(combine(sim(.90), passport(.99, 'A000?001')))
    assert result.document_type == 'sim'
    assert result.data.no_sim == '001234567890'
    assert result.data.nama_lengkap == 'NAMA SIM FIKTIF'
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_same_document_types_use_value_confidence():
    first, second = passport(.80), passport(.98, 'B00000002')
    result = parse(combine(first, second))
    assert result.document_type == 'paspor'
    assert result.data.nik == 'B00000002'
    assert not result.field_candidates


def test_business_card_without_number_competes_on_its_required_name():
    business = card(['KARTU NAMA', 'Nama: PT. CONTOH'], .99)
    result = parse(combine(sim(.90), business))
    assert result.document_type == 'kartu_nama'
    assert result.data.nama_lengkap == 'PT. CONTOH'
    assert result.data.nik is None
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_ktp_is_selected_when_the_other_card_type_is_unknown():
    unclear = card(['Nama: NAMA LAIN FIKTIF', 'No. SIM: 001234567890'], .99)
    result = parse(combine(ktp(), unclear))
    assert result.document_type == 'ktp'
    assert result.data.nik == '0000000000000000'
    assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
    assert KTPValidator().validate(result).validation_status == 'READY'


def test_ktp_wins_when_adjacent_sim_loses_name_and_number_labels():
    unclear = card(['Driving License', ': 01-01-1990', 'PRIA'], .99)
    ocr = combine(ktp(), unclear)
    assert len(document_regions(ocr.lines)) == 2
    result = parse(ocr)
    assert result.document_type == 'ktp'
    assert result.data.nik == '0000000000000000'
    assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
    assert result.data.no_sim is None
    assert KTPValidator().validate(result).validation_status == 'READY'
    assert all(ocr.lines[source].bounding_box[0][0] < 1350
               for sources in result.field_sources.values() for source in sources)


def test_date_and_title_alone_do_not_establish_an_adjacent_card():
    unclear = card(['Driving License', ': 01-01-1990'], .99)
    assert len(document_regions(combine(ktp(), unclear).lines)) == 1


def close_cards(first_confidence=.99, second_confidence=.8):
    from test_passport_layouts import line
    lines = []
    for x, name, number, confidence in [(20, 'NAMA PERTAMA', '0000000000000001', first_confidence),
            (500, 'NAMA KEDUA', '0000000000000002', second_confidence)]:
        texts = ['PROVINSI DKI JAKARTA', 'NIK: ' + number, 'Nama: ' + name,
                 'Alamat: JL FIKTIF', 'Agama: ISLAM']
        lines.extend(line(text, x, 20 + index * 35, 300, confidence=confidence)
                     for index, text in enumerate(texts))
    # A signature narrows the otherwise wide gutter to 20 px; text height is 20 px.
    lines.append(line('TANDA TANGAN', 320, 210, 160, height=60))
    return OCRResult('mock', 'fictional', 'sample_001', success=True, lines=lines)


@pytest.mark.parametrize('first,second,expected', [(.99,.8,'NAMA PERTAMA'),(.8,.99,'NAMA KEDUA')])
def test_close_ktp_cards_with_signature_still_select_one_identity(first,second,expected):
    ocr = close_cards(first,second)
    original = deepcopy(ocr.to_dict())
    assert len(document_regions(ocr.lines)) == 2
    result = parse(ocr)
    assert result.data.nama_lengkap == expected
    assert KTPValidator().validate(result).validation_status == 'READY'
    assert not result.field_candidates
    assert any(w.code == 'MULTIPLE_KTP_SELECTED' for w in result.warnings)
    selected_left = expected == 'NAMA PERTAMA'
    assert all((ocr.lines[source].bounding_box[0][0] < 500) == selected_left
               for sources in result.field_sources.values() for source in sources)
    assert ocr.to_dict() == original


def test_narrow_gap_requires_an_independent_title_in_both_groups():
    ocr = close_cards()
    ocr.lines[5].text = 'DATA TAMBAHAN'
    assert len(document_regions(ocr.lines)) == 1


def test_overlapping_cards_are_not_split_by_the_narrow_gutter_rule():
    ocr = close_cards()
    for item in ocr.lines[5:10]:
        item.bounding_box = [[x-25,y] for x,y in item.bounding_box]
    assert len(document_regions(ocr.lines)) == 1
