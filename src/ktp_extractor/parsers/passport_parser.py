"""Map passport observations within their columns, retaining OCR provenance."""
import re
import unicodedata
from dataclasses import replace

from ktp_extractor.models.document_types import valid_identifier
from .field_extractor import Candidate, extract_candidates
from .other_identity_parser import NUMBER_LABELS, _NUMBER_WORD, PASSPORT_WORD
from .passport_dates import parse_passport_date
from .passport_mrz import corroborate_passport, recover_unlabelled_passport, corroborate_printed_name


_NUMBER_CORE = ('(?:' + NUMBER_LABELS['paspor'] + r'|DOCUMENT\s*(?:NUMBER|NO\.?)|'
                r'PASSAPORTO\s+N\.?|PASSEPORT\s+N(?:[°º.]|O\.?)?|NUMER\s+PASZPO(?:RTU)?\b)')
_NUMBER_SEARCH = re.compile(_NUMBER_CORE, re.I)
_NUMBER = re.compile(r'^' + _NUMBER_CORE + rf'(?:\s*/\s*{_NUMBER_CORE})*\s*[:;]?\s*(.*)$', re.I)
_MERGED_NUMBER = re.compile(r'^TYPE\s+COUNTRY\s+CODE\s+' + _NUMBER_CORE + r'\s*[:;]?\s*(.*)$', re.I)
_SINGLE_NUMBER = re.compile(r'[A-Za-z0-9./-]+(?:\s+[0-9]+)*')
_EXPIRY_CORE = r'(?:DATE\s+OF\s+(?:EXPIRY|EXPIRATION)|(?:EXPIRY|EXPIRATION)\s+DATE|TARIKH\s+TAMAT|BERLAKU\s+HINGGA)'
_EXPIRY = re.compile(r'^' + _EXPIRY_CORE + rf'(?:\s*/\s*{_EXPIRY_CORE})*\b\s*[:;]?\s*(.*)$', re.I)
_GENERIC_NUMBER = re.compile(r'^' + _NUMBER_WORD + r'\s*[:;]?\s*(.*)$', re.I)
_FULL_NAME = re.compile(r'^(?:NAMA(?:\s+LENGKAP)?(?:\s*/\s*(?:FULL\s+)?NAME)?|FULL\s+NAME)\b\s*[:;]?\s*(.*)$', re.I)
_GIVEN_NAME = re.compile(r'^(?:GIVEN\s+N[AO]MES?|OTHER\s+NAMES?|FIRST\s+NAMES?|FORENAMES?|NAME)\b\s*[:;]?\s*(.*)$', re.I)
_SURNAME = re.compile(r'^(?:SURNAME|SUMAME|FAMILY\s+NAME|LAST\s+NAME)\b\s*[:;]?\s*(.*)$', re.I)
_FIELDS = (('nik', _NUMBER), ('berlaku_hingga', _EXPIRY), ('full', _FULL_NAME),
           ('surname', _SURNAME), ('given', _GIVEN_NAME))
_LABEL_TRANSLATION = re.compile(
    r'^(?:\([A-Z0-9]+\)|[\s/.,;()0-9°º-]|NOMS?\b|NOME\b|PR[ÉE]NOMS?\b|NAAM\b|VOORNAMEN\b|'
    r'SURNAME\b|GIVEN\s+NAMES?\b|NAME\b|FULL\s+NAME\b|'
    r'PASSPORT\s+NO\.?|PASSEPORT\s+N(?:O\.?|[°º.])?|NO\.?\s+DU\s+DOCUMENT\b|'
    r'DATE\s+D[\x27’]EXPIRATION\b|DATE\s+OF\s+(?:EXPIRY|EXPIRATION)\b)*$', re.I)
_OTHER_LABEL = re.compile(
    r'^(?:TYPE|JENIS|KOD|COUNTRY|NATIONALITY|WARGANEGARA|KEWARGANEGARAAN|'
    r'DATE|TARIKH|TEMPAT|PLACE|SEX|JANTINA|GENDER|HEIGHT|TINGGI|'
    r'FATHER\b|MOTHER\b|ISSUING|PEJABAT|ALAMAT|ADDRESS|'
    r'NO\.?\s*(?:PENGENALAN|IDENTITY)|NATIONAL\s+ID|IDENTITY|NIK|'
    r'BEARER[\x27’]?S?\s+SIGNATURE|HOLDER[\x27’]?S?\s+SIGNATURE|SIGNATURE|AUTHORITY)\b', re.I)


def _label_ascii(text):
    return ''.join(char for char in unicodedata.normalize('NFKD', text)
                   if not unicodedata.combining(char))


def _field(text):
    text = re.sub(r'^[#*&|:;\s]+', '', text)
    merged = _MERGED_NUMBER.match(text)
    if merged:
        value = merged[1].strip()
        return 'nik', (_number_column_text(value) if value else '')
    expiry = _EXPIRY.match(text)
    if expiry:
        value = expiry[1].strip()
        if _LABEL_TRANSLATION.fullmatch(_label_ascii(value)):
            value = ''
        return 'berlaku_hingga', value
    if _OTHER_LABEL.match(text) and not _NUMBER_SEARCH.search(text):
        return None
    # Only explicit language separators introduce another label spelling.
    # Never search freely inside a person's name or an identifier value.
    separators = r'/|[.;]\s+'
    if re.search(r'\b(?:TYPE|TIPO|COUNTRY|CODE|CODICE)\b', text, re.I):
        separators = r'/|[.,;]\s+'
    starts = [0] + [match.end() for match in re.finditer(separators, text)]
    for start in starts:
        label_text = re.sub(r'^\s*[0-9]{1,2}[.)]?\s+', '', text[start:].lstrip())
        for name, pattern in _FIELDS:
            match = pattern.match(label_text)
            if match:
                value = match[1].strip()
                if name in {'full', 'given', 'surname'} and '/' in value and not value.startswith('/'):
                    # An OCR-damaged first translation must not hide a complete
                    # English label after the explicit language separator.
                    continue
                translated_tail = value.startswith(('/', '.', '(')) or (
                    name == 'nik' and not any(char.isdigit() for char in value))
                truncated_number_label = (name == 'nik' and value.startswith(('/', '.'))
                    and not any(char.isdigit() for char in value))
                if truncated_number_label or translated_tail and _LABEL_TRANSLATION.fullmatch(_label_ascii(value)):
                    value = ''
                return name, value
    match = _GENERIC_NUMBER.match(text)
    if match and (not match[1].strip() or valid_identifier(match[1].strip(), 'paspor')):
        return 'nik', match[1].strip()
    return None


def _boundary(text):
    return (_field(text) is not None or _OTHER_LABEL.match(text)
            or re.fullmatch(PASSPORT_WORD + r'\s*/?', text, re.I))


def _plausible(text, field):
    if '<' in text or _value_boundary(text, field):
        return False
    if field == 'berlaku_hingga':
        return parse_passport_date(text) is not None or re.fullmatch(r'[0-9]{1,2}.+[0-9]{4}', text.strip()) is not None
    if field == 'nik':
        return any(char in '0123456789' for char in text)
    text = _printed_name(text)
    return (any(char.isalpha() for char in text) and all(char.isalpha() or char.isspace()
            or unicodedata.category(char).startswith('M') or char in ".,'’()-" for char in text))


def _printed_name(text):
    prefix, separator, latin = text.rpartition('/')
    if separator and len(prefix.strip()) <= 4 and re.fullmatch(r"[A-Za-z .,'’()-]+", latin.strip()):
        return latin.strip()
    return text


def _value_boundary(text, field):
    found = _field(text)
    # A separate name value can itself start with a label word. The preceding
    # label owns this observation when it has no explicit label punctuation.
    if (field in {'full', 'given', 'surname'} and found and found[0] == field and found[1].strip()
            and not re.search(r'[:;/]', text)):
        return False
    return _boundary(text)


def _row_value(fragments, start, field, right_limit=None):
    """Join adjacent observations only, stopping at labels and column gutters."""
    pieces = []
    for fragment in fragments[start:]:
        if (right_limit is not None and fragment.box and fragment.box[0] >= right_limit
                or _value_boundary(fragment.text, field) or '<' in fragment.text):
            break
        if pieces and fragment.box and pieces[-1].box:
            if fragment.height > 3 * pieces[-1].height:
                break
            gap = fragment.box[0] - pieces[-1].box[2]
            if gap > 1.5 * max(fragment.height, pieces[-1].height):
                break
        pieces.append(fragment)
    if not pieces:
        return None
    value = ' '.join(fragment.text for fragment in pieces).strip()
    if not _plausible(value, field):
        return None
    return value, [fragment.source for fragment in pieces]


def _adjacent_value(rows, row_index, fragment_index, field, anchor=None):
    row = rows[row_index]
    anchor = anchor or row.fragments[fragment_index]
    if _MERGED_NUMBER.match(anchor.text):
        return _merged_number_below(rows, row_index, anchor)
    right_limit = None
    if anchor.box:
        right_limit = next((fragment.box[0] for fragment in row.fragments[fragment_index + 1:]
                            if fragment.box and _boundary(fragment.text)), None)
        if fragment_index + 1 < len(row.fragments):
            following = row.fragments[fragment_index + 1]
            if following.box and following.box[0] - anchor.box[2] <= 3 * anchor.height:
                value = _row_value(row.fragments, fragment_index + 1, field, right_limit)
                if value:
                    return value
    if anchor.box is None:
        if row_index + 1 < len(rows):
            return _row_value(rows[row_index + 1].fragments, 0, field)
        return None
    tolerance = max(2 * anchor.height, .5 * (anchor.box[2] - anchor.box[0]))
    choices, blockers = [], []
    # Use each fragment's coordinates, even if another tall observation makes
    # its reconstructed row sort above the label.
    for following_row in rows:
        for start, fragment in enumerate(following_row.fragments):
            if fragment.source == anchor.source or fragment.box is None or fragment.height > 4 * anchor.height:
                continue
            gap = fragment.box[1] - anchor.box[3]
            if not -.25 * anchor.height <= gap <= 2.5 * max(anchor.height, fragment.height):
                continue
            if abs(fragment.box[0] - anchor.box[0]) > tolerance or (right_limit is not None and fragment.box[0] >= right_limit):
                continue
            if _value_boundary(fragment.text, field):
                blockers.append(fragment.box[1])
                continue
            value = _row_value(following_row.fragments, start, field, right_limit)
            if value:
                choices.append((fragment.box[1], abs(fragment.box[0] - anchor.box[0]), value))
    for top, _, value in sorted(choices, key=lambda item: (item[0], item[1])):
        if not blockers or top < min(blockers):
            return value
    return None


def _number_anchor(fragment, field):
    if field != 'nik' or fragment.box is None or _MERGED_NUMBER.match(fragment.text):
        return fragment
    match = _NUMBER_SEARCH.search(fragment.text)
    if match and re.search(r'\b(?:TYPE|TIPO|COUNTRY|CODE|CODICE)\b', fragment.text[:match.start()], re.I):
        left, top, right, bottom = fragment.box
        # This estimate only guides column association. Original OCR boxes and
        # source indices are retained; no text or confidence is synthesized.
        left += (right - left) * match.start() / len(fragment.text)
        return replace(fragment, box=(left, top, right, bottom))
    return fragment


def _joined_label(row, index):
    first = row.fragments[index]
    split_name = re.fullmatch(r'NAMA\s+L[A-Z]*', first.text, re.I)
    if not split_name and first.text.strip().lower() not in {'pass', 'passp', 'passpor', 'passport', 'no. pass', 'no pass'}:
        return None
    if first.box is None or index + 1 >= len(row.fragments):
        return None
    second = row.fragments[index + 1]
    if second.box is None or second.box[0] - first.box[2] > 4 * max(first.height, second.height):
        return None
    if split_name:
        found = _field(second.text)
        if found != ('full', ''):
            return None
        box = (first.box[0], min(first.box[1], second.box[1]), second.box[2], max(first.box[3], second.box[3]))
        return found, replace(first, text=first.text + ' ' + second.text, box=box), [first.source, second.source]
    for text in (first.text + ' ' + second.text, first.text + second.text):
        found = _field(text)
        if found and not found[1]:
            box = (first.box[0], min(first.box[1], second.box[1]), second.box[2], max(first.box[3], second.box[3]))
            return found, replace(first, text=text, box=box), [first.source, second.source]
    return None


def _number_column_text(text):
    metadata = re.match(r'^[A-Za-z]{1,2}\s+[A-Za-z]{3}\s+(.+)$', text)
    value = metadata[1] if metadata else text
    if metadata is None and _SINGLE_NUMBER.fullmatch(value) is None:
        return None
    # Multiple complete alphanumeric IDs under a merged header are ambiguous.
    mixed_tokens = [token for token in value.split() if any(char.isalpha() for char in token)
                    and any(char.isdigit() for char in token)]
    if len(mixed_tokens) > 1 or not valid_identifier(value, 'paspor'):
        return None
    return value


def _merged_number_below(rows, row_index, anchor):
    """Resolve the explicit Type/Country Code/Passport No header as three columns."""
    if anchor.box is None:
        return None
    for row in rows[row_index + 1:]:
        if row.box is None:
            return None
        gap = row.box[1] - anchor.box[3]
        if gap > 2 * max(anchor.height, row.height):
            break
        if gap < -.25 * anchor.height:
            continue
        fragments = [fragment for fragment in row.fragments if fragment.box
            and anchor.box[0] - anchor.height <= fragment.box[0] <= anchor.box[2] + 2 * anchor.height]
        if not fragments:
            continue
        if any(_boundary(fragment.text) for fragment in fragments):
            break
        text = ' '.join(fragment.text for fragment in fragments)
        metadata = re.match(r'^[A-Za-z]{1,2}\s+[A-Za-z]{3}\s+(.+)$', text)
        if metadata:
            value = _number_column_text(text)
            if value is None:
                return None
            start = metadata.start(1)
            sources, offset = [], 0
            for fragment in fragments:
                if offset + len(fragment.text) > start:
                    sources.append(fragment.source)
                offset += len(fragment.text) + 1
            return value, sources
        choices = [(fragment.text, [fragment.source]) for fragment in fragments
                   if valid_identifier(fragment.text, 'paspor') and _SINGLE_NUMBER.fullmatch(fragment.text)]
        return choices[0] if len(choices) == 1 else None
    return None


def _combine(given, surname):
    return Candidate(given.value + ' ' + surname.value,
        sorted(set(given.sources + surname.sources)), 'exact',
        value_sources=sorted(set(given.value_sources + surname.value_sources)))


def _recover_indonesian_layout(rows, candidates):
    """Use the observed P/IDN/number and name/nationality/birth layout.

    This fallback never needs a complete MRZ and never supplies missing digits.
    All six independent printed observations must occupy their own columns.
    """
    if candidates.get('nik') and candidates.get('nama_lengkap'):
        return
    fragments = [f for row in rows for f in row.fragments if f.box]
    countries = [f for f in fragments if f.text == 'IDN']
    if len(countries) != 1:
        return
    country = countries[0]

    def same_band(left, right):
        return min(left.box[3],right.box[3])-max(left.box[1],right.box[1]) >= .25*min(left.height,right.height)

    types = [f for f in fragments if f.text == 'P' and same_band(f,country)
             and 0 <= country.box[0]-f.box[2] <= 8*max(f.height,country.height)]
    numbers = [f for f in fragments if re.fullmatch(r'[A-Z]\s*[0-9]{7}',f.text)
               and same_band(f,country) and 0 <= f.box[0]-country.box[2] <= 8*max(f.height,country.height)]
    existing = {re.sub(r'\s+', '', candidate.value).upper() for candidate in candidates.get('nik', [])}
    if existing:
        if len(existing) != 1:
            return
        numbers = [f for f in numbers if re.sub(r'\s+', '', f.text).upper() in existing]
    records = []
    for kind in types:
        for name in fragments:
            if (not _plausible(name.text,'full')
                    or abs(name.box[0]-kind.box[0]) > 2*name.height
                    or not -.25*min(kind.height,name.height) <= name.box[1]-kind.box[3] <= 3.5*max(kind.height,name.height)):
                continue
            for nationality in fragments:
                if (nationality.text != 'INDONESIA'
                        or abs(nationality.box[0]-name.box[0]) > 2*name.height
                        or not 0 <= nationality.box[1]-name.box[3] <= 3*max(name.height,nationality.height)):
                    continue
                for birth in fragments:
                    if (parse_passport_date(birth.text)
                            and abs(birth.box[0]-nationality.box[0]) <= 2*birth.height
                            and 0 <= birth.box[1]-nationality.box[3] <= 3*max(birth.height,nationality.height)):
                        for number in numbers:
                            sources = sorted({f.source for f in (kind,country,number,name,nationality,birth)})
                            records.append((number,name,sources))
    if not records:
        return
    if not candidates.get('nik'):
        candidates['nik'] = [Candidate(number.text,sources,'spatial',value_sources=[number.source])
                             for number,_,sources in records]
    if not candidates.get('nama_lengkap'):
        candidates['nama_lengkap'] = [Candidate(name.text,sources,'spatial',value_sources=[name.source])
                                      for _,name,sources in records]


def extract_passport_candidates(rows, fuzzy_threshold):
    candidates, warnings, _ = extract_candidates(rows, fuzzy_threshold)
    # KTP-oriented recovery and full-row matches cannot select passport IDs or
    # names. Use only anchored labels within individual OCR observations.
    candidates.pop('nik', None)
    candidates.pop('nama_lengkap', None)
    candidates.pop('berlaku_hingga', None)
    names = {'full': [], 'given': [], 'surname': []}
    consumed_values = set()
    for row_index, row in enumerate(rows):
        for fragment_index, fragment in enumerate(row.fragments):
            if fragment.source in consumed_values:
                continue
            found = _field(fragment.text)
            label_sources = [fragment.source]
            joined = _joined_label(row, fragment_index)
            if joined:
                found, fragment, label_sources = joined
                consumed_values.update(label_sources[1:])
            if found is None:
                continue
            field, value = found
            if value and (value.startswith('/') or field == 'nik' and not valid_identifier(value, 'paspor')):
                adjacent = _adjacent_value(rows, row_index, fragment_index, field, _number_anchor(fragment, field))
                if adjacent and (field != 'nik' or valid_identifier(adjacent[0], 'paspor')):
                    value = ''
            sources = label_sources
            value_sources = sources[:]
            if not value:
                adjacent = _adjacent_value(rows, row_index, fragment_index, field, _number_anchor(fragment, field))
                if adjacent is None:
                    continue
                value, value_sources = adjacent
                sources = sorted(set(sources + value_sources))
                consumed_values.update(value_sources)
            if field in names:
                value = _printed_name(value)
            if field in names and not (any(char.isalpha() for char in value) and all(
                    char.isalpha() or char.isspace() or unicodedata.category(char).startswith('M')
                    or char in ".,'’()-" for char in value)):
                continue
            candidate = Candidate(value, sources, 'exact', value_sources=value_sources)
            if field in {'nik', 'berlaku_hingga'}:
                candidates.setdefault(field, []).append(candidate)
            else:
                names[field].append(candidate)
    full_names = names['full'][:]
    if names['given'] and names['surname']:
        full_names.extend(_combine(given, surname)
                          for given in names['given'] for surname in names['surname'])
    elif not full_names:
        full_names.extend(names['given'])
    if full_names:
        candidates['nama_lengkap'] = full_names
    _recover_indonesian_layout(rows, candidates)
    recover_unlabelled_passport(rows, candidates)
    corroborate_passport(rows, candidates)
    corroborate_printed_name(rows, candidates)
    return candidates, [(code, field) for code, field in warnings
                        if field not in {'nik', 'nama_lengkap', 'berlaku_hingga'}]
