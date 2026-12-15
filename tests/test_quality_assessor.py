import pytest
from ktp_extractor.validators.ktp_validator import KTPValidator


def test_completeness_counts_and_confidence(validation_extraction,reference_date):
    source=validation_extraction
    source.data.nik=None
    source.data.rt=None
    source.field_confidence["nama_lengkap"]=None
    result=KTPValidator(reference_date=reference_date).validate(source)
    quality=result.quality
    assert quality["priority_field_completeness"]==.5
    assert quality["overall_field_completeness"]==pytest.approx(12/14)
    assert quality["minimum_priority_field_confidence"] is None
    assert quality["average_ocr_confidence"] is not None
    assert sum(result.summary[k] for k in ("valid_fields","invalid_fields","missing_fields","ambiguous_fields","unchecked_fields"))==result.summary["enabled_fields"]


def test_ambiguity_null_is_not_counted_as_filled(validation_extraction,reference_date):
    source=validation_extraction
    source.data.nik=None
    source.add_warning("MULTIPLE_FIELD_CANDIDATES","nik")
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.summary["ambiguous_fields"]==1
    assert result.quality["priority_field_completeness"]==.5
    assert result.quality["missing_value_fields"]==1


def test_all_unknown_confidence_is_null(validation_extraction,reference_date):
    validation_extraction.field_confidence={}
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.quality["average_ocr_confidence"] is None
    assert result.quality["minimum_priority_field_confidence"] is None
