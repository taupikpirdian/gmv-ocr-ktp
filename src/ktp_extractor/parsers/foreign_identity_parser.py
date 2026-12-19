"""Observed foreign identity fields, with original OCR sources."""
import re

from .field_extractor import Candidate
from .passport_dates import parse_passport_date

LICENCE_TITLE = re.compile(r'\b(?:HEAVY\s+VEHICLE\s+)?DRIVER(?:[\x27’]S)?\s+LICEN[CS]E\b', re.I)
NSW_HEADER = re.compile(r'^NEW\s+SOUTH\s+WALES\s*,?\s*AUSTRALIAS?\b', re.I)
VIC_HEADER = re.compile(r'^VICTORIA\s*,?\s*AUSTRALIA\b', re.I)
SG_HEADER = re.compile(r'^REPUBLIC\s+OF\s+SINGAPORE\b', re.I)
HK_HEADER = re.compile(r'\bHONG\s+KONG\s+(?:PERMANENT\s+)?IDENTITY\s+CARD\b', re.I)
SG_NUMBER = r'IDENTITY\s+CARD\s+(?:NO\.?|NUMBER)'
BOUNDARY = re.compile(r'^(?:CARD\s+NUMBER|LICEN[CS]E\s+(?:CLASS|NO\.?|NUMBER|TYPE|EXPIRY)|CONDITIONS|'
    r'DATE\s+OF\s+BIRTH|COUNTRY\s+OF\s+BIRTH|EXPIRY\s+DATE|NAME|RACE|SEX|IDENTITY\s+CARD)\b', re.I)
LATIN_NAME = re.compile(r"[A-Za-z]+(?:[ .,'’()-]+[A-Za-z]+)*")


def _mandarin_layout(rows):
    """Recognize this card's three-part Latin name/date/right-hand ID layout."""
    if any(re.match(r'^(?:PROVINSI|KARTU\s+TANDA|SURAT\s+IZIN|PASSPORT|PASPOR)\b', row.text, re.I) for row in rows[:8]):
        return []
    fragments = [f for row in rows for f in row.fragments if f.box]
    numbers = [f for f in fragments if re.fullmatch(r'[A-Z][12][0-9]{8}', f.text)]
    matches = []
    for number in numbers:
        for row in rows:
            if not row.box or not LATIN_NAME.fullmatch(row.text) or not 2 <= len(row.text.split()) <= 5:
                continue
            height = max(row.height, number.height)
            if not (3 * height <= number.box[1] - row.box[3] <= 12 * height
                    and 0 <= number.box[0] - row.box[2] <= 6 * height):
                continue
            context = [f for f in fragments if row.box[3] < f.box[1] < number.box[1]
                       and f.box[2] < number.box[0] and re.search(r'[0-9]{4}', f.text)]
            if context:
                matches.append((number, row, context))
    return matches


def foreign_identity_type(rows):
    texts = [fragment.text for row in rows[:8] for fragment in row.fragments]
    if any(SG_HEADER.match(text) for text in texts) and any(re.match(SG_NUMBER, text, re.I) for text in texts):
        return 'ktp_sg'
    if any(HK_HEADER.search(text) for text in texts):
        return 'identity_hk'
    if any(LICENCE_TITLE.search(text) for text in texts):
        if any(NSW_HEADER.match(text) for text in texts):
            return 'sim_au_nsw'
        if any(VIC_HEADER.match(text) for text in texts):
            return 'sim_au_vic'
    if _mandarin_layout(rows):
        return 'ktp_zh'
    return None


def _nearby_value(fragments, anchor):
    if not anchor.box:
        return None
    choices, blockers = [], []
    for fragment in fragments:
        if fragment.source == anchor.source or not fragment.box:
            continue
        overlap = min(anchor.box[3], fragment.box[3]) - max(anchor.box[1], fragment.box[1])
        right = fragment.box[0] - anchor.box[2]
        same_row = overlap >= .25 * min(anchor.height, fragment.height) and 0 <= right <= 6 * anchor.height
        gap = fragment.box[1] - anchor.box[3]
        below = (-.25 * anchor.height <= gap <= 3 * max(anchor.height, fragment.height)
                 and abs(fragment.box[0] - anchor.box[0]) <= max(3 * anchor.height, .5 * (anchor.box[2]-anchor.box[0])))
        if not (same_row or below):
            continue
        if BOUNDARY.match(fragment.text):
            if below:
                blockers.append(fragment.box[1])
        else:
            choices.append((not same_row, fragment.box[1], fragment))
    choices.sort(key=lambda item: item[:2])
    if choices and (not blockers or choices[0][1] < min(blockers)):
        return choices[0][2]
    return None


def _licence_names(fragments, header):
    """Join adjacent name observations below the state header, before addresses."""
    pending = sorted([f for f in fragments
        if f.box and -.25 * min(header.height,f.height) <= f.box[1]-header.box[3] <= 2.5*max(header.height,f.height)
        and LATIN_NAME.fullmatch(f.text) and not BOUNDARY.match(f.text)], key=lambda f:(f.box[1],f.box[0]))
    names = []
    while pending:
        pieces = [pending.pop(0)]
        while True:
            previous = pieces[-1]
            following = [f for f in pending
                if f.box[1] > previous.box[1]
                and -.25 * min(previous.height,f.height) <= f.box[1]-previous.box[3] <= 1.5*max(previous.height,f.height)
                and abs(f.box[0]-previous.box[0]) <= max(previous.height,f.height)]
            if not following:
                break
            selected = min(following,key=lambda f:f.box[1])
            pieces.append(selected); pending.remove(selected)
        sources = [f.source for f in pieces]
        names.append(Candidate(' '.join(f.text for f in pieces),
            sorted({header.source,*sources}), 'spatial', value_sources=sources))
    return names


def extract_foreign_candidates(rows, kind):
    if kind == 'identity_hk':
        from ktp_extractor.models.document_types import valid_identifier
        fragments = [fragment for row in rows for fragment in row.fragments]
        candidates = {}
        headers = [f for f in fragments if f.box and HK_HEADER.search(f.text)]
        if len(headers) != 1:
            return candidates
        header = headers[0]
        for fragment in fragments:
            if (fragment.box and valid_identifier(fragment.text, kind)
                    and fragment.box[1] > header.box[3]
                    and fragment.box[0] >= (header.box[0]+header.box[2])/2):
                candidates.setdefault('nik', []).append(Candidate(fragment.text,
                    sorted({header.source,fragment.source}), 'spatial', value_sources=[fragment.source]))
            if (fragment.box and 0 <= fragment.box[1]-header.box[3] <= 3*max(header.height,fragment.height)
                    and LATIN_NAME.fullmatch(fragment.text) and not BOUNDARY.match(fragment.text)):
                candidates.setdefault('nama_lengkap', []).append(Candidate(fragment.text,
                    sorted({header.source,fragment.source}), 'spatial', value_sources=[fragment.source]))
        return candidates
    if kind == 'ktp_zh':
        candidates = {}
        for number, name_row, context in _mandarin_layout(rows):
            name_sources = [f.source for f in name_row.fragments]
            sources = sorted(set([number.source, *name_sources, *[f.source for f in context]]))
            candidates.setdefault('nik', []).append(Candidate(number.text, sources, 'spatial', value_sources=[number.source]))
            candidates.setdefault('nama_lengkap', []).append(Candidate(name_row.text, sources, 'spatial', value_sources=name_sources))
        return candidates
    fragments = [fragment for row in rows for fragment in row.fragments]
    licence = kind in {'sim_au_nsw','sim_au_vic'}
    labels = (('no_sim', r'LICEN[CS]E\s+(?:NO\.?|NUMBER)'),) if licence else (
        ('nik', SG_NUMBER), ('nama_lengkap', r'NAME'))
    labels += (('tanggal_lahir', r'DATE\s+OF\s+BIRTH'), ('berlaku_hingga', r'(?:EXPIRY\s+DATE|LICEN[CS]E\s+EXPIRY)'))
    candidates = {}
    for anchor in fragments:
        for field, label in labels:
            match = re.match(r'^' + label + r'\s*[:;]?\s*(.*)$', anchor.text, re.I)
            if not match:
                continue
            value, sources, value_sources = match[1].strip(), [anchor.source], [anchor.source]
            observation = None
            if not value:
                observation = _nearby_value(fragments, anchor)
                if observation:
                    value, value_sources = observation.text, [observation.source]
                    sources += value_sources
            if not value:
                continue
            if field == 'nama_lengkap' and observation and LATIN_NAME.fullmatch(value):
                previous = observation
                while True:
                    following = [f for f in fragments if f.box and f.source not in sources
                        and LATIN_NAME.fullmatch(f.text) and not BOUNDARY.match(f.text)
                        and (not observation.text.isupper() or f.text.isupper())
                        and -.25 * previous.height <= f.box[1] - previous.box[3] <= 1.5 * max(f.height, previous.height)
                        and abs(f.box[0] - previous.box[0]) <= previous.height]
                    if not following:
                        break
                    previous = min(following, key=lambda f: f.box[1])
                    value += ' ' + previous.text
                    sources.append(previous.source); value_sources.append(previous.source)
            if field in {'tanggal_lahir', 'berlaku_hingga'}:
                parsed = parse_passport_date(value)
                if parsed is None:
                    continue
                value = parsed if field == 'berlaku_hingga' else '-'.join((parsed[8:10], parsed[5:7], parsed[:4]))
            candidates.setdefault(field, []).append(Candidate(value, sorted(set(sources)), 'exact', value_sources=value_sources))
    if licence:
        pattern = NSW_HEADER if kind == 'sim_au_nsw' else VIC_HEADER
        headers = [f for f in fragments if f.box and pattern.match(f.text)]
        if len(headers) == 1:
            names = _licence_names(fragments, headers[0])
            if names:
                candidates['nama_lengkap'] = names
    return candidates
