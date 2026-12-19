"""Explicit labelled residence permit, passport and NPWP observations."""
import re

from .field_extractor import Candidate, extract_candidates
from .spatial_parser import can_continue


PASSPORT_WORD = r'(?:PASPOR|PASSPOR|PASPORT|PASSPORT)'
TITLES = {
    'e_kitap': re.compile(r'^(?:E[ -]?)?KITAP\b|^KARTU\s+IZIN\s+TINGGAL\s+TETAP\b|^PERMANENT\s+STAY\s+PERMIT\b', re.I),
    'kitas': re.compile(r'^(?:E[ -]?)?KITAS\b|^(?:KARTU\s+)?IZIN\s+TINGGAL\s+TERBATAS\b|^(?:LIMITED|TEMPORARY)\s+STAY\s+PERMIT\b', re.I),
    'paspor': re.compile(r'^' + PASSPORT_WORD + r'\b', re.I),
    'npwp': re.compile(r'^(?:NPWP\b|NOMOR\s+POKOK\s+WAJIB\s+PAJAK\b)', re.I),
}
_NUMBER_WORD = r'(?:NOMOR|NUMBER|NO)\b\.?'
NIORA_LABEL = rf'(?:{_NUMBER_WORD}\s*)?NIORA\b'
NUMBER_LABELS = {
    'e_kitap': rf'(?:{_NUMBER_WORD}\s*(?:E[ -]?)?KITAP\b|(?:E[ -]?)?KITAP\s*{_NUMBER_WORD}|{_NUMBER_WORD}\s*(?:IZIN\s+TINGGAL|PERMIT)\b|{NIORA_LABEL})',
    'kitas': rf'(?:{_NUMBER_WORD}\s*(?:E[ -]?)?KITAS\b|(?:E[ -]?)?KITAS\s*{_NUMBER_WORD}|{_NUMBER_WORD}\s*(?:IZIN\s+TINGGAL|PERMIT)\b|{NIORA_LABEL})',
    'paspor': rf'(?:{_NUMBER_WORD}\s*{PASSPORT_WORD}\b|{PASSPORT_WORD}\s*{_NUMBER_WORD})',
    'npwp': rf'(?:{_NUMBER_WORD}\s*)?NPWP\b',
}
NAME_LABEL = re.compile(r'^(?:NAMA(?:\s+LENGKAP)?(?:\s*/\s*(?:FULL\s+)?NAME)?|(?:FULL\s+)?NAME)\b\s*[:;]?\s*(.*)$', re.I)
NON_IDENTITY_TITLE = re.compile(r'^(?:INVOICE|FAKTUR|KARTU KELUARGA|SURAT KETERANGAN|REKENING)(?:\s|$)', re.I)


def other_document_type(rows):
    # A tax number printed on an invoice does not turn it into an NPWP card.
    if any(NON_IDENTITY_TITLE.match(row.text.strip()) for row in rows[:5]):
        return None
    kinds = set()
    for kind, pattern in TITLES.items():
        texts = [row.text.strip() for row in rows[:8]]
        if kind == 'paspor':
            texts.extend(fragment.text for row in rows[:8] for fragment in row.fragments)
        if any(pattern.search(text) and
               (kind == 'npwp' or not re.match(NUMBER_LABELS[kind], text, re.I)) for text in texts):
            kinds.add(kind)
    return next(iter(kinds)) if len(kinds) == 1 else None


def extract_other_candidates(rows, kind, fuzzy_threshold):
    if kind == 'paspor':
        from .passport_parser import extract_passport_candidates
        return extract_passport_candidates(rows, fuzzy_threshold)
    candidates, warnings, _ = extract_candidates(rows, fuzzy_threshold)
    # NIK recovery is KTP-specific; only explicit document-number labels qualify.
    candidates.pop('nik', None)
    number_label = (NUMBER_LABELS[kind] if kind == 'npwp' else
                    rf'(?:{NUMBER_LABELS[kind]}|{_NUMBER_WORD})')
    number = re.compile(r'^' + number_label + rf'(?:\s*/\s*{number_label})*\s*[:;]?\s*(.*)$', re.I)

    def label(text):
        return (number.match(text) or NAME_LABEL.match(text)
                or re.match(r'^(?:ALAMAT|ADDRESS|TEMPAT|TANGGAL|DATE|KEWARGANEGARAAN|NATIONALITY)\b', text, re.I)
                or any(pattern.search(text) for pattern in TITLES.values()))

    explicit_names = []
    for index, row in enumerate(rows):
        text = row.text.strip()
        # Residence permits can also print a passport number. It is a secondary
        # reference, so it must not compete with NIORA for the shared NIK column.
        if kind in {'e_kitap', 'kitas'} and any(
                re.match(NUMBER_LABELS[secondary], text, re.I) for secondary in ('paspor', 'npwp')):
            continue
        match = number.match(text)
        field = 'nik'
        if match is None:
            match = NAME_LABEL.match(text)
            field = 'nama_lengkap'
        if match is None:
            continue
        value = match[1].strip()
        sources = row.sources(0, len(row.text))
        value_sources = row.sources(match.start(1), match.end(1)) if value else []
        if not value and index + 1 < len(rows):
            following = rows[index + 1]
            if can_continue(row, following) and not label(following.text.strip()):
                value = following.text.strip()
                value_sources = following.sources(0, len(following.text))
                sources = sorted(set(sources + value_sources))
        if value:
            candidate = Candidate(value, sources, 'exact', value_sources=value_sources)
            if field == 'nik':
                candidates.setdefault(field, []).append(candidate)
            else:
                explicit_names.append(candidate)
    if explicit_names:
        candidates['nama_lengkap'] = explicit_names
    if kind == 'npwp' and not candidates.get('nama_lengkap'):
        from .npwp_parser import unlabelled_npwp_names
        explicit_names = unlabelled_npwp_names(rows, candidates.get('nik', []))
        if explicit_names:
            candidates['nama_lengkap'] = explicit_names
    warnings = [(code, field) for code, field in warnings
                if field != 'nik' and not (field == 'nama_lengkap' and explicit_names)]
    return candidates, warnings
