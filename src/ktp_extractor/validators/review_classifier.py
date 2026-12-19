"""Deterministic automated disposition, never human verification."""
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.validation_result import ValidationIssue
from ktp_extractor.models.document_types import DOCUMENT_LABELS

FAILURE_CODES = frozenset({"IMAGE_READ_ERROR", "OCR_ERROR", "EMPTY_OCR_RESULT", "PARSER_ERROR", "VALIDATION_ERROR"})


class ReviewClassifier:
    def classify(self, extraction: ExtractionResult, issues: list[ValidationIssue]) -> tuple[str, list[str]]:
        codes = {i.code for i in issues} | {w.code for w in extraction.warnings}
        reasons = sorted({i.code for i in issues if i.requires_review})
        if extraction.status == "failed" or extraction.ocr_status == "failed" or codes & FAILURE_CODES:
            return "FAILED", sorted(set(reasons) | (codes & FAILURE_CODES) or {"OCR_ERROR"})
        if extraction.document_type == "non_ktp" or extraction.status == "unsupported_document" or "UNSUPPORTED_DOCUMENT" in codes:
            return "UNSUPPORTED", ["UNSUPPORTED_DOCUMENT"]
        if extraction.document_type not in DOCUMENT_LABELS:
            reasons = sorted(set(reasons) | {"DOCUMENT_TYPE_UNKNOWN"})
        if extraction.ocr_status != "success":
            reasons = sorted(set(reasons) | {"UNKNOWN_OCR_STATUS"})
        return ("NEEDS_REVIEW", reasons) if reasons else ("READY", [])
