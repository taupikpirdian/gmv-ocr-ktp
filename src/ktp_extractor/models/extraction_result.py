from dataclasses import dataclass, field
import hashlib
import re
import math
from datetime import date
from copy import deepcopy
from .ktp_data import KTPData, DEFAULT_FIELDS, ALL_FIELDS
from .document_types import DOCUMENT_LABELS

WARNING_CODES = frozenset({
    "FIELD_NOT_FOUND", "INVALID_NIK_FORMAT", "AMBIGUOUS_NIK", "INVALID_DATE_FORMAT",
    "AMBIGUOUS_DATE", "AMBIGUOUS_LABEL", "MULTIPLE_FIELD_CANDIDATES", "LOW_OCR_CONFIDENCE",
    "BOUNDING_BOX_UNAVAILABLE", "DOCUMENT_TYPE_UNKNOWN", "UNSUPPORTED_DOCUMENT",
    "EMPTY_OCR_RESULT", "IMAGE_READ_ERROR", "OCR_ERROR", "PARSER_ERROR",
    "MULTIPLE_KTP_SELECTED",
    "MULTIPLE_DOCUMENTS_SELECTED",
    "NIK_REOBSERVED",
})


def anonymous_id(value: str) -> str:
    if re.fullmatch(r"image_[a-f0-9]{12}|image_[0-9]{4}|sample_[0-9]{3,6}|synthetic_[0-9]{3,6}|doc_[a-f0-9]{24}", value):
        return value
    return "image_" + hashlib.sha256(value.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class ExtractionWarning:
    code: str
    field: str | None = None

    def __post_init__(self) -> None:
        if self.code not in WARNING_CODES:
            raise ValueError("unknown_warning_code")

    def to_dict(self) -> dict:
        return {"code": self.code, **({"field": self.field} if self.field else {})}


@dataclass
class ExtractionResult:
    image_id: str
    document_type: str = "unknown"
    engine: str = "apple-vision"
    profile: str = "accurate"
    language: str | None = None
    status: str = "failed"
    ocr_status: str = "unknown"
    data: KTPData = field(default_factory=KTPData)
    enabled_fields: tuple[str, ...] = DEFAULT_FIELDS
    field_confidence: dict[str, float | None] = field(default_factory=dict)
    field_matching_quality: dict[str, dict | None] = field(default_factory=dict)
    field_sources: dict[str, list[int]] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    warnings: list[ExtractionWarning] = field(default_factory=list)
    timing: dict[str, float] = field(default_factory=dict)
    field_candidates: dict[str, list] = field(default_factory=dict)
    processing_error_code: str | None = None

    def add_warning(self, code: str, name: str | None = None) -> None:
        warning = ExtractionWarning(code, name)
        if warning not in self.warnings:
            self.warnings.append(warning)

    def to_dict(self) -> dict:
        return {"schema_version": "1.0", "image_id": anonymous_id(self.image_id),
                "document_type": self.document_type, "engine": self.engine,
                "profile": self.profile, "language": self.language, "status": self.status,
                "ocr_status": self.ocr_status, "data": self.data.to_dict(self.enabled_fields),
                "field_confidence": {k: self.field_confidence.get(k) for k in self.enabled_fields},
                "field_matching_quality": {k: self.field_matching_quality.get(k) for k in self.enabled_fields},
                "field_sources": {k: self.field_sources.get(k, []) for k in self.enabled_fields},
                "missing_fields": self.missing_fields, "warnings": [w.to_dict() for w in self.warnings],
                "timing": self.timing,
                **({"processing_error_code": self.processing_error_code} if self.processing_error_code else {}),
                **({"field_candidates": {k: [v.isoformat() if isinstance(v, date) else v for v in values]
                                            for k, values in self.field_candidates.items() if k in self.enabled_fields}}
                   if self.field_candidates else {})}

    def safe_summary(self) -> dict:
        return {"image_id": anonymous_id(self.image_id), "document_type": self.document_type,
                "ocr_status": self.ocr_status, "extraction_status": self.status,
                "extracted_fields": sum(getattr(self.data, k) is not None for k in self.enabled_fields),
                "missing_fields": len(self.missing_fields),
                "warning_codes": sorted({w.code for w in self.warnings}),
                "processing_time_ms": self.timing.get("total_ms", self.timing.get("parser_ms", 0))}


    @classmethod
    def from_dict(cls, payload: dict) -> "ExtractionResult":
        """Read Phase 1 or augmented Phase 2 JSON without coercing identity values."""
        if not isinstance(payload, dict) or payload.get("schema_version", "1.0") != "1.0":
            raise ValueError("invalid_extraction_schema")
        data = payload.get("data")
        if not isinstance(data, dict) or not data or any(k not in ALL_FIELDS for k in data):
            raise ValueError("invalid_extraction_data")
        if any(v is not None and not isinstance(v, (str, int, float, bool)) for v in data.values()):
            raise ValueError("invalid_extraction_data")
        if any(isinstance(v, float) and not math.isfinite(v) for v in data.values()):
            raise ValueError("invalid_extraction_data")
        status = payload.get("status", payload.get("extraction_status", "failed"))
        document_type = payload.get("document_type", "unknown")
        ocr_status = payload.get("ocr_status", "unknown")
        if status not in {"extracted", "partial", "needs_review", "unsupported_document", "failed"} or document_type not in {*DOCUMENT_LABELS, "non_ktp", "unknown"} or ocr_status not in {"success", "failed", "unknown"}:
            raise ValueError("invalid_extraction_status")
        warnings = []
        for warning in payload.get("warnings", []):
            if not isinstance(warning, dict) or warning.get("field") not in {None, *ALL_FIELDS}:
                raise ValueError("invalid_extraction_warning")
            warnings.append(ExtractionWarning(warning["code"], warning.get("field")))
        timing = payload.get("extraction_timing", payload.get("timing", {}))
        if not isinstance(timing, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in timing.values()):
            raise ValueError("invalid_extraction_timing")
        maps = {}
        for key in ("field_confidence", "field_matching_quality", "field_sources", "field_candidates"):
            value = payload.get(key, {})
            if not isinstance(value, dict) or any(k not in data for k in value):
                raise ValueError("invalid_extraction_metadata")
            maps[key] = deepcopy(value)
        for value in maps["field_confidence"].values():
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                raise ValueError("invalid_extraction_metadata")
        for values in maps["field_candidates"].values():
            if not isinstance(values, list) or any(v is not None and not isinstance(v, (str, int, float, bool)) for v in values) or any(isinstance(v, float) and not math.isfinite(v) for v in values):
                raise ValueError("invalid_field_candidates")
        for key in ("engine", "profile"):
            if not isinstance(payload.get(key, "unknown"), str):
                raise ValueError("invalid_extraction_metadata")
        return cls(image_id=anonymous_id(str(payload.get("image_id", "unknown"))),
                   document_type=document_type, engine=payload.get("engine", "unknown"),
                   profile=payload.get("profile", "unknown"), language=payload.get("language"),
                   status=status, ocr_status=ocr_status, data=KTPData(**deepcopy(data)),
                   enabled_fields=tuple(data), warnings=warnings, timing=deepcopy(timing),
                   missing_fields=[k for k in data if data[k] is None], **maps,
                   processing_error_code=payload.get("processing_error_code") if payload.get("processing_error_code") in {
                       "image_not_found","unsupported_image_format","corrupt_image","temporary_image_read_error",
                       "image_read_error","temporary_ocr_error","memory_error","dependency_unavailable_or_incompatible",
                       "vision_recognition_failed","apple_vision_unavailable","recognition_languages_unavailable",
                       "recognition_language_unsupported","ocr_operation_failed"} else None)
