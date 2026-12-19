"""Validation metadata is separate from the unchanged original ExtractionResult."""
from dataclasses import dataclass, field
from copy import deepcopy
from datetime import date
from .extraction_result import ExtractionResult, anonymous_id

OPTIONAL_OUTPUT_FIELDS = ('rw','alamat','rt','tanggal_penerbitan','jenis_kelamin','tanggal_lahir',
    'pekerjaan','kecamatan','tempat_lahir','golongan_darah','tempat_penerbitan','agama',
    'kelurahan_desa','status_perkawinan','provinsi','kabupaten_kota')

# Static safe messages: never interpolate source values, paths or exception text.
ISSUE_MESSAGES = {
    "INVALID_NIK_LENGTH": "NIK length does not meet the 16-digit format.",
    "INVALID_NIK_CHARACTERS": "NIK must be a string containing ASCII digits only.",
    "INVALID_SIM_FORMAT": "SIM number must match the supported document format using ASCII digits and optional separators.",
    "INVALID_OCCUPATION_FORMAT": "Occupation must contain letters without any numeric characters.",
    "AMBIGUOUS_NIK": "NIK contains uncertain characters or conflicting candidates.",
    "INVALID_NAME_FORMAT": "Name must contain readable letters.",
    "INVALID_DATE_FORMAT": "Birth date must use a complete ISO date.",
    "INVALID_CALENDAR_DATE": "Birth date is not a valid calendar date.",
    "FUTURE_BIRTH_DATE": "Birth date is later than the reference date.",
    "INVALID_RT_RW_FORMAT": "RT and RW must retain their observed digit strings.",
    "UNKNOWN_GENDER_VALUE": "Gender cannot be normalized with certainty.",
    "UNKNOWN_NATIONALITY_VALUE": "Nationality cannot be normalized with certainty.",
    "CITIZENSHIP_DEFAULTED": "Citizenship uses the user-requested WNI default; the OCR evidence is unchanged.",
    "OPTIONAL_FIELD_OMITTED": "The unclear optional value is left blank under the user-requested output policy.",
    "KTP_LIFETIME_DEFAULTED": "KTP validity uses the user-requested lifetime default; the OCR evidence is unchanged.",
    "SIM_VALIDITY_DEFAULTED": "Unreadable SIM validity uses the user-requested processing date plus two calendar years.",
    "MISSING_PRIORITY_FIELD": "A configured priority field is unavailable.",
    "INVALID_PRIORITY_FIELD": "A priority field does not pass available validation rules.",
    "AMBIGUOUS_PRIORITY_FIELD": "A priority field requires disambiguation.",
    "LOW_FIELD_CONFIDENCE": "Field confidence is below the configured review minimum.",
    "UNKNOWN_FIELD_CONFIDENCE": "Field confidence is unavailable or unusable.",
    "FIELD_LABEL_CONTAMINATION": "A value contains evidence of a field label boundary.",
    "LOW_IMAGE_QUALITY": "Image quality information suggests additional inspection.",
    "DOCUMENT_TYPE_UNKNOWN": "The document type is uncertain.",
    "UNSUPPORTED_DOCUMENT": "The document is not classified as KTP.",
    "OCR_ERROR": "OCR did not complete successfully.",
    "PARSER_ERROR": "Structured parsing failed.",
    "VALIDATION_ERROR": "Validation did not complete successfully.",
    "FIELD_REQUIRED_FOR_REVIEW": "A review priority field is missing.",
    "FIELD_NOT_FOUND": "An enabled field has no observed value.",
    "INVALID_FIELD_TYPE": "The observed value has an unsupported data type.",
    "CONTROL_CHARACTERS": "A value contains disallowed control characters.",
    "MULTIPLE_FIELD_CANDIDATES": "Conflicting candidates were retained for review.",
    "AMBIGUOUS_DATE": "The birth date has conflicting or uncertain candidates.",
    "INVALID_NIK_FORMAT": "The parser reported an invalid NIK format.",
    "AMBIGUOUS_LABEL": "The parser could not resolve a field label.",
    "BOUNDING_BOX_UNAVAILABLE": "Spatial coordinates were unavailable during parsing.",
    "EMPTY_OCR_RESULT": "OCR produced no readable text.",
    "IMAGE_READ_ERROR": "The image could not be loaded.",
    "LOW_OCR_CONFIDENCE": "The parser reported uncertain OCR confidence.",
    "UNKNOWN_OCR_STATUS": "The source does not establish successful OCR.",
    "PARSER_REVIEW_REQUIRED": "The source requests parser review without a resolved reason.",
}


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    field: str | None = None
    severity: str = "WARNING"
    requires_review: bool = True

    def __post_init__(self) -> None:
        from .ktp_data import ALL_FIELDS
        if self.code not in ISSUE_MESSAGES or self.severity not in {"INFO", "WARNING", "ERROR"}:
            raise ValueError("invalid_validation_issue")
        if self.field is not None and self.field not in ALL_FIELDS:
            raise ValueError("invalid_validation_issue_field")

    def to_dict(self) -> dict:
        return {"code": self.code, "field": self.field, "severity": self.severity,
                "message": ISSUE_MESSAGES[self.code], "requires_review": self.requires_review}


@dataclass
class FieldValidationResult:
    status: str
    ocr_confidence: float | None = None
    confidence_category: str = "unknown"
    field_matching_quality: dict = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"status": self.status, "ocr_confidence": self.ocr_confidence,
                "confidence_category": self.confidence_category,
                "field_matching_quality": deepcopy(self.field_matching_quality),
                "issues": [issue.to_dict() for issue in self.issues]}


@dataclass
class ValidationResult:
    extraction: ExtractionResult
    validation_status: str = "FAILED"
    human_verification_status: str = field(default="unreviewed", init=False)
    field_results: dict[str, FieldValidationResult] = field(default_factory=dict)
    normalized_data: dict = field(default_factory=dict)
    field_fallbacks: dict = field(default_factory=dict)
    field_omissions: list[str] = field(default_factory=list)
    quality: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)
    timing: dict[str, float] = field(default_factory=dict)
    policy: dict = field(default_factory=dict)

    @property
    def image_id(self) -> str:
        return anonymous_id(self.extraction.image_id)

    def to_dict(self) -> dict:
        # Preserve Phase 1 root keys, original data, candidates and status; add metadata.
        result = deepcopy(self.extraction.to_dict())
        result.update(validation_schema_version="1.0", extraction_status=self.extraction.status,
                      validation_status=self.validation_status, human_verification_status="unreviewed",
                      quality=deepcopy(self.quality), summary=dict(self.summary),
                      field_results={k: v.to_dict() for k, v in self.field_results.items()},
                      normalized_data={k: v.isoformat() if isinstance(v, date) else v for k, v in self.normalized_data.items()},
                      field_fallbacks=deepcopy(self.field_fallbacks),
                      field_omissions=list(self.field_omissions),
                      validation_issues=[i.to_dict() for i in self.issues],
                      review_reasons=list(self.review_reasons), validation_policy=deepcopy(self.policy),
                      extraction_timing=deepcopy(self.extraction.timing), timing=dict(self.timing))
        return result

    def safe_summary(self) -> dict:
        return {"image_id": self.image_id, "document_type": self.extraction.document_type,
                "ocr_status": self.extraction.ocr_status, "extraction_status": self.extraction.status,
                "validation_status": self.validation_status, "human_verification_status": "unreviewed",
                "valid_fields": self.summary.get("valid_fields", 0),
                "missing_fields": self.summary.get("missing_fields", 0),
                "ambiguous_fields": self.summary.get("ambiguous_fields", 0),
                "processing_time_ms": self.timing.get("total_ms", 0),
                "review_reasons": list(self.review_reasons)}
