"""Deterministic parser accepts OCRResult independently of Apple/PyObjC."""
import re
from dataclasses import replace
from time import perf_counter
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult, anonymous_id
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.models.ktp_data import DEFAULT_FIELDS, document_priority_fields
from .field_extractor import Candidate, extract_candidates
from .normalizer import normalize_nik, normalize_simple, split_birth, DATE_PATTERN
from .passport_dates import parse_passport_date
from .spatial_parser import reconstruct, TextRow
from .issuance import extract_issuance
from .sim_parser import extract_sim_candidates, is_sim_document
from .card_selection import document_regions, identity_rank
from .other_identity_parser import other_document_type, extract_other_candidates
from .foreign_identity_parser import foreign_identity_type, extract_foreign_candidates
from .business_card_parser import is_business_card, extract_business_card_candidates
from ktp_extractor.models.document_types import DOCUMENT_LABELS, SHARED_NIK_TYPES, valid_identifier

NON_KTP = re.compile(r"^(?:INVOICE|FAKTUR|PASPOR|PASSPORT|KARTU KELUARGA|SURAT KETERANGAN|REKENING)(?:\s|$)", re.I)
NON_KTP_STRONG = re.compile(r"\b(?:KARTU KELUARGA)\b", re.I)
KTP_SPECIFIC_FIELDS = {
    "nik", "rt_rw", "kelurahan_desa", "kecamatan",
    "agama", "status_perkawinan", "kewarganegaraan", "golongan_darah",
}
NIK_16_RE = re.compile(r"\b\d{16}\b")
CRITICAL = {"INVALID_NIK_FORMAT", "AMBIGUOUS_NIK", "INVALID_DATE_FORMAT", "AMBIGUOUS_DATE",
            "AMBIGUOUS_LABEL", "MULTIPLE_FIELD_CANDIDATES", "DOCUMENT_TYPE_UNKNOWN"}


def classify(rows: list[TextRow], fields: set[str], candidates: dict) -> str:
    if is_sim_document(rows):
        return "sim"
    if any(NON_KTP.match(row.text.strip()) for row in rows[:5]) or any(NON_KTP_STRONG.search(row.text) for row in rows[:6]):
        return "non_ktp"
    title = any("KARTU TANDA PENDUDUK" in row.text.upper() for row in rows[:5])
    has_provinsi = "provinsi" in candidates
    has_kab_kota = "kabupaten_kota" in candidates
    headers = has_provinsi and has_kab_kota
    core = {"nik", "nama_lengkap"}.issubset(fields)
    ktp_specific_count = len(fields & KTP_SPECIFIC_FIELDS)
    has_nik_16 = any(NIK_16_RE.search(row.text) for row in rows)
    if (
        (headers and len(fields) >= 1)
        or (title and len(fields) >= 2)
        or (core and len(fields) >= 5)
        or (has_provinsi and len(fields) >= 3)
        or (has_provinsi and ktp_specific_count >= 1 and has_nik_16)
        or (len(fields) >= 5 and (ktp_specific_count >= 3 or "nik" in fields or "nama_lengkap" in fields))
    ):
        return "ktp"
    return "unknown"


class KTPParser:
    def __init__(self, config: ExtractionConfig | None = None):
        self.config = config or ExtractionConfig()

    def parse(self, ocr: OCRResult) -> ExtractionResult:
        start = perf_counter()
        result = ExtractionResult(anonymous_id(ocr.image_id), engine=ocr.engine, profile=ocr.model,
                                  language=ocr.language, enabled_fields=self.config.enabled_fields,
                                  ocr_status="success" if ocr.success else "failed")
        try:
            regions = document_regions(ocr.lines) if ocr.success else []
            if len(regions) > 1:
                candidates = []
                for region in regions:
                    # Blank discarded observations to preserve original source
                    # indices without mutating the shared OCRResult.
                    isolated = replace(ocr, lines=[line if i in region else replace(line, text='')
                                                  for i, line in enumerate(ocr.lines)])
                    candidate = self.parse(isolated)
                    candidates.append(candidate)
                eligible = [candidate for candidate in candidates
                            if candidate.document_type in DOCUMENT_LABELS and candidate.status != 'failed']
                if eligible:
                    result = max(eligible, key=lambda candidate:
                                 (candidate.document_type == 'ktp',
                                  *identity_rank(candidate, self.config.priority_fields)))
                    marker = ('MULTIPLE_KTP_SELECTED' if all(candidate.document_type == 'ktp'
                              for candidate in candidates) else 'MULTIPLE_DOCUMENTS_SELECTED')
                    result.add_warning(marker)
                else:
                    self._parse(ocr, result)
            else:
                self._parse(ocr, result)
        except Exception:
            # No values, exception messages or tracebacks leave the parser boundary.
            result = ExtractionResult(anonymous_id(ocr.image_id), engine=ocr.engine,
                                      profile=ocr.model, language=ocr.language,
                                      enabled_fields=self.config.enabled_fields,
                                      ocr_status="success" if ocr.success else "failed")
            result.add_warning("PARSER_ERROR")
        if result.status == "failed":
            result.missing_fields = list(self.config.enabled_fields)
        result.timing["parser_ms"] = (perf_counter()-start)*1000
        return result

    def _parse(self, ocr: OCRResult, result: ExtractionResult) -> None:
        if not ocr.success and (ocr.lines or ocr.error not in {None, "empty_ocr_result"}):
            result.add_warning("OCR_ERROR")
            return
        if not any(line.text.strip() for line in ocr.lines):
            result.add_warning("EMPTY_OCR_RESULT")
            return
        rows, fallback = reconstruct(ocr.lines)
        if not rows:
            result.add_warning("EMPTY_OCR_RESULT")
            return
        if fallback:
            result.add_warning("BOUNDING_BOX_UNAVAILABLE")
        other_type = other_document_type(rows)
        foreign_type = foreign_identity_type(rows)
        if foreign_type and not other_type:
            result.document_type = foreign_type
            if foreign_type in {'sim_au_nsw', 'sim_au_vic'} and self.config.enabled_fields == DEFAULT_FIELDS:
                result.enabled_fields = (*DEFAULT_FIELDS[:1], 'no_sim', *DEFAULT_FIELDS[1:])
            candidates = extract_foreign_candidates(rows, foreign_type)
            warnings = []
        elif other_type:
            result.document_type = other_type
            candidates, warnings = extract_other_candidates(rows, other_type, self.config.fuzzy_threshold)
        elif is_business_card(rows):
            result.document_type = 'kartu_nama'
            candidates, warnings = extract_business_card_candidates(rows)
        elif is_sim_document(rows):
            result.document_type = "sim"
            if self.config.enabled_fields == DEFAULT_FIELDS:
                result.enabled_fields = (*DEFAULT_FIELDS[:1], 'no_sim', *DEFAULT_FIELDS[1:])
            candidates = extract_sim_candidates(rows)
            warnings = []
        else:
            issuance, consumed = extract_issuance(rows)
            body = []
            for row in rows:
                remaining = [f for f in row.fragments if f.source not in consumed]
                if remaining:
                    rebuilt = TextRow(remaining);rebuilt.assemble();body.append(rebuilt)
            candidates, warnings, fields = extract_candidates(body, self.config.fuzzy_threshold)
            candidates.update(issuance)
            result.document_type = classify(rows, fields, candidates)
            if result.document_type == 'ktp':
                from .ktp_identity import recover_fragment_identity
                recover_fragment_identity(body, candidates)
        if result.document_type == "non_ktp":
            result.status = "unsupported_document"
            result.missing_fields = list(self.config.enabled_fields)
            result.add_warning("UNSUPPORTED_DOCUMENT")
            return
        if result.document_type == "unknown":
            result.add_warning("DOCUMENT_TYPE_UNKNOWN")
        for code, field in warnings:
            result.add_warning(code, field)
        expanded: dict[str, list[tuple[object, Candidate]]] = {}
        for key, values in candidates.items():
            for candidate in values:
                if key == "birth":
                    place, birth_date, error = split_birth(candidate.value)
                    for name, value in [("tempat_lahir", place), ("tanggal_lahir", birth_date)]:
                        if name in result.enabled_fields and value is not None:
                            expanded.setdefault(name, []).append((value, candidate))
                    if error and "tanggal_lahir" in result.enabled_fields:
                        result.add_warning(error, "tanggal_lahir")
                        observed_dates = [match[0] for match in DATE_PATTERN.finditer(candidate.value)]
                        if observed_dates:
                            result.field_candidates.setdefault("tanggal_lahir", []).extend(observed_dates)
                elif key in {"tanggal_lahir", "tanggal_penerbitan"}:
                    _, parsed_date, error = split_birth(candidate.value)
                    if error:
                        if key in result.enabled_fields:
                            result.add_warning(error, key)
                            result.field_candidates.setdefault(key, []).append(candidate.value)
                    else:
                        expanded.setdefault(key, []).append((parsed_date, candidate))
                elif key == 'berlaku_hingga' and result.document_type == 'paspor':
                    expiry = parse_passport_date(candidate.value)
                    if expiry is None:
                        if key in result.enabled_fields:
                            result.add_warning('INVALID_DATE_FORMAT', key)
                            result.field_candidates.setdefault(key, []).append(candidate.value)
                    else:
                        expanded.setdefault(key, []).append((expiry, candidate))
                elif key == "rt_rw":
                    parts = candidate.value.split("/")
                    if len(parts) == 2:
                        for name, value in zip(("rt", "rw"), parts):
                            expanded.setdefault(name, []).append((value.strip(), candidate))
                else:
                    shared_number = key == 'nik' and result.document_type in SHARED_NIK_TYPES
                    value = candidate.value.strip() if shared_number else (normalize_nik(candidate.value)
                        if key in {"nik", "no_sim"} else normalize_simple(key, candidate.value))
                    expanded.setdefault(key, []).append((value, candidate))
        for name in result.enabled_fields:
            values = expanded.get(name, [])
            distinct = {value for value, _ in values if value is not None and value != ""}
            if name == "tanggal_lahir" and result.field_candidates.get(name) and values:
                result.field_candidates[name].extend(value for value, _ in values)
            if len(distinct) > 1:
                result.field_candidates[name] = [value for value, _ in values]
                result.add_warning("MULTIPLE_FIELD_CANDIDATES", name)
            elif len(distinct) == 1:
                value = next(iter(distinct))
                setattr(result.data, name, value)
                sources = sorted({source for _, candidate in values for source in candidate.sources})
                # Keep label observations in provenance, but score only the
                # observations that contain the value when separately available.
                value_sources = {source for _, candidate in values for source in
                    (candidate.value_sources if candidate.value_sources is not None else candidate.sources)}
                confidences = [ocr.lines[source].confidence for source in value_sources]
                result.field_confidence[name] = min(confidences) if confidences and all(c is not None for c in confidences) else None
                result.field_sources[name] = sources
                similarities = [candidate.similarity for _, candidate in values if candidate.similarity is not None]
                result.field_matching_quality[name] = {
                    "strategies": sorted({candidate.strategy for _, candidate in values}),
                    "label_similarity": min(similarities) if similarities else None}
                if name == "nik" and not valid_identifier(value, result.document_type):
                    result.add_warning("INVALID_NIK_FORMAT", name)
                    if result.document_type not in SHARED_NIK_TYPES and re.search(r"[^0-9\s]", value):
                        result.add_warning("AMBIGUOUS_NIK", name)
            if getattr(result.data, name) is None:
                result.missing_fields.append(name)
                result.add_warning("FIELD_NOT_FOUND", name)
        priorities = document_priority_fields(self.config.priority_fields, result.document_type)
        priority_missing = any(name in result.missing_fields for name in priorities
                               if name in result.enabled_fields)
        if priority_missing or any(w.code in CRITICAL for w in result.warnings):
            result.status = "needs_review"
        elif any(name != ('nik' if result.document_type == 'sim' else 'no_sim') for name in result.missing_fields):
            result.status = "partial"
        else:
            result.status = "extracted"
