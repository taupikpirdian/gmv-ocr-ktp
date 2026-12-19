"""Corroborate printed fields with observed TD3 core fields (ICAO 9303).

Only passport-number, birth-date and expiry check digits are checked. Optional
data and the composite digit are outside this field-level reader. This checks
OCR consistency, not document authenticity. No characters are repaired.
"""
import re

from .field_extractor import Candidate
from .passport_dates import parse_passport_date


def _check(text, digit):
    values = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    total = sum((0 if char == '<' else values.index(char)) * (7, 3, 1)[index % 3]
                for index, char in enumerate(text))
    return digit in '0123456789' and total % 10 == int(digit)


def _core(text):
    text = re.sub(r'\s+', '', text)
    if not re.fullmatch(r'[A-Z0-9<]{9}[0-9][A-Z<]{3}[0-9]{7}[MF<][0-9]{7}[A-Z0-9<]{16}', text):
        return None
    if not all(_check(text[start:end], text[digit])
               for start, end, digit in ((0, 9, 9), (13, 19, 19), (21, 27, 27))):
        return None
    number = text[:9].rstrip('<')
    if '<' in number or not any(char.isdigit() for char in number):
        return None
    return number, text[21:27]


def _compact(value):
    return re.sub(r'\s+', '', value).upper()


def _confusable(left, right):
    differences = [(a, b) for a, b in zip(left, right) if a != b]
    groups = ('I1L', 'O0', 'S5', 'Z2', 'B8', 'G6')
    return (len(left) == len(right) and 0 < len(differences) <= 2
            and all(any(a in group and b in group for group in groups) for a, b in differences))


def corroborate_passport(rows, candidates):
    """Use MRZ only alongside a labelled visual number and a printed full date."""
    visual = candidates.get('nik', [])
    if not visual:
        return
    records = {}
    for row in rows:
        record = _core(row.text)
        if record:
            records.setdefault(record, []).extend(fragment.source for fragment in row.fragments)
    if len(records) != 1:
        # Do not choose arbitrarily among different MRZ observations.
        for (number, _), sources in records.items():
            candidates['nik'].append(Candidate(number, sorted(set(sources)), 'regex', value_sources=sorted(set(sources))))
        return
    (number, expiry), sources = next(iter(records.items()))
    sources = sorted(set(sources))
    observed_dates = []
    for row in rows:
        for fragment in row.fragments:
            parsed = parse_passport_date(fragment.text)
            if parsed and parsed[2:4] + parsed[5:7] + parsed[8:10] == expiry:
                observed_dates.append((parsed, fragment))
    dates = {parsed for parsed, _ in observed_dates}
    matching_expiry = {parse_passport_date(item.value) for item in candidates.get('berlaku_hingga', [])}
    matching_expiry.discard(None)
    corroborated = len(dates) == 1 and (not matching_expiry or matching_expiry == dates)
    numbers = {_compact(item.value) for item in visual}
    if numbers == {number}:
        pass  # Keep the observed formatting, including spaces and leading zeroes.
    elif (len(numbers) == 1 and corroborated and _confusable(next(iter(numbers)), number)):
        evidence = sorted(set(sources + [source for item in visual for source in item.sources]
                              + [fragment.source for _, fragment in observed_dates]))
        candidates['nik'] = [Candidate(number, evidence, 'regex', value_sources=sources)]
    else:
        # The existing candidate-conflict policy keeps unresolved numbers in review.
        candidates['nik'].append(Candidate(number, sources, 'regex', value_sources=sources))
        return
    if corroborated and not candidates.get('berlaku_hingga'):
        candidates['berlaku_hingga'] = [Candidate(fragment.text,
            sorted(set(sources + [fragment.source])), 'regex', value_sources=[fragment.source])
            for _, fragment in observed_dates]
