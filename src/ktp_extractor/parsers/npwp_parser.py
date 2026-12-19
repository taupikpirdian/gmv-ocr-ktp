"""Recover unlabelled names only from a bounded number/name/address layout."""
import re
import unicodedata

from ktp_extractor.models.document_types import valid_identifier
from .field_extractor import Candidate


_ADDRESS = re.compile(r'^(?:ALAMAT|JL|JLN|JALAN)\b', re.I)
_METADATA = re.compile(
    r'^(?:ALAMAT|ADDRESS|JL|JLN|JALAN|KOTA|KABUPATEN|KAB|PROVINSI|'
    r'KELURAHAN|KECAMATAN|RT|RW|TERDAFTAR|TANGGAL|PENERBIT|'
    r'KEMENTERIAN|DIREKTORAT|KANTOR|KPP|NPWP|NOMOR|NAMA|NAME)\b', re.I)


def _name(text):
    if _METADATA.match(text) or len(text) > 120 or not any(char.isalpha() for char in text):
        return False
    business = re.match(r'^(?:PT|CV)\b', text, re.I)
    return all(char.isalpha() or char.isspace() or unicodedata.category(char).startswith('M')
               or char in ".,'’&()-" or business and char.isdigit() for char in text)


def _below(previous, following, left):
    if previous.box is None or following.box is None:
        return False
    height = max(previous.height, following.height)
    gap = following.box[1] - previous.box[3]
    return 0 <= gap <= 3 * height and abs(following.box[0] - left) <= 2 * height


def unlabelled_npwp_names(rows, numbers):
    """Retain source evidence; confidence comes solely from name observations."""
    if not numbers or any(not valid_identifier(item.value, 'npwp') for item in numbers):
        return []
    if len({re.sub(r'\s+', '', item.value) for item in numbers}) != 1:
        return []
    names = []
    for number in numbers:
        anchors = [(index, row) for index, row in enumerate(rows)
                   if set(number.sources) & set(row.sources(0, len(row.text)))]
        if not anchors or any(row.box is None for _, row in anchors):
            continue
        last_index, last = anchors[-1]
        if last_index + 2 >= len(rows):
            continue
        name, address = rows[last_index + 1:last_index + 3]
        left = min(row.box[0] for _, row in anchors)
        if not (_name(name.text) and _ADDRESS.match(address.text)
                and _below(last, name, left) and _below(name, address, name.box[0])):
            continue
        value_sources = name.sources(0, len(name.text))
        sources = sorted(set(number.sources + value_sources + address.sources(0, len(address.text))))
        names.append(Candidate(name.text, sources, 'spatial', value_sources=value_sources))
    return names
