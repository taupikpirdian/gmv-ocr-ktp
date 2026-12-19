"""Business cards have a name, but never require an identity number."""
import re

from .field_extractor import Candidate
from .other_identity_parser import NAME_LABEL, NON_IDENTITY_TITLE, TITLES
from .sim_parser import is_sim_document
from .spatial_parser import can_continue


CARD_TITLE = re.compile(r'^(?:KARTU\s+NAMA|BUSINESS\s+CARD|NAME\s+CARD)\b', re.I)
EMAIL = re.compile(r'\b[^\s@]+@[^\s@]+\.[^\s@]+\b')
PHONE = re.compile(r'^(?:TELP\.?|TELEPON|PHONE|MOBILE|HP|WA|WHATSAPP)\b\s*[:.]?\s*\+?[0-9][0-9 ()-]{5,}', re.I)
LABELS = (
    ('nama_lengkap', NAME_LABEL),
    ('alamat', re.compile(r'^(?:ALAMAT|ADDRESS)\b\s*[:;]?\s*(.*)$', re.I)),
    ('pekerjaan', re.compile(r'^(?:PEKERJAAN|JABATAN|POSITION|TITLE)\b\s*[:;]?\s*(.*)$', re.I)),
)


def is_business_card(rows):
    if any(NON_IDENTITY_TITLE.match(row.text.strip()) for row in rows[:5]):
        return False
    if is_sim_document(rows) or any(
            pattern.search(row.text.strip()) for pattern in TITLES.values() for row in rows[:8]):
        return False
    if any(re.match(r'^(?:PROVINSI|KARTU TANDA PENDUDUK|NIK)\b', row.text, re.I) for row in rows[:8]):
        return False
    if any(CARD_TITLE.match(row.text.strip()) for row in rows[:5]):
        return True
    # A readable name plus both contact channels is evidence for an untitled
    # business card; a missing NIK alone never changes the document kind.
    return (any(NAME_LABEL.match(row.text.strip()) for row in rows)
            and any(EMAIL.search(row.text) for row in rows)
            and any(PHONE.match(row.text.strip()) for row in rows))


def extract_business_card_candidates(rows):
    candidates = {}
    for index, row in enumerate(rows):
        if CARD_TITLE.match(row.text.strip()):
            continue
        for field, pattern in LABELS:
            match = pattern.match(row.text.strip())
            if match is None:
                continue
            value = match[1].strip()
            sources = row.sources(0, len(row.text))
            value_sources = row.sources(match.start(1), match.end(1)) if value else []
            if not value and index + 1 < len(rows):
                following = rows[index + 1]
                text = following.text.strip()
                if (can_continue(row, following) and not CARD_TITLE.match(text)
                        and not any(label.match(text) for _, label in LABELS)
                        and not PHONE.match(text) and not EMAIL.search(text)):
                    value = text
                    value_sources = following.sources(0, len(following.text))
                    sources = sorted(set(sources + value_sources))
            if value:
                candidates.setdefault(field, []).append(Candidate(value, sources, 'exact',
                    value_sources=value_sources))
            break
    return candidates, []
