"""Central review policy. Thresholds are initial heuristics, never calibrated accuracy."""
from dataclasses import dataclass, field, fields, replace
import math
import json
from pathlib import Path
from ktp_extractor.models.ktp_data import ALL_FIELDS


@dataclass(frozen=True)
class ConfidenceRules:
    high: float = .95
    medium: float = .80
    priority_minimum: float = .90

    def __post_init__(self) -> None:
        values = (self.high, self.medium, self.priority_minimum)
        if any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) for v in values):
            raise ValueError("invalid_confidence_configuration")
        if not 0 <= self.medium <= self.high <= 1 or not 0 <= self.priority_minimum <= 1:
            raise ValueError("invalid_confidence_configuration")


@dataclass(frozen=True)
class ReviewRules:
    missing_priority_field: bool = True
    invalid_priority_field: bool = True
    ambiguous_priority_field: bool = True
    low_priority_field_confidence: bool = True
    unknown_document_type: bool = True
    invalid_optional_field: bool = True
    ambiguous_optional_field: bool = True
    missing_optional_field: bool = False
    low_optional_field_confidence: bool = False
    unknown_optional_field_confidence: bool = False

    def __post_init__(self) -> None:
        if any(not isinstance(getattr(self, f.name), bool) for f in fields(self)):
            raise ValueError("invalid_review_configuration")
        # These are required READY invariants, not bypass switches.
        if not all(getattr(self, name) for name in (
            "missing_priority_field", "invalid_priority_field", "ambiguous_priority_field",
            "low_priority_field_confidence", "unknown_document_type")):
            raise ValueError("required_ready_checks_cannot_be_disabled")


@dataclass(frozen=True)
class ValidationRules:
    priority_fields: tuple[str, ...] = ("nik", "nama_lengkap")
    optional_fields: tuple[str, ...] = tuple(k for k in ALL_FIELDS if k not in {"nik", "nama_lengkap"})
    confidence: ConfidenceRules = field(default_factory=ConfidenceRules)
    review: ReviewRules = field(default_factory=ReviewRules)
    critical_warning_codes: tuple[str, ...] = ("AMBIGUOUS_LABEL",)

    def __post_init__(self) -> None:
        if not self.priority_fields:
            raise ValueError("priority_fields_cannot_be_empty")
        for names in (self.priority_fields, self.optional_fields):
            if not isinstance(names, tuple) or len(set(names)) != len(names) or any(k not in ALL_FIELDS for k in names):
                raise ValueError("invalid_validation_fields")
        if set(self.priority_fields) & set(self.optional_fields):
            raise ValueError("overlapping_validation_fields")
        from ktp_extractor.models.extraction_result import WARNING_CODES
        if any(code not in WARNING_CODES for code in self.critical_warning_codes):
            raise ValueError("invalid_critical_warning_configuration")

    @classmethod
    def from_dict(cls, data: dict | None = None) -> "ValidationRules":
        data = {} if data is None else data
        if not isinstance(data, dict) or set(data)-{"priority_fields", "optional_fields", "confidence", "review", "critical_warning_codes"}:
            raise ValueError("invalid_validation_configuration")
        options = dict(data)
        for name in ("priority_fields", "optional_fields", "critical_warning_codes"):
            if name in options:
                if not isinstance(options[name], list) or not all(isinstance(k, str) for k in options[name]):
                    raise ValueError("invalid_validation_configuration")
                options[name] = tuple(options[name])
        if "priority_fields" in options and "optional_fields" not in options:
            options["optional_fields"] = tuple(k for k in ALL_FIELDS if k not in options["priority_fields"])
        options["confidence"] = ConfidenceRules(**options.get("confidence", {}))
        options["review"] = ReviewRules(**options.get("review", {}))
        return cls(**options)

    def threshold_profiles(self, thresholds: dict[str, float] | None = None) -> dict[str, "ValidationRules"]:
        thresholds = thresholds if thresholds is not None else {"Relaxed": .80, "Balanced": .90, "Strict": .95}
        if set(thresholds) != {"Relaxed", "Balanced", "Strict"}:
            raise ValueError("invalid_threshold_profiles")
        if not thresholds["Relaxed"] <= thresholds["Balanced"] <= thresholds["Strict"]:
            raise ValueError("threshold_profiles_must_be_ordered")
        return {name: replace(self, confidence=replace(self.confidence, priority_minimum=thresholds[name]))
                for name in ("Relaxed", "Balanced", "Strict")}

    @classmethod
    def load(cls, path: Path | None) -> "ValidationRules":
        if path is None:
            return cls()
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            raise ValueError("invalid_configuration")
        if set(data) & {"ocr", "extraction", "preprocessing", "validation", "batch"}:
            if set(data)-{"ocr", "extraction", "preprocessing", "validation", "batch"}:
                raise ValueError("invalid_configuration")
            return cls.from_dict(data.get("validation", {}))
        return cls.from_dict(data)
