"""Recover identity values from their own boxes when a label box is damaged."""
import re
from .field_extractor import Candidate, HEADER
from .normalizer import normalize_nik, split_birth

_NON_NAME = re.compile(r'^(?:JL|JLN|JALAN|ALAMAT|LAKI|PEREMPUAN|ISLAM|KRISTEN|'
    r'KATOLIK|KATHOLIK|BUDHA|BUDDHA|HINDU|KARYAWAN|WIRASWASTA|WNI|WNA|'
    r'KAWIN|BELUM|PROVINSI|KOTA|TEMPAT|TANGGAL|GOL|AGAMA|KECAMATAN)\b', re.I)


def _recover_unlabelled_header(rows, candidates):
    """Match an observed number/name/birth sequence below a KTP header."""
    headers = [fragment for row in rows[:5] for fragment in row.fragments
               if fragment.box and HEADER.match(fragment.text)]
    if not headers:
        return
    header = headers[0]
    fragments = [fragment for row in rows for fragment in row.fragments if fragment.box]
    possibilities = []
    for number in fragments:
        value = normalize_nik(number.text)
        if (not re.fullmatch(r'[0-9]{16}', value)
                or not -.25 * header.height <= number.box[1] - header.box[3] <= 4 * max(header.height, number.height)):
            continue
        for name in fragments:
            text = name.text.strip(' :|;')
            if (not -.5 * min(number.height, name.height) <= name.box[1] - number.box[3] <= 2 * number.height
                    or not number.box[0] <= name.box[0] < number.box[2]
                    or re.fullmatch(r'(?:NAMA|NARNA)(?:\s+LENGKAP)?', text, re.I)
                    or _NON_NAME.match(text) or not any(char.isalpha() for char in text)
                    or not all(char.isalpha() or char.isspace() or char in ".,'’()-" for char in text)):
                continue
            for birth in fragments:
                if not -.5 * min(name.height, birth.height) <= birth.box[1] - name.box[3] <= 2 * max(name.height, birth.height):
                    continue
                # A clipped label may share an OCR observation with its value.
                # Estimate the value column only for association; retain the
                # original source and confidence as evidence.
                birth_text = birth.text
                value_left = birth.box[0]
                prefix, separator, suffix = birth_text.partition(':')
                if separator and (not prefix.strip() or re.search(r'\bLAHIR\b', prefix, re.I)):
                    birth_text = suffix.strip()
                    value_left += (birth.box[2] - birth.box[0]) * (len(prefix) + 1) / len(birth.text)
                place, date, error = split_birth(birth_text)
                if (error or not place or not any(char.isalpha() for char in place)
                        or abs(value_left - name.box[0]) > 2 * max(name.height, birth.height)):
                    continue
                possibilities.append((number, value, name, text, birth, birth_text))
    if not possibilities:
        return
    for number, value, name, _, birth, _ in possibilities:
        sources = sorted({header.source, number.source, name.source, birth.source})
        candidates.setdefault('nik', []).append(Candidate(value, sources, 'spatial', value_sources=[number.source]))
    if not candidates.get('nama_lengkap'):
        candidates['nama_lengkap'] = [Candidate(text,
            sorted({header.source, number.source, name.source, birth.source}), 'spatial', value_sources=[name.source])
            for number, _, name, text, birth, _ in possibilities]
    if not candidates.get('birth'):
        candidates['birth'] = [Candidate(birth_text,
            sorted({header.source, number.source, name.source, birth.source}), 'spatial', value_sources=[birth.source])
            for number, _, name, _, birth, birth_text in possibilities]


def recover_fragment_identity(rows, candidates):
    # A tall city header can share the label's row while the number occupies a
    # separate row. Select only an independently observed complete value beside
    # the actual NIK label; existing numeric conflicts remain untouched.
    numbers = candidates.get('nik', [])
    if numbers and not any(re.search(r'[0-9]', item.value) for item in numbers):
        fragments = [fragment for row in rows for fragment in row.fragments if fragment.box]
        labels = [fragment for fragment in fragments if re.fullmatch(r'NIK\s*[:;]?', fragment.text, re.I)]
        recovered = []
        for label in labels:
            for value in fragments:
                text = normalize_nik(value.text)
                overlap = min(label.box[3], value.box[3]) - max(label.box[1], value.box[1])
                if (re.fullmatch(r'[0-9]{16}', text)
                        and 0 <= value.box[0] - label.box[2] <= 4 * label.height
                        and overlap >= .25 * min(label.height, value.height)):
                    recovered.append(Candidate(text, sorted({label.source, value.source}), 'spatial', value_sources=[value.source]))
        if recovered:
            candidates['nik'] = recovered
    if not candidates.get('nik'):
        _recover_unlabelled_header(rows, candidates)
    if candidates.get('nama_lengkap') or not any(HEADER.match(row.text) for row in rows[:5]):
        return
    numbers = candidates.get('nik', [])
    if len({normalize_nik(item.value) for item in numbers}) != 1:
        return
    if not all(re.fullmatch(r'[0-9]{16}', normalize_nik(item.value)) for item in numbers):
        return
    fragments = [fragment for row in rows for fragment in row.fragments if fragment.box]
    sources = {source for number in numbers for source in number.sources}
    anchors = [fragment for fragment in fragments if fragment.source in sources]
    if not anchors:
        return
    bottom = max(fragment.box[3] for fragment in anchors)
    height = max(fragment.height for fragment in anchors)
    label_left = min(fragment.box[0] for fragment in anchors)
    possibilities = []
    for birth in fragments:
        if not 0 <= birth.box[1] - bottom <= 5 * height:
            continue
        place, date, error = split_birth(birth.text)
        if error or not place or not any(char.isalpha() for char in place):
            continue
        for name in fragments:
            text = name.text.strip(' :|;')
            if (name.box[0] < label_left + 3 * name.height
                    or not -.5 * min(name.height, height) <= name.box[1] - bottom <= 2 * height
                    or not -.5 * min(name.height, birth.height) <= birth.box[1] - name.box[3] <= 2 * max(name.height, birth.height)
                    or abs(name.box[0] - birth.box[0]) > 2 * name.height
                    or _NON_NAME.match(text) or not any(char.isalpha() for char in text)
                    or not all(char.isalpha() or char.isspace() or char in ".,'’()-" for char in text)):
                continue
            possibilities.append((name, birth, text))
    if len(possibilities) != 1:
        return
    name, birth, text = possibilities[0]
    evidence = sorted(sources | {name.source, birth.source})
    candidates['nama_lengkap'] = [Candidate(text, evidence, 'spatial', value_sources=[name.source])]
    if not candidates.get('birth'):
        candidates['birth'] = [Candidate(birth.text.strip(' :|;'), evidence, 'spatial',
                                        value_sources=[birth.source])]
