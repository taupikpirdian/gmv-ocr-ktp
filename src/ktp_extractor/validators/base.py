from abc import ABC, abstractmethod
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.validation_result import ValidationResult


class BaseValidator(ABC):
    @abstractmethod
    def validate(self, extraction: ExtractionResult) -> ValidationResult:
        """Assess the supplied result without changing it or invoking OCR."""
