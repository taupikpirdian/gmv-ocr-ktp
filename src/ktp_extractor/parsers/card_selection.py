"""Separate spatial document regions and rank whole identities, never fields."""
from datetime import date
import re
from statistics import median

from .spatial_parser import valid_box
from .normalizer import DATE_PATTERN


IDENTIFIER = re.compile(
    r'^(?:IDENTITY\s+CARD\s+NO\b|LICEN[CS]E\s+NO\b|NIK\b|[0-9]{16}\b|NIORA\b|NPWP\b|NO\.?\s*(?:S[I1/]M|PASPOR|PASSPOR|PASPORT|PASSPORT|(?:E[ -]?)?KITA[PS]|NIORA)\b|'
    r'(?:PASPOR|PASSPOR|PASPORT|PASSPORT|S[I1/]M)\s*NO\b)', re.I)
DOCUMENT_TITLE = re.compile(
    r'^(?:PROVINSI|KARTU\s+TANDA\s+PENDUDUK\b|SURAT\s+IZIN\s+MENGEMUDI\b|DRIVING\s+LICENSE\b|'
    r'REPUBLIC\s+OF\s+SINGAPORE\b|(?:HEAVY\s+VEHICLE\s+)?DRIVER(?:[\x27’]S)?\s+LICEN[CS]E\b|(?:NEW\s+SOUTH\s+WALES|VICTORIA)\s*,?\s*AUSTRALIAS?\b|PASPOR\b|PASSPOR\b|PASPORT\b|PASSPORT\b|(?:E[ -]?)?KITA[PS]\b|KARTU\s+IZIN\s+TINGGAL\b|'
    r'(?:PERMANENT|LIMITED|TEMPORARY)\s+STAY\s+PERMIT\b|NPWP\b|NOMOR\s+POKOK\s+WAJIB\s+PAJAK\b|'
    r'KARTU\s+NAMA\b|BUSINESS\s+CARD\b|NAME\s+CARD\b)', re.I)
NAME_LABEL = re.compile(r'^(?:NAMA|NAME|FULL\s+NAME)\b', re.I)


def document_regions(lines):
    """Use empty horizontal/vertical gutters with identity evidence on both sides.

    Missing geometry, overlapping cards and isolated duplicate field observations
    retain the ordinary conflict policy. Indices always refer to the original OCR.
    """
    indices = [i for i, line in enumerate(lines) if line.text.strip()]
    boxes = {i: valid_box(lines[i]) for i in indices}
    if not indices or any(box is None for box in boxes.values()):
        return [set(indices)]

    def evidence(group, strict=False):
        texts = [lines[i].text.strip() for i in group]
        identifier = any(IDENTIFIER.match(text) for text in texts)
        # A field such as "Passport No" is one identifier observation, not an
        # independent document title. Never split off a single card's ID column.
        title = any(DOCUMENT_TITLE.match(text) and not IDENTIFIER.match(text) for text in texts)
        name = any(NAME_LABEL.match(text) for text in texts)
        if strict:
            return identifier and title and name
        # A small SIM may lose both name/number labels while retaining a clear
        # title, a printed personal date and gender. This is enough evidence to
        # isolate it across a wide gutter; normal validation still applies.
        sim = (any(re.search(r'\b(?:DRIVING\s+LICENSE|SURAT\s+IZIN\s+MENGEMUD[I]?)\b', text, re.I)
                   for text in texts)
               and any(DATE_PATTERN.search(text) for text in texts)
               and any(re.fullmatch(r'PRIA|WANITA', text, re.I) for text in texts))
        return (identifier and (title or name)) or (title and name) or sim

    def split(group):
        height = median(boxes[i][3] - boxes[i][1] for i in group)
        cuts = []
        for axis in (0, 1):
            ordered = sorted(group, key=lambda i: (boxes[i][axis], i))
            edge = boxes[ordered[0]][axis + 2]
            for position in range(1, len(ordered)):
                gap = boxes[ordered[position]][axis] - edge
                if gap > .75 * height:
                    left, right = set(ordered[:position]), set(ordered[position:])
                    # Signatures can narrow a genuine gutter. Permit the smaller
                    # gap only when each side has its own title, ID and name.
                    if ((gap > 1.5 * height and evidence(left) and evidence(right))
                            or (evidence(left, strict=True) and evidence(right, strict=True))):
                        cuts.append((gap / height, left, right))
                edge = max(edge, boxes[ordered[position]][axis + 2])
        if not cuts:
            return [group]
        _, left, right = max(cuts, key=lambda item: item[0])
        return split(left) + split(right)

    # Ordinary single-card images do not need gutter analysis.
    if sum(bool(IDENTIFIER.match(lines[i].text.strip()) or DOCUMENT_TITLE.match(lines[i].text.strip()))
           for i in indices) < 2:
        return [set(indices)]
    return split(set(indices))


def identity_rank(result, priority_fields):
    """Relative readability heuristic, not a calibrated identity probability."""
    from ktp_extractor.validators.field_validator import FieldValidator
    from ktp_extractor.validators.validation_rules import ValidationRules
    from ktp_extractor.models.ktp_data import document_priority_fields

    rules = ValidationRules()
    validator = FieldValidator(rules, date.today(), result.document_type)
    valid = set()
    for name in result.enabled_fields:
        codes = {warning.code for warning in result.warnings if warning.field == name}
        field, _ = validator.validate(name, getattr(result.data, name), codes,
                                      result.field_candidates.get(name))
        if field.status == 'valid':
            valid.add(name)
    priorities = set(document_priority_fields(tuple(dict.fromkeys(
        (*priority_fields, 'nik', 'nama_lengkap'))), result.document_type))
    confidence = [result.field_confidence.get(name) for name in sorted(priorities & valid)]
    confidence = [value if value is not None else -1. for value in confidence]
    all_confidence = [result.field_confidence.get(name) for name in sorted(valid)]
    all_confidence = [value if value is not None else -1. for value in all_confidence]
    return (len(valid & priorities) / len(priorities), min(confidence, default=-1.),
            sum(confidence) / len(confidence) if confidence else -1., len(valid),
            sum(all_confidence) / len(all_confidence) if all_confidence else -1.)
