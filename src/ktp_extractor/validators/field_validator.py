"""Basic offline checks only; never repair identifiers or map identity data."""
from datetime import date, datetime
import re
import unicodedata
from ktp_extractor.models.validation_result import FieldValidationResult, ValidationIssue
from ktp_extractor.parsers.field_labels import COMPILED
from ktp_extractor.parsers.normalizer import valid_sim_number, valid_occupation
from .validation_rules import ValidationRules
from ktp_extractor.models.document_types import SHARED_NIK_TYPES, valid_identifier

TEXT_FIELDS = frozenset({"nama_lengkap", "tempat_lahir", "alamat", "kelurahan_desa", "kecamatan",
                         "kabupaten_kota", "provinsi", "pekerjaan", "tempat_penerbitan"})
CHECKED_FIELDS = TEXT_FIELDS | {"nik", "no_sim", "tanggal_lahir", "tanggal_penerbitan", "jenis_kelamin", "rt", "rw", "kewarganegaraan"}


def present(value) -> bool:
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def contains_controls(value: str, multiline: bool = False) -> bool:
    return any(unicodedata.category(ch).startswith("C") and not (multiline and ch in "\r\n") for ch in value)


def label_contamination(value: str, address: bool = False) -> bool:
    if address and re.fullmatch(r"\s*ALAMAT\s*:?\s*", value, re.I):
        return True
    return any(value[m.end():].lstrip().startswith(":") for pattern in COMPILED.values()
               for m in pattern.finditer(value))


class FieldValidator:
    def __init__(self, rules: ValidationRules, reference_date: date, document_type: str = 'ktp'):
        self.rules = rules
        self.reference_date = reference_date
        self.document_type = document_type

    def review_for(self, name: str, status: str) -> bool:
        if name in self.rules.priority_fields:
            return status in {"invalid", "ambiguous", "missing", "unchecked"}
        return {"invalid": self.rules.review.invalid_optional_field,
                "ambiguous": self.rules.review.ambiguous_optional_field,
                "missing": self.rules.review.missing_optional_field}.get(status, False)

    def validate(self, name: str, value, source_codes: set[str] | None = None,
                 candidates: list | None = None) -> tuple[FieldValidationResult, object]:
        source_codes = source_codes or set()
        candidates = candidates or []
        issues = []
        status = "valid"
        normalized = value

        def issue(code: str, state: str, severity: str = "ERROR") -> None:
            nonlocal status
            status = state
            issues.append(ValidationIssue(code, name, severity, self.review_for(name, state)))

        distinct = {(type(v).__name__, str(v)) for v in candidates}
        ambiguous = source_codes & {"MULTIPLE_FIELD_CANDIDATES", "AMBIGUOUS_NIK", "AMBIGUOUS_DATE"}
        if len(distinct) > 1 or ambiguous:
            code = ("AMBIGUOUS_NIK" if name == "nik" else "AMBIGUOUS_DATE" if name in {"tanggal_lahir", "tanggal_penerbitan"}
                    else "MULTIPLE_FIELD_CANDIDATES")
            if name == "nik" and self.document_type not in SHARED_NIK_TYPES and isinstance(value, str):
                if len(value) != 16:
                    issue("INVALID_NIK_LENGTH", "invalid")
                if not re.fullmatch(r"[0-9]+", value):
                    issue("INVALID_NIK_CHARACTERS", "invalid")
            issue(code, "ambiguous", "WARNING")
            return FieldValidationResult(status, issues=issues), value
        if name in {"tanggal_lahir", "tanggal_penerbitan"} and "INVALID_DATE_FORMAT" in source_codes and not present(value):
            code = "INVALID_DATE_FORMAT"
            if len(candidates) == 1 and isinstance(candidates[0], str):
                observed = re.fullmatch(r"([0-9]{1,2})[-/.]([0-9]{1,2})[-/.]([0-9]{4})", candidates[0])
                if observed:
                    day, month, year = map(int, observed.groups())
                    try:
                        date(year, month, day)
                    except ValueError:
                        code = "INVALID_CALENDAR_DATE"
            issue(code, "invalid")
            return FieldValidationResult(status, issues=issues), value
        if name == "nik" and "INVALID_NIK_FORMAT" in source_codes and not present(value):
            issue("INVALID_NIK_FORMAT", "invalid")
            return FieldValidationResult(status, issues=issues), value
        if not present(value):
            code = "FIELD_REQUIRED_FOR_REVIEW" if name in self.rules.priority_fields else "FIELD_NOT_FOUND"
            issue(code, "missing", "WARNING" if self.review_for(name, "missing") else "INFO")
            return FieldValidationResult(status, issues=issues), value
        if name not in CHECKED_FIELDS or name not in self.rules.priority_fields+self.rules.optional_fields:
            return FieldValidationResult("unchecked"), value
        if name in {"tanggal_lahir", "tanggal_penerbitan"}:
            if name == "tanggal_penerbitan" and isinstance(value, str):
                from ktp_extractor.parsers.normalizer import split_birth
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    _, observed, _ = split_birth(value)
                    if observed is not None:value = observed
            if isinstance(value, date) and not isinstance(value, datetime):
                parsed = value
            elif isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                try:
                    parsed = date.fromisoformat(value)
                except ValueError:
                    issue("INVALID_CALENDAR_DATE", "invalid")
                    return FieldValidationResult(status, issues=issues), value
            else:
                issue("INVALID_DATE_FORMAT", "invalid")
                return FieldValidationResult(status, issues=issues), value
            if name == "tanggal_lahir" and parsed > self.reference_date:
                issue("FUTURE_BIRTH_DATE", "invalid")
            return FieldValidationResult(status, issues=issues), parsed.isoformat()
        if not isinstance(value, str):
            issue("INVALID_NIK_CHARACTERS" if name == "nik" else "INVALID_RT_RW_FORMAT" if name in {"rt", "rw"} else "INVALID_FIELD_TYPE", "invalid")
            return FieldValidationResult(status, issues=issues), value
        if contains_controls(value, multiline=name == "alamat"):
            issue("CONTROL_CHARACTERS", "invalid")
        # Identifier values are checked exactly as supplied, including ASCII-only digits.
        if name == "no_sim":
            if not valid_sim_number(value, self.document_type):
                issue("INVALID_SIM_FORMAT", "invalid")
            return FieldValidationResult(status, issues=issues), value
        if name == "nik":
            if self.document_type in SHARED_NIK_TYPES:
                if not valid_identifier(value, self.document_type):
                    issue('INVALID_NIK_FORMAT', 'invalid')
                return FieldValidationResult(status, issues=issues), value
            if len(value) != 16:
                issue("INVALID_NIK_LENGTH", "invalid")
            if not re.fullmatch(r"[0-9]+", value):
                issue("INVALID_NIK_CHARACTERS", "invalid")
                if any(ch.isalpha() for ch in value):
                    issue("AMBIGUOUS_NIK", "ambiguous", "WARNING")
            return FieldValidationResult(status, issues=issues), value
        normalized = unicodedata.normalize("NFC", value).strip()
        if name == 'pekerjaan' and not valid_occupation(value):
            issue('INVALID_OCCUPATION_FORMAT', 'invalid')
        if name == "nama_lengkap" and not any(ch.isalpha() for ch in value):
            issue("INVALID_NAME_FORMAT", "invalid")
        if name in {"nama_lengkap", "alamat"} and label_contamination(value, address=name == "alamat"):
            issue("FIELD_LABEL_CONTAMINATION", "invalid")
        if name in {"rt", "rw"}:
            normalized = value
            if not re.fullmatch(r"[0-9]+", value):
                issue("INVALID_RT_RW_FORMAT", "invalid")
        elif name == "jenis_kelamin":
            canonical = re.sub(r"\s*-\s*", "-", normalized.upper())
            canonical = "LAKI-LAKI" if canonical == "LAKI LAKI" else canonical
            if canonical not in {"LAKI-LAKI", "PEREMPUAN"}:
                issue("UNKNOWN_GENDER_VALUE", "ambiguous", "WARNING")
            else:
                normalized = canonical
        elif name == "kewarganegaraan":
            canonical = normalized.upper()
            explicit_foreign = re.fullmatch(r"WNA(?:\s+|\s*[-:/,]\s*)[A-Z][A-Z .()-]*", canonical)
            if canonical not in {"WNI", "WNA"} and not explicit_foreign:
                issue("UNKNOWN_NATIONALITY_VALUE", "ambiguous", "WARNING")
            else:
                normalized = canonical
        return FieldValidationResult(status, issues=issues), normalized
