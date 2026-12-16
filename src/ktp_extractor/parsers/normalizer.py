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
    # Joining digit-only OCR tokens changes spacing, never the characters/digit count.
    return re.sub(r"\s+", "", value) if re.fullmatch(r"[0-9\s]+", value) else value


def valid_sim_number(value) -> bool:
    """Conservative format check; retain observed digits and separators."""
    return (isinstance(value, str) and re.fullmatch(r'[0-9]+(?:[ -][0-9]+)*', value) is not None
            and 10 <= len(re.sub(r'[ -]', '', value)) <= 16)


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
