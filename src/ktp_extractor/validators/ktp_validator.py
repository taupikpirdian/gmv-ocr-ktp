"""Validate an existing ExtractionResult. No engine, image loader or network calls."""
from dataclasses import asdict
from datetime import date, datetime
from time import perf_counter
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.validation_result import FieldValidationResult, ValidationIssue, ValidationResult
from .base import BaseValidator
from .confidence_scorer import ConfidenceScorer
from .field_validator import FieldValidator, present
from .quality_assessor import QualityAssessor
from .review_classifier import ReviewClassifier, FAILURE_CODES
from .validation_rules import ValidationRules


class KTPValidator(BaseValidator):
    def __init__(self, rules: ValidationRules | None = None, reference_date: date | None = None):
        self.rules = rules or ValidationRules()
        self.reference_date = reference_date if reference_date is not None else date.today()
        if not isinstance(self.reference_date, date) or isinstance(self.reference_date, datetime):
            raise ValueError("invalid_reference_date")
        self.field_validator = FieldValidator(self.rules, self.reference_date)
        self.confidence = ConfidenceScorer(self.rules.confidence)

    def validate(self, extraction: ExtractionResult) -> ValidationResult:
        start = perf_counter()
        result = ValidationResult(extraction)
        try:
            self._validate(result)
        except Exception:
            # Keep original extraction intact; discard only incomplete validation metadata.
            result = ValidationResult(extraction)
            result.field_results = {name: FieldValidationResult("unchecked")
                                    for name in extraction.enabled_fields if name in ALL_FIELDS}
            result.issues = [ValidationIssue("VALIDATION_ERROR", severity="ERROR")]
            result.review_reasons = ["VALIDATION_ERROR"]
            result.quality = {"assessment_available": False, "priority_field_completeness": None,
                              "overall_field_completeness": None, "average_ocr_confidence": None,
                              "minimum_priority_field_confidence": None, "validation_quality": None}
            result.summary = {"enabled_fields": len(result.field_results), "valid_fields": 0, "invalid_fields": 0,
                              "missing_fields": 0, "ambiguous_fields": 0, "unchecked_fields": len(result.field_results)}
        result.policy = {**asdict(self.rules), "reference_date": self.reference_date.isoformat(),
                         "confidence_thresholds_calibrated": False}
        elapsed = (perf_counter()-start)*1000
        original_total = extraction.timing.get("total_ms", 0.)
        result.timing = {**extraction.timing, "validation_ms": elapsed, "total_ms": original_total+elapsed}
        return result

    def _validate(self, result: ValidationResult) -> None:
        source = result.extraction
        if not source.enabled_fields or len(set(source.enabled_fields)) != len(source.enabled_fields) or any(k not in ALL_FIELDS for k in source.enabled_fields):
            raise ValueError("invalid_enabled_fields")
        priority_fields = tuple(
            f for f in self.rules.priority_fields
            if not (source.document_type == "sim" and f == "nik")
        )
        for name in source.enabled_fields:
            value = getattr(source.data, name)
            codes = {w.code for w in source.warnings if w.field == name}
            field, normalized = self.field_validator.validate(name, value, codes, source.field_candidates.get(name))
            if source.document_type == "sim" and name == "nik" and not present(value):
                field.issues = [i for i in field.issues if i.code != "FIELD_REQUIRED_FOR_REVIEW"]
            field.ocr_confidence = self.confidence.available(source.field_confidence.get(name)) if present(value) else None
            field.confidence_category = self.confidence.classify(field.ocr_confidence)
            field.field_matching_quality = self.confidence.matching_quality(source.field_matching_quality.get(name), field.status == "ambiguous")
            if normalized != value:
                result.normalized_data[name] = normalized
            if present(value):
                priority = name in priority_fields
                if field.ocr_confidence is None:
                    field.issues.append(ValidationIssue("UNKNOWN_FIELD_CONFIDENCE", name, "WARNING",
                        priority or self.rules.review.unknown_optional_field_confidence))
                elif field.ocr_confidence < (self.rules.confidence.priority_minimum if priority else self.rules.confidence.medium):
                    field.issues.append(ValidationIssue("LOW_FIELD_CONFIDENCE", name, "WARNING",
                        priority or self.rules.review.low_optional_field_confidence))
            result.field_results[name] = field
        for name in priority_fields:
            field = result.field_results.get(name)
            if field is None or field.status == "missing":
                result.issues.append(ValidationIssue("MISSING_PRIORITY_FIELD", name))
            elif field.status in {"invalid", "unchecked"}:
                result.issues.append(ValidationIssue("INVALID_PRIORITY_FIELD", name, "ERROR"))
            elif field.status == "ambiguous":
                result.issues.append(ValidationIssue("AMBIGUOUS_PRIORITY_FIELD", name))
        for field in result.field_results.values():
            result.issues.extend(field.issues)
        for warning in source.warnings:
            if warning.code in FAILURE_CODES:
                result.issues.append(ValidationIssue(warning.code, warning.field, "ERROR"))
            elif warning.code == "UNSUPPORTED_DOCUMENT":
                result.issues.append(ValidationIssue(warning.code, severity="INFO", requires_review=False))
            elif warning.code in self.rules.critical_warning_codes:
                result.issues.append(ValidationIssue(warning.code, warning.field))
            elif warning.field in result.field_results and warning.code in {
                    "INVALID_DATE_FORMAT", "INVALID_NIK_FORMAT", "AMBIGUOUS_NIK", "AMBIGUOUS_DATE", "MULTIPLE_FIELD_CANDIDATES"}:
                state = "ambiguous" if warning.code in {"AMBIGUOUS_NIK", "AMBIGUOUS_DATE", "MULTIPLE_FIELD_CANDIDATES"} else "invalid"
                issue = ValidationIssue(warning.code, warning.field, "WARNING", self.field_validator.review_for(warning.field, state))
                if not any(i.code == warning.code and i.field == warning.field for i in result.issues):
                    result.issues.append(issue)
            elif warning.code == "LOW_OCR_CONFIDENCE":
                needs_review = warning.field is None or warning.field in self.rules.priority_fields or self.rules.review.low_optional_field_confidence
                result.issues.append(ValidationIssue(warning.code, warning.field, "WARNING", needs_review))
            elif warning.code == "BOUNDING_BOX_UNAVAILABLE":
                result.issues.append(ValidationIssue(warning.code, severity="INFO", requires_review=False))
        if source.status == "needs_review" and not source.warnings and not any(i.requires_review for i in result.issues):
            result.issues.append(ValidationIssue("PARSER_REVIEW_REQUIRED"))
        if source.document_type == "unknown":
            result.issues.append(ValidationIssue("DOCUMENT_TYPE_UNKNOWN"))
        if source.ocr_status == "unknown":
            result.issues.append(ValidationIssue("UNKNOWN_OCR_STATUS"))
        if source.status == "failed" and not any(i.code in FAILURE_CODES for i in result.issues):
            result.issues.append(ValidationIssue("PARSER_ERROR" if source.ocr_status == "success" else "OCR_ERROR", severity="ERROR"))
        result.issues = list(dict.fromkeys(result.issues))
        result.quality, result.summary = QualityAssessor().assess(source, result.field_results, self.rules)
        result.validation_status, result.review_reasons = ReviewClassifier().classify(source, result.issues)
