"""Multiple fictional cards must produce one coherent identity."""
from copy import deepcopy
import json
from pathlib import Path
import random

import pytest

from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper


def two_cards(layout, *, invalid_second=False, missing_first=(), boxes=True):
    source = json.loads((Path(__file__).parent / 'fixtures/complete_ktp.json').read_text())
    first, second = deepcopy(source['lines']), deepcopy(source['lines'])
    first = [line for line in first if not line['text'].startswith(missing_first)]
    for line in first:
        line['confidence'] = .70
    for line in second:
        line['confidence'] = .98
        line['text'] = line['text'].replace('0000000000000000',
            '00O0000000000001' if invalid_second else '0000000000000001')
        line['text'] = line['text'].replace('Dr. NAMA FIKTIF, S.H.', 'NAMA KEDUA FIKTIF')
        line['text'] = line['text'].replace('JL. CONTOH NO. 10', 'JL. KEDUA NO. 20')
        line['bounding_box'] = [[x + (1350 if layout == 'horizontal' else 0),
                                 y + (800 if layout == 'vertical' else 0)]
                                for x, y in line['bounding_box']]
    source['lines'] = first + second
    if not boxes:
        for line in source['lines']:
            line['bounding_box'] = []
    else:
        random.Random(23).shuffle(source['lines'])
    return OCRResult.from_dict(source)


@pytest.mark.parametrize('layout', ['horizontal', 'vertical'])
def test_selects_more_confident_complete_identity_without_mixing(layout):
    ocr = two_cards(layout)
    before = deepcopy(ocr.to_dict())
    result = KTPParser().parse(ocr)
    assert result.data.nik == '0000000000000001'
    assert result.data.nama_lengkap == 'NAMA KEDUA FIKTIF'
    assert result.data.alamat == 'JL. KEDUA NO. 20 BLOK A'
    assert not result.field_candidates
    assert all(ocr.lines[i].confidence == .98
               for sources in result.field_sources.values() for i in sources)
    assert ocr.to_dict() == before
    payload = KTPValidator().validate(result).to_dict()
    docs = Path(__file__).parents[1] / 'docs'
    for schema_name in ('extraction.schema.json', 'validation.schema.json'):
        schema = json.loads((docs / schema_name).read_text())
        allowed = schema['properties']['warnings']['items']['properties']['code']['enum']
        assert all(warning['code'] in allowed for warning in payload['warnings'])
    row, _ = GMVOutputMapper().map(payload, 'sample.jpg')
    assert row['status'] == 'READY'
    assert row['nik'] == '0000000000000001'


def test_valid_nik_wins_over_high_confidence_invalid_nik():
    result = KTPParser().parse(two_cards('vertical', invalid_second=True))
    assert result.data.nik == '0000000000000000'
    assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
    assert result.data.alamat == 'JL. CONTOH NO. 10 BLOK A'


def test_never_fills_missing_field_from_discarded_identity():
    ocr = two_cards('horizontal', missing_first=('Alamat', 'BLOK'), invalid_second=True)
    result = KTPParser().parse(ocr)
    assert result.data.nik == '0000000000000000'
    assert result.data.alamat is None


def test_unseparable_cards_keep_review_instead_of_guessing():
    result = KTPParser().parse(two_cards('vertical', boxes=False))
    assert result.data.nik is None
    assert result.status == 'needs_review'


def test_equal_quality_selection_is_stable_when_ocr_order_changes():
    ocr = two_cards('horizontal')
    for line in ocr.lines:
        line.confidence = .95
    for seed in (5, 19):
        random.Random(seed).shuffle(ocr.lines)
        result = KTPParser().parse(ocr)
        assert result.data.nik == '0000000000000000'
        assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'


def test_missing_priority_value_loses_to_complete_identity():
    ocr = two_cards('vertical', missing_first=('Nama',))
    for line in ocr.lines:
        line.confidence = .99 if line.bounding_box[0][1] < 800 else .80
    result = KTPParser().parse(ocr)
    assert result.data.nik == '0000000000000001'
    assert result.data.nama_lengkap == 'NAMA KEDUA FIKTIF'


def test_unknown_confidence_does_not_beat_known_confidence():
    ocr = two_cards('vertical')
    for line in ocr.lines:
        if line.bounding_box[0][1] > 800:
            line.confidence = None
    result = KTPParser().parse(ocr)
    assert result.data.nik == '0000000000000000'
    assert result.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
