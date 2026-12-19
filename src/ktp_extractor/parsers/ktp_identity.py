"""Recover identity values from their own boxes when a label box is damaged."""
import re
from .field_extractor import Candidate, HEADER
from .normalizer import normalize_nik, split_birth

_NON_NAME = re.compile(r'^(?:JL|JLN|JALAN|ALAMAT|LAKI|PEREMPUAN|ISLAM|KRISTEN|'
    r'KATOLIK|KATHOLIK|BUDHA|BUDDHA|HINDU|KARYAWAN|WIRASWASTA|WNI|WNA|'
    r'KAWIN|BELUM|PROVINSI|KOTA|TEMPAT|TANGGAL|GOL|AGAMA|KECAMATAN)\b', re.I)


def recover_fragment_identity(rows, candidates):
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
                    or not 0 <= name.box[1] - bottom <= 2 * height
                    or not 0 <= birth.box[1] - name.box[3] <= 2 * max(name.height, birth.height)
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
