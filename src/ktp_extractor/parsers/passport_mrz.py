"""Corroborate printed fields with observed TD3 fields (ICAO 9303).

Only passport-number, birth-date and expiry check digits are checked. Optional
data and the composite digit are outside this field-level reader. Unlabelled
recovery requires exact independent printed values and a consistent MRZ pair;
it does not claim checksum validation. This checks OCR consistency, not document
authenticity. No characters are repaired.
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


def recover_unlabelled_passport(rows, candidates):
    """Recover missing labels only when the same value is printed above the MRZ."""
    headers, records = {}, {}
    for index, row in enumerate(rows):
        text = _compact(row.text)
        header = re.fullmatch(r'P[A-Z<]([A-Z]{3})([A-Z]+(?:<[A-Z]+)*)<<([A-Z]+(?:<[A-Z]+)*)<{3,}', text)
        sources = [fragment.source for fragment in row.fragments]
        if header and len(text) <= 44:
            key = tuple(header.groups())
            headers.setdefault(key, []).append((index, sources))
        # Shape only: a damaged check digit is never repaired or used to change
        # the printed number. Exact visual agreement supplies the value.
        if re.fullmatch(r'[A-Z0-9<]{10}[A-Z]{3}[0-9]{7}[MF<][0-9]{7}[A-Z0-9<]{16}', text):
            records.setdefault(text, []).append((index, sources))
    if len(headers) != 1 or len(records) != 1:
        return
    (country, surname, given), header_rows = next(iter(headers.items()))
    record, record_rows = next(iter(records.items()))
    if record[10:13] != country:
        return
    header_index = min(index for index, _ in header_rows)
    if any(index <= header_index for index, _ in record_rows):
        return
    header_sources = sorted({source for _, sources in header_rows for source in sources})
    record_sources = sorted({source for _, sources in record_rows for source in sources})
    visual = [fragment for row in rows[:header_index] for fragment in row.fragments
              if fragment.box and '<' not in fragment.text]
    number = record[:9].rstrip('<')
    if not candidates.get('nik') and re.fullmatch(r'[A-Z0-9]+', number) and any(c.isdigit() for c in number):
        matches = [fragment for fragment in visual if _compact(fragment.text) == number]
        if matches:
            sources = sorted(set(record_sources + header_sources + [f.source for f in matches]))
            candidates['nik'] = [Candidate(matches[0].text, sources, 'regex',
                value_sources=sorted(set(record_sources + [f.source for f in matches])))]
    if candidates.get('nama_lengkap'):
        return
    surname, given = surname.replace('<', ' '), given.replace('<', ' ')
    expected = {surname + ' ' + given, given + ' ' + surname}
    matches = []
    for first in visual:
        text = ' '.join(first.text.upper().replace(',', ' ').split())
        if text in expected:
            matches.append([first.source])
        if text not in {surname, given}:
            continue
        for second in visual:
            gap = second.box[1] - first.box[3]
            if (0 <= gap <= 2 * max(first.height, second.height)
                    and abs(second.box[0] - first.box[0]) <= max(first.height, second.height)
                    and text + ' ' + ' '.join(second.text.upper().split()) in expected):
                matches.append([first.source, second.source])
    if matches:
        sources = sorted(set(header_sources + [source for match in matches for source in match]))
        candidates['nama_lengkap'] = [Candidate(given + ' ' + surname, sources, 'regex', value_sources=sources)]


def corroborate_printed_name(rows, candidates):
    """A checked lower MRZ and matching visual number can corroborate a name.

    A missing final issuing-code letter or confusable MRZ name is tolerated only
    here. The selected name always comes from independent alphabetic print.
    """
    if candidates.get('nama_lengkap'):
        return
    records = [(index, _compact(row.text), _core(_compact(row.text)))
               for index, row in enumerate(rows) if _core(_compact(row.text))]
    if len(records) != 1:
        return
    record_index, record, (number, _) = records[0]
    if {_compact(item.value) for item in candidates.get('nik', [])} != {number}:
        return
    country = record[10:13]
    pattern = re.compile(r'P[A-Z<](?:' + country + '|' + country[:2]
        + r')([A-Z0-9]+(?:<[A-Z0-9]+)*)<<([A-Z0-9]+(?:<[A-Z0-9]+)*)<{3,}')
    headers = [(index, row, pattern.fullmatch(_compact(row.text)))
               for index, row in enumerate(rows[:record_index])]
    headers = [(index, row, match) for index, row, match in headers if match]
    if len(headers) != 1:
        return
    header_index, header_row, header = headers[0]
    surname, given = (part.replace('<', ' ') for part in header.groups())
    visual = [fragment for row in rows[:header_index] for fragment in row.fragments
              if fragment.box and re.fullmatch(r"[A-Za-z .,'’()-]+", fragment.text.strip(' :|;'))]
    observations = [(fragment.text.strip(' :|;'), [fragment]) for fragment in visual]
    for first in visual:
        for second in visual:
            if (0 <= second.box[1] - first.box[3] <= 2 * max(first.height, second.height)
                    and abs(first.box[0] - second.box[0]) <= max(first.height, second.height)):
                observations.append((first.text.strip(' :|;') + ' ' + second.text.strip(' :|;'), [first, second]))
    matches = []
    mrz_sources = [fragment.source for fragment in header_row.fragments]
    record_sources = [fragment.source for fragment in rows[record_index].fragments]
    for text, fragments in observations:
        observed = ' '.join(text.upper().replace(',', ' ').split())
        for family_first, expected in ((True, surname + ' ' + given), (False, given + ' ' + surname)):
            if observed != expected and not _confusable(observed, expected):
                continue
            value = text
            if len(fragments) == 2 and family_first:
                words = text.split(); split = len(surname.split())
                value = ' '.join(words[split:] + words[:split])
            sources = sorted(set(mrz_sources + record_sources + [f.source for f in fragments]))
            matches.append(Candidate(value, sources, 'regex',
                value_sources=sorted(set(mrz_sources + [f.source for f in fragments]))))
    if matches:
        candidates['nama_lengkap'] = matches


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
