"""Fictional text/geometry reproducing tilted rows and adjacent KTP footer columns."""
from copy import deepcopy
from datetime import date
import json
from math import cos, sin, radians
from pathlib import Path

import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.parsers.spatial_parser import reconstruct
from ktp_extractor.validators.ktp_validator import KTPValidator


def line(text, x, y, width, height=20):
    return OCRLine(text, .99, [[x,y],[x+width,y],[x+width,y+height],[x,y+height]])


def fixture():
    return OCRResult.from_dict(json.loads(Path('tests/fixtures/complete_ktp.json').read_text()))


def test_vision_preserves_slanted_corners_in_pixel_coordinates():
    from ktp_extractor.models.ocr_result import vision_quadrilateral
    points = vision_quadrilateral([(0.1, .9), (.3, .88), (.28, .78), (.08, .8)], 1000, 1000)
    assert [v for point in points for v in point] == pytest.approx([100,100,300,120,280,220,80,200])


@pytest.mark.parametrize('degrees', [-5, 3, 8])
def test_tilted_ktp_retains_fields_and_valid_nik(degrees):
    source = fixture();angle = radians(degrees)
    for observation in source.lines:
        observation.bounding_box = [[cos(angle)*x-sin(angle)*y+200, sin(angle)*x+cos(angle)*y+200]
                                    for x,y in observation.bounding_box]
    evidence = deepcopy(source.to_dict())
    parsed = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(source)
    assert parsed.data.nik == '0000000000000000'
    assert parsed.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'
    assert parsed.data.jenis_kelamin == 'LAKI-LAKI'
    assert parsed.data.kewarganegaraan == 'WNI'
    assert parsed.data.tanggal_lahir == date(1995,1,1)
    assert source.to_dict() == evidence
    assert KTPValidator().validate(parsed).validation_status == 'READY'


def test_overlapping_tall_value_does_not_bridge_adjacent_rows():
    rows, fallback = reconstruct([
        line('Jenis Kelamin', 10, 10, 100),
        line('PEREMPUAN', 150, 15, 120, 33),
        line('Alamat', 10, 34, 100),
        line('JL CONTOH', 150, 39, 150, 33),
    ])
    assert not fallback
    assert [row.text for row in rows] == ['Jenis Kelamin PEREMPUAN', 'Alamat JL CONTOH']


def test_historical_numeric_string_coordinates_remain_supported():
    source = fixture()
    for observation in source.lines:
        observation.bounding_box = [[str(x),str(y)] for x,y in observation.bounding_box]
    parsed = KTPParser().parse(source)
    assert parsed.data.nik == '0000000000000000'
    assert parsed.data.nama_lengkap == 'Dr. NAMA FIKTIF, S.H.'


def test_footer_signature_does_not_contaminate_expiry():
    source = fixture()
    # Signature OCR occurs on the same visual row, separated by the photo column.
    source.lines.append(line('CORETAN FIKTIF', 1200, 640, 200, 70))
    parsed = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(source)
    assert parsed.data.berlaku_hingga == 'SEUMUR HIDUP'
    mapped, issues = GMVOutputMapper().map(KTPValidator().validate(parsed).to_dict(), 'fictional.jpg')
    assert mapped['is_lifetime'] is True
    assert not issues


def test_citizenship_and_expiry_do_not_absorb_separate_footer():
    source = fixture()
    source.lines = [observation for observation in source.lines
                    if not observation.text.startswith(('Kewarganegaraan','Berlaku'))]
    source.lines.extend([
        line('Kewarganegaraan: WNI', 40, 610, 300),
        line('KOTA CONTOH', 1200, 610, 200),
        line('Berlaku Hingga: SEUMUR HIDUP', 40, 650, 500),
        line('02-10-2015', 1200, 650, 180),
    ])
    parsed = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(source)
    assert parsed.data.kewarganegaraan == 'WNI'
    assert parsed.data.berlaku_hingga == 'SEUMUR HIDUP'
    assert parsed.data.tanggal_penerbitan == date(2015,10,2)
    assert parsed.data.tempat_penerbitan == 'KOTA CONTOH'
    assert parsed.data.tanggal_lahir == date(1995,1,1)
