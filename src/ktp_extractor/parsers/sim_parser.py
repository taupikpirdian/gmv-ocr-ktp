"""Deterministic parser for Indonesian SIM (Surat Izin Mengemudi) OCR rows."""
import re
from .field_extractor import Candidate
from .normalizer import DATE_PATTERN
from .spatial_parser import TextRow, can_continue

SIM_TITLE = re.compile(r"\b(?:SURAT\s+IZIN\s+MENGEMUDI|DRIVING\s+LICENSE)\b", re.I)
SIM_NUMBER = re.compile(r"\bNO\.?\s*SIM\b", re.I)

_GENDER_TOKEN = re.compile(r"\b(PRIA|WANITA)\s*$", re.I)
_BARE_NUMBER = re.compile(r"^\s*:?\s*([0-9][0-9 -]{9,24})\s*$")
_RT_RW_IN_ADDR = re.compile(r"\bRT\s*:?\s*(\d{1,3})\s*/\s*(\d{1,3})\b", re.I)
_ISSUANCE_LINE = re.compile(
    r"^([A-Z][A-Z .'-]{1,40}?)\s*,\s*(" + DATE_PATTERN.pattern + r")\s*$",
    re.I,
)
_FOOTER = re.compile(r'\b(?:DIRLANTAS|KAPOLRES|KOMBES|NRP)\b', re.I)

_VALUE = r"\s*[:•;=\-]?\s*(.*)$"
_SIM_LABELS = tuple((name, re.compile(r'^\s*' + label + _VALUE, re.I)) for name, label in (
    ('nama_lengkap', r'(?:NAMA\b|NA[.\s]{1,3})'),
    ('alamat', r'ALAMAT\b'),
    ('birth', r'TEMPAT\s*/\s*TGL\.?\s*LAHIR\b'),
    ('tempat_lahir', r'TEMPAT\b\s*(?:&|DAN\b)?'),
    ('tanggal_lahir', r'[TI]GL\.?\s*LAHIR\b'),
    ('tinggi', r'TINGGI\b'),
    ('pekerjaan', r'PEKERJAAN\b'),
    ('no_sim', r'-?\s*NO\.?\s*SIM\b'),
    ('berlaku_hingga', r'BERLAKU\s*(?:S\s*/?\s*D|HINGGA)\b'),
))


def _standalone_number(text: str) -> str | None:
    match = _BARE_NUMBER.fullmatch(text)
    if match:
        value = match[1].strip()
        if 12 <= len(re.sub(r'[ -]', '', value)) <= 16 and not DATE_PATTERN.search(value):
            return value
    return None


def is_sim_document(rows: list[TextRow]) -> bool:
    """Return True when OCR rows clearly match an Indonesian SIM card."""
    if any(SIM_TITLE.search(row.text) for row in rows[:6]):
        return True
    has_no_sim = any(SIM_NUMBER.search(row.text) for row in rows)
    has_sim_fields = any(
        re.search(r"\b(?:TGL\.?\s*LAHIR|BERLAKU\s*S\s*/?\s*D|TINGGI)\b", row.text, re.I)
        for row in rows
    )
    return has_no_sim and has_sim_fields


def extract_sim_candidates(rows: list[TextRow]) -> dict[str, list[Candidate]]:
    """Extract SIM fields into the shared internal candidate dictionary."""
    candidates: dict[str, list[Candidate]] = {}
    after_expiry = False
    in_footer = False
    i = 0
    while i < len(rows):
        row = rows[i]
        text = row.text.strip()
        sources = row.sources(0, len(row.text))
        if _ISSUANCE_LINE.match(text) or _FOOTER.search(text):
            in_footer = True

        # Extract standalone or trailing PRIA / WANITA gender token.
        gender_match = _GENDER_TOKEN.search(text)
        if gender_match:
            gender_val = "LAKI-LAKI" if gender_match[1].upper() == "PRIA" else "PEREMPUAN"
            candidates.setdefault("jenis_kelamin", []).append(Candidate(gender_val, sources, "exact"))
            if text.upper() == gender_match[1].upper():
                i += 1
                continue
            text = (text[:gender_match.start()] + text[gender_match.end():]).strip(" ,:")

        matched_field = None
        matched_value = None
        for field, pattern in _SIM_LABELS:
            m = pattern.match(text)
            if m:
                matched_field = field
                matched_value = m[1].strip(" :|;")
                break

        if matched_field == "alamat":
            addr_parts = [matched_value] if matched_value else []
            addr_sources = list(sources)
            j = i + 1
            while j < min(i + 4, len(rows)):
                next_text = rows[j].text.strip()
                if any(pat.match(next_text) for _, pat in _SIM_LABELS):
                    break
                if (not can_continue(rows[j-1], rows[j]) or _ISSUANCE_LINE.match(next_text)
                        or _FOOTER.search(next_text) or _standalone_number(next_text)):
                    break
                if _GENDER_TOKEN.fullmatch(next_text):
                    gender_val = "LAKI-LAKI" if next_text.upper() == "PRIA" else "PEREMPUAN"
                    candidates.setdefault("jenis_kelamin", []).append(
                        Candidate(gender_val, rows[j].sources(0, len(rows[j].text)), "exact")
                    )
                    j += 1
                    continue
                addr_parts.append(next_text)
                addr_sources.extend(rows[j].sources(0, len(rows[j].text)))
                j += 1
            full_addr = " ".join(p for p in addr_parts if p).strip()
            if full_addr:
                candidates.setdefault("alamat", []).append(Candidate(full_addr, sorted(set(addr_sources)), "exact"))
                rt_rw = _RT_RW_IN_ADDR.search(full_addr)
                if rt_rw:
                    candidates.setdefault("rt", []).append(Candidate(rt_rw[1], sorted(set(addr_sources)), "regex"))
                    candidates.setdefault("rw", []).append(Candidate(rt_rw[2], sorted(set(addr_sources)), "regex"))
            i = j
            continue

        if matched_field in {"nama_lengkap", "birth", "tempat_lahir", "tanggal_lahir", "pekerjaan", "no_sim", "berlaku_hingga"}:
            # Vision may emit a label and its value as separate observations.
            # Consume only the adjacent row, without crossing another label.
            if not matched_value and i + 1 < len(rows):
                following = rows[i+1]
                value = following.text.strip(' :|;')
                if (can_continue(row, following)
                        and not any(pat.match(value) for _, pat in _SIM_LABELS)
                        and not _GENDER_TOKEN.fullmatch(value)
                        and not _ISSUANCE_LINE.match(value)
                        and (matched_field != 'no_sim' or _standalone_number(value))
                        and (matched_field != 'tanggal_lahir' or DATE_PATTERN.fullmatch(value))):
                    matched_value = value
                    sources = sorted(set(sources + following.sources(0, len(following.text))))
                    i += 1
            if matched_value:
                candidates.setdefault(matched_field, []).append(Candidate(matched_value, sources, "exact"))
            if matched_field == "berlaku_hingga":
                after_expiry = True
            i += 1
            continue

        # A lost label must not hide an otherwise intact number in the personal
        # data block. Never consider header phone numbers or the officer footer.
        number = _standalone_number(text)
        if (not matched_field and not after_expiry and not in_footer and number
                and {'tanggal_lahir', 'pekerjaan'} & candidates.keys()):
            candidates.setdefault('no_sim', []).append(Candidate(number, sources, 'regex'))

        if after_expiry and "tanggal_penerbitan" not in candidates:
            iss_match = _ISSUANCE_LINE.match(text)
            if iss_match:
                candidates.setdefault("tempat_penerbitan", []).append(Candidate(iss_match[1].strip(), sources, "regex"))
                candidates.setdefault("tanggal_penerbitan", []).append(Candidate(iss_match[2].strip(), sources, "regex"))

        i += 1
    return candidates
