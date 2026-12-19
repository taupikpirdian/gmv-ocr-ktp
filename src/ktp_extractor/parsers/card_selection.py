"""Separate spatial KTP regions and rank whole identities, never individual fields."""
from datetime import date
import re
from statistics import median

from .spatial_parser import valid_box


IDENTIFIER = re.compile(r'^(?:NIK\b|[0-9]{16}\b)', re.I)
HEADER_OR_NAME = re.compile(r'^(?:PROVINSI\b|NAMA\b|KARTU TANDA PENDUDUK\b)', re.I)


def ktp_regions(lines):
    """Use empty horizontal/vertical gutters with identity evidence on both sides.

    Missing geometry, overlapping cards and isolated duplicate field observations
    retain the ordinary conflict policy. Indices always refer to the original OCR.
    """
    indices = [i for i, line in enumerate(lines) if line.text.strip()]
    boxes = {i: valid_box(lines[i]) for i in indices}
    if not indices or any(box is None for box in boxes.values()):
        return [set(indices)]

    def evidence(group):
        texts = [lines[i].text.strip() for i in group]
        return (any(IDENTIFIER.match(text) for text in texts)
                and any(HEADER_OR_NAME.match(text) for text in texts))

    def split(group):
        height = median(boxes[i][3] - boxes[i][1] for i in group)
        cuts = []
        for axis in (0, 1):
            ordered = sorted(group, key=lambda i: (boxes[i][axis], i))
            edge = boxes[ordered[0]][axis + 2]
            for position in range(1, len(ordered)):
                gap = boxes[ordered[position]][axis] - edge
                if gap > 1.5 * height:
                    left, right = set(ordered[:position]), set(ordered[position:])
                    if evidence(left) and evidence(right):
                        cuts.append((gap / height, left, right))
                edge = max(edge, boxes[ordered[position]][axis + 2])
        if not cuts:
            return [group]
        _, left, right = max(cuts, key=lambda item: item[0])
        return split(left) + split(right)

    # Ordinary single-card images do not need gutter analysis.
    if sum(bool(IDENTIFIER.match(lines[i].text.strip())) for i in indices) < 2:
        return [set(indices)]
    return split(set(indices))


def identity_rank(result, priority_fields):
    """Relative readability heuristic, not a calibrated identity probability."""
    from ktp_extractor.validators.field_validator import FieldValidator
    from ktp_extractor.validators.validation_rules import ValidationRules

    rules = ValidationRules()
    validator = FieldValidator(rules, date.today())
    valid = set()
    for name in result.enabled_fields:
        codes = {warning.code for warning in result.warnings if warning.field == name}
        field, _ = validator.validate(name, getattr(result.data, name), codes,
                                      result.field_candidates.get(name))
        if field.status == 'valid':
            valid.add(name)
    priorities = set(priority_fields) | {'nik', 'nama_lengkap'}
    confidence = [result.field_confidence.get(name) for name in priorities & valid]
    confidence = [value if value is not None else -1. for value in confidence]
    all_confidence = [result.field_confidence.get(name) for name in valid]
    all_confidence = [value if value is not None else -1. for value in all_confidence]
    return (len(valid & priorities), min(confidence, default=-1.),
            sum(confidence) / len(confidence) if confidence else -1., len(valid),
            sum(all_confidence) / len(all_confidence) if all_confidence else -1.)
