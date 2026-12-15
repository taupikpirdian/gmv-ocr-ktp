"""Categories of engine confidence, not identity accuracy or calibrated probabilities."""
import math
from numbers import Real
from ktp_extractor.validators.validation_rules import ConfidenceRules


class ConfidenceScorer:
    def __init__(self, rules: ConfidenceRules | None = None):
        self.rules = rules or ConfidenceRules()

    @staticmethod
    def available(value) -> float | None:
        if isinstance(value, bool) or not isinstance(value, Real):
            return None
        return float(value) if math.isfinite(value) and 0 <= value <= 1 else None

    def classify(self, value) -> str:
        value = self.available(value)
        if value is None:
            return "unknown"
        if value >= self.rules.high:
            return "high"
        return "medium" if value >= self.rules.medium else "low"

    @staticmethod
    def matching_quality(metadata: dict | None, ambiguous: bool = False) -> dict:
        if ambiguous:
            return {"category": "ambiguous", "strategies": [], "label_similarity": None}
        metadata = metadata if isinstance(metadata, dict) else {}
        observed = metadata.get("strategies", [])
        observed = observed if isinstance(observed, (list, tuple)) else []
        strategies = sorted(set(s for s in observed
                                if isinstance(s, str) and s in {"exact", "normalized", "regex", "spatial", "fuzzy"}))
        category = next((s for s in ("fuzzy", "spatial", "regex", "normalized", "exact") if s in strategies), "unknown")
        return {"category": category, "strategies": strategies,
                "label_similarity": ConfidenceScorer.available(metadata.get("label_similarity")) if "fuzzy" in strategies else None}
