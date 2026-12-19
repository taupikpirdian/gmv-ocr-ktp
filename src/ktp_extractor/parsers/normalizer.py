"""Label matching is separate from value normalization. No OCR character repair."""
import re
import unicodedata
from datetime import date


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(" " if ch.isspace() else ch for ch in text
                   if ch.isspace() or not unicodedata.category(ch).startswith("C"))
    return " ".join(text.split())


def normalize_label(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", normalize_text(text).upper())


def normalize_nik(value: str) -> str:
    value = normalize_text(value)
    # Strip boundary noise and printed numeric separators only. Never replace
    # letters with digits, insert missing digits, or truncate an identifier.
    numeric = value.strip(' :*|;,.#÷')
    if re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{2}/[0-9]{6}/[0-9]{4}', numeric):
        return re.sub(r'[./]', '', numeric)
    return re.sub(r'[ .-]', '', numeric) if re.fullmatch(r'[0-9]+(?:[ .-]+[0-9]+)*', numeric) else value


def valid_sim_number(value, document_type='sim') -> bool:
    """Conservative format check; retain observed digits and separators."""
    if not isinstance(value, str):
        return False
    if document_type == 'sim_au_nsw' and re.fullmatch(r'[0-9]{4}[A-Z]{2}', value):
        return True
    if re.fullmatch(r'[0-9]+(?:[ -][0-9]+)*', value) is None:
        return False
    length = len(re.sub(r'[ -]', '', value))
    profile_lengths = {'sim_au_nsw':8, 'sim_au_vic':9}
    return length == profile_lengths[document_type] if document_type in profile_lengths else 10 <= length <= 16


def valid_occupation(value) -> bool:
    """Occupation must contain letters and must never contain numeric data."""
    return (isinstance(value, str) and any(ch.isalpha() for ch in value)
            and not any(ch.isnumeric() for ch in value))


DATE_PATTERN = re.compile(r"(?<![0-9])([0-9]{1,2})[-/.]([0-9]{1,2})[-/.]([0-9]{4})(?![0-9])")


def split_birth(value: str) -> tuple[str | None, date | None, str | None]:
    matches = list(DATE_PATTERN.finditer(value))
    if not matches:
        return value.strip(" ,:") or None, None, "INVALID_DATE_FORMAT"
    place = value[:matches[0].start()].strip(" ,:") or None
    if len(matches) > 1:
        return place, None, "AMBIGUOUS_DATE"
    day, month, year = map(int, matches[0].groups())
    try:
        return place, date(year, month, day), None
    except ValueError:
        return place, None, "INVALID_DATE_FORMAT"


def normalize_simple(field: str, value: str) -> str:
    value = normalize_text(value).strip(" :")
    if field == "jenis_kelamin":
        upper = re.sub(r"\s*-\s*", "-", value.upper())
        if upper == "LAKI LAKI":
            return "LAKI-LAKI"
        return upper
    # Names, addresses, titles and punctuation retain their observed spelling/case.
    return value
