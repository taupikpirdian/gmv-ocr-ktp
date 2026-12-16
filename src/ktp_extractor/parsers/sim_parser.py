"""Deterministic parser for Indonesian SIM (Surat Izin Mengemudi) OCR rows."""
import re
from .field_extractor import Candidate
from .normalizer import DATE_PATTERN
from .spatial_parser import TextRow

SIM_TITLE = re.compile(r"\b(?:SURAT\s+IZIN\s+MENGEMUDI|DRIVING\s+LICENSE)\b", re.I)
SIM_NUMBER = re.compile(r"\bNO\.?\s*SIM\b", re.I)

_GENDER_TOKEN = re.compile(r"\b(PRIA|WANITA)\b", re.I)
_RT_RW_IN_ADDR = re.compile(r"\bRT\s*:?\s*(\d{1,3})\s*/\s*(\d{1,3})\b", re.I)
_ISSUANCE_LINE = re.compile(
    r"^([A-Z][A-Z .'-]{1,40}?)\s*,\s*(" + DATE_PATTERN.pattern + r")\s*$",
    re.I,
)

_SIM_LABELS = (
    ("nama_lengkap", re.compile(r"^\s*(?:NAMA|NA[.\s]{1,3})\s*:\s*(.+)$", re.I)),
    ("alamat", re.compile(r"^\s*ALAMAT\s*:\s*(.+)$", re.I)),
    ("tempat_lahir", re.compile(r"^\s*TEMPAT\s*(?:&|DAN)?\s*:\s*(.+)$", re.I)),
    ("tanggal_lahir", re.compile(r"^\s*TGL\.?\s*LAHIR\s*:\s*(.+)$", re.I)),
    ("tinggi", re.compile(r"^\s*TINGGI\s*:\s*(.+)$", re.I)),
    ("pekerjaan", re.compile(r"^\s*PEKERJAAN\s*:\s*(.+)$", re.I)),
    ("no_sim", re.compile(r"^\s*NO\.?\s*SIM\s*:\s*(.+)$", re.I)),
    ("berlaku_hingga", re.compile(r"^\s*BERLAKU\s*(?:S\s*/?\s*D|HINGGA)\s*:?\s*(.+)$", re.I)),
)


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
    i = 0
    while i < len(rows):
        row = rows[i]
        text = row.text.strip()
        sources = row.sources(0, len(row.text))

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

        if matched_field in {"nama_lengkap", "tempat_lahir", "tanggal_lahir", "pekerjaan", "berlaku_hingga"}:
            if matched_value:
                candidates.setdefault(matched_field, []).append(Candidate(matched_value, sources, "exact"))
            if matched_field == "berlaku_hingga":
                after_expiry = True
            i += 1
            continue

        if after_expiry and "tanggal_penerbitan" not in candidates:
            iss_match = _ISSUANCE_LINE.match(text)
            if iss_match:
                candidates.setdefault("tempat_penerbitan", []).append(Candidate(iss_match[1].strip(), sources, "regex"))
                candidates.setdefault("tanggal_penerbitan", []).append(Candidate(iss_match[2].strip(), sources, "regex"))

        i += 1
    return candidates
