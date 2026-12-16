from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules, ReviewRules
from dataclasses import replace
import pytest


@pytest.mark.parametrize("document,ocr,status,warning,expected",[
    ("ktp","success","extracted",None,"READY"),
    ("unknown","success","extracted",None,"NEEDS_REVIEW"),
    ("non_ktp","success","unsupported_document",None,"UNSUPPORTED"),
    ("non_ktp","failed","failed","OCR_ERROR","FAILED"),
    ("ktp","success","failed","PARSER_ERROR","FAILED"),
    ("ktp","success","extracted","AMBIGUOUS_LABEL","NEEDS_REVIEW"),
    ("ktp","success","failed","EMPTY_OCR_RESULT","FAILED"),
    ("ktp","unknown","extracted",None,"NEEDS_REVIEW")])
def test_status_precedence(validation_extraction,reference_date,document,ocr,status,warning,expected):
    source=validation_extraction
    source.document_type=document;source.ocr_status=ocr;source.status=status
    if warning:source.add_warning(warning)
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status==expected
    assert result.human_verification_status=="unreviewed"


def test_optional_review_policy(validation_extraction,reference_date):
    validation_extraction.data.kewarganegaraan=None
    validation_extraction.field_candidates['kewarganegaraan']=['WNI','WNA']
    validation_extraction.add_warning('MULTIPLE_FIELD_CANDIDATES','kewarganegaraan')
    assert KTPValidator(reference_date=reference_date).validate(validation_extraction).validation_status=="NEEDS_REVIEW"
    rules=ValidationRules(review=ReviewRules(ambiguous_optional_field=False))
    assert KTPValidator(rules,reference_date).validate(validation_extraction).validation_status=="READY"
