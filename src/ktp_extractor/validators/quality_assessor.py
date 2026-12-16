"""Independent quality indicators; deliberately no aggregate identity probability."""
from statistics import mean
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import document_priority_fields
from ktp_extractor.models.validation_result import FieldValidationResult
from .field_validator import present
from .validation_rules import ValidationRules


class QualityAssessor:
    def assess(self, extraction: ExtractionResult, fields: dict[str, FieldValidationResult],
               rules: ValidationRules) -> tuple[dict, dict]:
        enabled = tuple(extraction.enabled_fields)
        observed = {k for k in enabled if present(getattr(extraction.data, k))}
        priorities = document_priority_fields(rules.priority_fields, extraction.document_type)
        known = [r.ocr_confidence for k, r in fields.items() if k in observed and r.ocr_confidence is not None]
        priority_scores = [fields[k].ocr_confidence if k in observed and k in fields else None for k in priorities]
        counts = {state: sum(r.status == state for r in fields.values())
                  for state in ("valid", "invalid", "missing", "ambiguous", "unchecked")}
        checked = counts["valid"]+counts["invalid"]+counts["ambiguous"]
        quality = {"document_type": extraction.document_type, "ocr_success": extraction.ocr_status == "success",
                   "priority_field_completeness": sum(k in observed for k in priorities)/len(priorities),
                   "overall_field_completeness": len(observed)/len(enabled) if enabled else None,
                   "present_fields": len(observed), "missing_value_fields": len(enabled)-len(observed),
                   "priority_fields": list(priorities),
                   "average_ocr_confidence": mean(known) if known else None,
                   "known_confidence_fields": len(known),
                   "minimum_priority_field_confidence": (min(priority_scores)
                        if priority_scores and all(v is not None for v in priority_scores) else None),
                   "validation_quality": counts["valid"]/checked if checked else None,
                   "checkable_fields": checked,
                   "invalid_fields": [k for k, r in fields.items() if r.status == "invalid"],
                   "ambiguous_fields": [k for k, r in fields.items() if r.status == "ambiguous"],
                   "low_confidence_fields": [k for k, r in fields.items() if r.confidence_category == "low"],
                   "unknown_confidence_fields": [k for k, r in fields.items() if k in observed and r.ocr_confidence is None],
                   "priority_fields_below_review_minimum": [k for k in priorities if k in fields and
                        fields[k].ocr_confidence is not None and fields[k].ocr_confidence < rules.confidence.priority_minimum],
                   "field_matching_quality_counts": {category: sum(r.field_matching_quality.get("category") == category for r in fields.values())
                        for category in ("exact", "normalized", "regex", "spatial", "fuzzy", "ambiguous", "unknown")},
                   "parser_error": any(w.code == "PARSER_ERROR" for w in extraction.warnings),
                   "critical_warning_codes": sorted({w.code for w in extraction.warnings if w.code in rules.critical_warning_codes})}
        summary = {"enabled_fields": len(enabled), **{k+"_fields": v for k, v in counts.items()}}
        return quality, summary
