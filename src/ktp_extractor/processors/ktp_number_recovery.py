"""One bounded NIK reobservation for an identity with a recovered name.

Dates only corroborate a fully observed number; they never supply digits.
"""
from datetime import date
from math import floor
import re
import cv2

from ktp_extractor.models.ocr_result import OCRLine
from ktp_extractor.parsers.normalizer import normalize_nik
from ktp_extractor.parsers.spatial_parser import valid_box


def _matches_birth(number, birth):
    return (number[6:8] in {f'{birth.day:02}', f'{birth.day+40:02}'}
            and number[8:12] == birth.strftime('%m%y'))


def recheck_ktp_number(image, ocr, result, engine):
    number, birth = result.data.nik, result.data.tanggal_lahir
    if (result.document_type != 'ktp' or not isinstance(birth, date)
            or not isinstance(number, str) or not re.fullmatch(r'[0-9]{16}', number)
            or result.field_candidates.get('nik')
            or 'spatial' not in (result.field_matching_quality.get('nama_lengkap') or {}).get('strategies', [])
            or _matches_birth(number, birth)):
        return
    anchors = [ocr.lines[source] for source in result.field_sources.get('nik', [])
               if re.search(r'(?<![0-9])' + number + r'(?![0-9])', ocr.lines[source].text)]
    if len(anchors) != 1 or valid_box(anchors[0]) is None:
        return
    x1, y1, x2, y2 = valid_box(anchors[0]); height = y2-y1
    left, right = max(0, floor(x1)), min(image.shape[1], floor(x2))
    top, bottom = max(0, floor(y1-.15*height)), min(image.shape[0], floor(y2+.15*height))
    if bottom-top < 8 or right-left < 4*height:
        return
    crop = cv2.resize(image[top:bottom,left:right], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    observed = engine.infer(crop, ocr.image_id)
    if not observed.success:
        return
    numeric = [(normalize_nik(line.text), line) for line in observed.lines
               if re.fullmatch(r'[0-9]{16}', normalize_nik(line.text))]
    if not numeric or any(valid_box(line) is None for _, line in numeric):
        return
    numbers = {value for value, _ in numeric}
    if numbers == {number}:
        return
    start = len(ocr.lines)
    ocr.lines.extend(OCRLine(line.text, line.confidence,
        [[x/2+left, y/2+top] for x, y in line.bounding_box]) for _, line in numeric)
    new_sources = list(range(start, len(ocr.lines)))
    result.field_sources['nik'] = sorted(set(result.field_sources['nik'] + new_sources))
    selected = next(iter(numbers)) if len(numbers) == 1 else None
    if (selected and selected[:6] == number[:6] and selected[12:] == number[12:]
            and _matches_birth(selected, birth)
            and sum(a != b for a, b in zip(selected, number)) <= 2):
        result.data.nik = selected
        scores = [line.confidence for _, line in numeric]
        result.field_confidence['nik'] = min(scores) if all(score is not None for score in scores) else None
        result.field_matching_quality['nik'] = {'strategies': ['spatial'], 'label_similarity': None}
        result.add_warning('NIK_REOBSERVED', 'nik')
    else:
        result.data.nik = None
        result.field_confidence['nik'] = None
        result.field_candidates['nik'] = sorted({number, *numbers})
        result.add_warning('MULTIPLE_FIELD_CANDIDATES', 'nik')
        if 'nik' not in result.missing_fields:
            result.missing_fields.append('nik')
        result.status = 'needs_review'
