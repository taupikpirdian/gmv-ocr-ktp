"""Validate an existing ExtractionResult. No engine, image loader or network calls."""
from dataclasses import asdict, replace
from datetime import date, datetime
from time import perf_counter
import re
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import ALL_FIELDS, document_priority_fields
from ktp_extractor.models.validation_result import FieldValidationResult, ValidationIssue, ValidationResult, OPTIONAL_OUTPUT_FIELDS
from .base import BaseValidator
from .confidence_scorer import ConfidenceScorer
from .field_validator import FieldValidator, present
from .quality_assessor import QualityAssessor
from .review_classifier import ReviewClassifier, FAILURE_CODES
from .validation_rules import ValidationRules
from ktp_extractor.parsers.normalizer import DATE_PATTERN
from ktp_extractor.models.document_types import DOCUMENT_LABELS


class KTPValidator(BaseValidator):
    def __init__(self, rules: ValidationRules | None = None, reference_date: date | None = None,
                 processing_date: date | None = None):
        self.rules = rules or ValidationRules()
        self.reference_date = reference_date if reference_date is not None else date.today()
        if not isinstance(self.reference_date, date) or isinstance(self.reference_date, datetime):
            raise ValueError("invalid_reference_date")
        self.processing_date=processing_date if processing_date is not None else date.today()
        if not isinstance(self.processing_date,date) or isinstance(self.processing_date,datetime):
            raise ValueError('invalid_processing_date')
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
                         "processing_date": self.processing_date.isoformat(),
                         "confidence_thresholds_calibrated": False}
        elapsed = (perf_counter()-start)*1000
        original_total = extraction.timing.get("total_ms", 0.)
        result.timing = {**extraction.timing, "validation_ms": elapsed, "total_ms": original_total+elapsed}
        return result

    def _validate(self, result: ValidationResult) -> None:
        source = result.extraction
        if not source.enabled_fields or len(set(source.enabled_fields)) != len(source.enabled_fields) or any(k not in ALL_FIELDS for k in source.enabled_fields):
            raise ValueError("invalid_enabled_fields")
        priority_fields = document_priority_fields(self.rules.priority_fields, source.document_type)
        field_validator = (self.field_validator if source.document_type == 'ktp' else
                           FieldValidator(self.rules, self.reference_date, source.document_type))
        if priority_fields != self.rules.priority_fields:
            effective_rules = replace(self.rules, priority_fields=priority_fields,
                optional_fields=tuple(f for f in ALL_FIELDS if f not in priority_fields))
            field_validator = FieldValidator(effective_rules, self.reference_date, source.document_type)
        for name in source.enabled_fields:
            value = getattr(source.data, name)
            codes = {w.code for w in source.warnings if w.field == name}
            field, normalized = field_validator.validate(name, value, codes, source.field_candidates.get(name))
            field.ocr_confidence = self.confidence.available(source.field_confidence.get(name)) if present(value) else None
            field.confidence_category = self.confidence.classify(field.ocr_confidence)
            field.field_matching_quality = self.confidence.matching_quality(source.field_matching_quality.get(name), field.status == "ambiguous")
            if normalized != value:
                result.normalized_data[name] = normalized
            if present(value):
                priority = name in priority_fields
                if field.ocr_confidence is None:
                    field.issues.append(ValidationIssue("UNKNOWN_FIELD_CONFIDENCE", name, "WARNING",
                        self.rules.review.low_priority_field_confidence if priority else self.rules.review.unknown_optional_field_confidence))
                elif field.ocr_confidence < (self.rules.confidence.priority_minimum if priority else self.rules.confidence.medium):
                    field.issues.append(ValidationIssue("LOW_FIELD_CONFIDENCE", name, "WARNING",
                        self.rules.review.low_priority_field_confidence if priority else self.rules.review.low_optional_field_confidence))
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
                field = result.field_results.get(warning.field)
                value_resolves_label = warning.code == 'AMBIGUOUS_LABEL' and field is not None and field.status == 'valid'
                result.issues.append(ValidationIssue(warning.code, warning.field, "WARNING",
                    not value_resolves_label and (warning.field in priority_fields or (warning.field is not None and
                        field_validator.review_for(warning.field, "ambiguous")))))
            elif warning.field in result.field_results and warning.code in {
                    "INVALID_DATE_FORMAT", "INVALID_NIK_FORMAT", "AMBIGUOUS_NIK", "AMBIGUOUS_DATE", "MULTIPLE_FIELD_CANDIDATES"}:
                state = "ambiguous" if warning.code in {"AMBIGUOUS_NIK", "AMBIGUOUS_DATE", "MULTIPLE_FIELD_CANDIDATES"} else "invalid"
                issue = ValidationIssue(warning.code, warning.field, "WARNING", field_validator.review_for(warning.field, state))
                if not any(i.code == warning.code and i.field == warning.field for i in result.issues):
                    result.issues.append(issue)
            elif warning.code == "LOW_OCR_CONFIDENCE":
                needs_review = (self.rules.review.low_priority_field_confidence if warning.field in priority_fields
                                else self.rules.review.low_optional_field_confidence)
                result.issues.append(ValidationIssue(warning.code, warning.field, "WARNING", needs_review))
            elif warning.code == "BOUNDING_BOX_UNAVAILABLE":
                result.issues.append(ValidationIssue(warning.code, severity="INFO", requires_review=False))
        if source.status == "needs_review" and not source.warnings and not any(i.requires_review for i in result.issues):
            result.issues.append(ValidationIssue("PARSER_REVIEW_REQUIRED", requires_review=False))
        if source.document_type == "unknown":
            result.issues.append(ValidationIssue("DOCUMENT_TYPE_UNKNOWN"))
        if source.ocr_status == "unknown":
            result.issues.append(ValidationIssue("UNKNOWN_OCR_STATUS"))
        if source.status == "failed" and not any(i.code in FAILURE_CODES for i in result.issues):
            result.issues.append(ValidationIssue("PARSER_ERROR" if source.ocr_status == "success" else "OCR_ERROR", severity="ERROR"))
        self._apply_citizenship_fallback(result)
        self._apply_optional_output_policy(result)
        result.issues = list(dict.fromkeys(result.issues))
        result.quality, result.summary = QualityAssessor().assess(source, result.field_results, self.rules)
        result.validation_status, result.review_reasons = ReviewClassifier().classify(source, result.issues)

    def _apply_citizenship_fallback(self, result: ValidationResult) -> None:
        name = 'kewarganegaraan'
        source = result.extraction
        field = result.field_results.get(name)
        if (source.document_type not in {'ktp','sim'} or source.ocr_status != 'success'
                or source.status == 'failed' or field is None
                or field.status not in {'missing','invalid','ambiguous'}):
            return
        observed = [getattr(source.data,name), *source.field_candidates.get(name,[])]
        if any(isinstance(value,str) and re.search(r'(?<![A-Z])WNA(?![A-Z])',value.upper()) for value in observed):
            return
        result.normalized_data[name] = 'WNI'
        result.field_fallbacks[name] = {'value':'WNI','source':'USER_DEFAULT'}
        # Keep observed status/confidence and all source data. A default resolves
        # this optional field only; explicit priority requirements still apply.
        if name not in self.rules.priority_fields:
            field.issues = [replace(i,requires_review=False) for i in field.issues]
            result.issues = [replace(i,requires_review=False) if i.field == name else i for i in result.issues]
        marker = ValidationIssue('CITIZENSHIP_DEFAULTED',name,'INFO',False)
        field.issues.append(marker);result.issues.append(marker)

    def _apply_optional_output_policy(self, result: ValidationResult) -> None:
        source=result.extraction
        if source.document_type not in DOCUMENT_LABELS or source.ocr_status != 'success' or source.status == 'failed':
            return
        for name in OPTIONAL_OUTPUT_FIELDS:
            field=result.field_results.get(name)
            if field is None:
                continue
            value=getattr(source.data,name)
            unclear=(field.status in {'missing','invalid','ambiguous'} or
                (present(value) and (field.ocr_confidence is None or field.ocr_confidence < self.rules.confidence.medium)) or
                any(i.field == name and (i.requires_review or i.code == 'LOW_OCR_CONFIDENCE') for i in result.issues))
            if not unclear:
                continue
            result.normalized_data[name]=None
            result.field_omissions.append(name)
            self._accept_policy_field(result,name,'OPTIONAL_FIELD_OMITTED')
        if source.document_type == 'ktp':
            name='berlaku_hingga'
            result.normalized_data[name]='SEUMUR HIDUP'
            result.field_fallbacks[name]={'value':'SEUMUR HIDUP','source':'USER_DEFAULT'}
            self._accept_policy_field(result,name,'KTP_LIFETIME_DEFAULTED')
        elif source.document_type == 'sim':
            name='berlaku_hingga';field=result.field_results.get(name)
            observed=self._expiry_date(source.data.berlaku_hingga)
            unclear=(observed is None or field is None or field.status in {'missing','invalid','ambiguous'} or
                field.ocr_confidence is None or field.ocr_confidence < self.rules.confidence.medium or
                any(i.field == name and (i.requires_review or i.code == 'LOW_OCR_CONFIDENCE') for i in result.issues))
            if unclear:
                try:
                    expiry=self.processing_date.replace(year=self.processing_date.year+2)
                except ValueError:
                    expiry=self.processing_date.replace(year=self.processing_date.year+2,day=28)
                result.normalized_data[name]=expiry.isoformat()
                result.field_fallbacks[name]={'value':expiry.isoformat(),'source':'USER_DEFAULT'}
                self._accept_policy_field(result,name,'SIM_VALIDITY_DEFAULTED')

    @staticmethod
    def _expiry_date(value) -> date | None:
        if isinstance(value,date) and not isinstance(value,datetime):
            return value
        if not isinstance(value,str):
            return None
        value=value.strip()
        try:
            if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
                return date.fromisoformat(value)
            match=DATE_PATTERN.fullmatch(value)
            if match:
                day,month,year=map(int,match.groups())
                return date(year,month,day)
        except ValueError:
            pass
        return None

    @staticmethod
    def _accept_policy_field(result: ValidationResult, name: str, code: str) -> None:
        result.issues=[replace(i,requires_review=False) if i.field == name else i for i in result.issues]
        marker=ValidationIssue(code,name,'INFO',False)
        field=result.field_results.get(name)
        if field is not None:
            field.issues=[replace(i,requires_review=False) for i in field.issues]
            field.issues.append(marker)
        result.issues.append(marker)
