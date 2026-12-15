from dataclasses import dataclass, field
import hashlib
import re
from .ktp_data import KTPData, DEFAULT_FIELDS

WARNING_CODES = frozenset({
    "FIELD_NOT_FOUND", "INVALID_NIK_FORMAT", "AMBIGUOUS_NIK", "INVALID_DATE_FORMAT",
    "AMBIGUOUS_DATE", "AMBIGUOUS_LABEL", "MULTIPLE_FIELD_CANDIDATES", "LOW_OCR_CONFIDENCE",
    "BOUNDING_BOX_UNAVAILABLE", "DOCUMENT_TYPE_UNKNOWN", "UNSUPPORTED_DOCUMENT",
    "EMPTY_OCR_RESULT", "IMAGE_READ_ERROR", "OCR_ERROR", "PARSER_ERROR",
})


def anonymous_id(value: str) -> str:
    if re.fullmatch(r"image_[a-f0-9]{12}|image_[0-9]{4}|sample_[0-9]{3,6}|synthetic_[0-9]{3,6}", value):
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
                "timing": self.timing}

    def safe_summary(self) -> dict:
        return {"image_id": anonymous_id(self.image_id), "document_type": self.document_type,
                "ocr_status": self.ocr_status, "extraction_status": self.status,
                "extracted_fields": sum(getattr(self.data, k) is not None for k in self.enabled_fields),
                "missing_fields": len(self.missing_fields),
                "warning_codes": sorted({w.code for w in self.warnings}),
                "processing_time_ms": self.timing.get("total_ms", self.timing.get("parser_ms", 0))}
