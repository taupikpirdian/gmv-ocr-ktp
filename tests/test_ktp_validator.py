from copy import deepcopy
from dataclasses import replace
import json
from ktp_extractor.models.extraction_result import ExtractionResult, ExtractionWarning
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules, ConfidenceRules, ReviewRules


def test_valid_and_non_destructive(validation_extraction,reference_date):
    source=validation_extraction
    before=deepcopy(source)
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=="READY"
    assert result.human_verification_status=="unreviewed"
    assert result.summary["valid_fields"]==14
    assert source==before and result.extraction is source
    assert ExtractionResult.from_dict(result.to_dict()).to_dict()==source.to_dict()
    json.dumps(result.to_dict())


def test_invalid_high_confidence(validation_extraction,reference_date):
    validation_extraction.data.nik="0"*15
    validation_extraction.field_confidence["nik"]=1.
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.field_results["nik"].status=="invalid"
    assert result.field_results["nik"].confidence_category=="high"
    assert result.validation_status=="NEEDS_REVIEW"
    assert "INVALID_PRIORITY_FIELD" in result.review_reasons


def test_missing_priority_and_optional(validation_extraction,reference_date):
    source=validation_extraction
    source.data.alamat=None
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=="READY"
    assert result.field_results["alamat"].status=="missing"
    source.data.nik=None
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=="NEEDS_REVIEW"
    assert "MISSING_PRIORITY_FIELD" in result.review_reasons
    assert result.quality["minimum_priority_field_confidence"] is None


def test_low_or_unknown_priority_confidence(validation_extraction,reference_date):
    rules=ValidationRules(review=ReviewRules(low_priority_field_confidence=True))
    for value,code in [(.79,"LOW_FIELD_CONFIDENCE"),(None,"UNKNOWN_FIELD_CONFIDENCE")]:
        validation_extraction.field_confidence["nik"]=value
        result=KTPValidator(rules,reference_date=reference_date).validate(validation_extraction)
        assert result.validation_status=="NEEDS_REVIEW"
        assert code in result.review_reasons


def test_conflicting_candidates_preserved(validation_extraction,reference_date):
    source=validation_extraction
    source.data.nik=None
    source.field_candidates["nik"]=["0000000000000000","0000000000000001"]
    source.add_warning("MULTIPLE_FIELD_CANDIDATES","nik")
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.field_results["nik"].status=="ambiguous"
    assert "AMBIGUOUS_PRIORITY_FIELD" in result.review_reasons
    assert result.to_dict()["field_candidates"]==before["field_candidates"]
    assert source.to_dict()==before


def test_old_conflict_warning_without_candidates(validation_extraction,reference_date):
    validation_extraction.data.nik=None
    validation_extraction.add_warning("MULTIPLE_FIELD_CANDIDATES","nik")
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.field_results["nik"].status=="ambiguous"


def test_normalization_separate(validation_extraction,reference_date):
    source=validation_extraction
    source.data.jenis_kelamin="laki laki"
    source.data.kewarganegaraan=" wni "
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.normalized_data["jenis_kelamin"]=="LAKI-LAKI"
    assert result.to_dict()["data"]["jenis_kelamin"]=="laki laki"
    assert source.data.kewarganegaraan==" wni "


def test_disabled_priority_does_not_silently_pass(validation_extraction,reference_date):
    validation_extraction.enabled_fields=("alamat",)
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=="NEEDS_REVIEW"
    assert set(result.field_results)=={"alamat"}
    assert result.quality["priority_field_completeness"]==0


def test_safe_exception_boundary(validation_extraction,reference_date,monkeypatch):
    validator=KTPValidator(reference_date=reference_date)
    def fail(*args):raise RuntimeError("PRIVATE_FIKTIF_0000000000000000")
    monkeypatch.setattr(validator.field_validator,"validate",fail)
    result=validator.validate(validation_extraction)
    assert result.validation_status=="FAILED"
    assert result.review_reasons==["VALIDATION_ERROR"]
    assert "PRIVATE_FIKTIF" not in str(result.safe_summary())



def test_unresolved_parser_warning_is_not_silently_cleared(validation_extraction,reference_date):
    validation_extraction.add_warning("INVALID_NIK_FORMAT","nik")
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=="NEEDS_REVIEW"
    assert "INVALID_NIK_FORMAT" in result.review_reasons


def test_parser_review_marker_does_not_block_readable_identity(validation_extraction,reference_date):
    validation_extraction.status="needs_review"
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=="READY"
    assert any(i.code=="PARSER_REVIEW_REQUIRED" and not i.requires_review for i in result.issues)


def test_quality_assessor_failure_is_safe(validation_extraction,reference_date,monkeypatch):
    from ktp_extractor.validators.quality_assessor import QualityAssessor
    def fail(*args):raise RuntimeError("PRIVATE_FIKTIF")
    monkeypatch.setattr(QualityAssessor,"assess",fail)
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=="FAILED"
    assert result.review_reasons==["VALIDATION_ERROR"]
    assert result.quality["overall_field_completeness"] is None



def test_parser_retains_invalid_calendar_candidate_for_validation(reference_date):
    from pathlib import Path
    from ktp_extractor.models.ocr_result import OCRResult
    from ktp_extractor.parsers.ktp_parser import KTPParser
    fixture=json.loads(Path("tests/fixtures/complete_ktp.json").read_text())
    line=next(line for line in fixture["lines"] if line["text"].startswith("Tempat"))
    line["text"]="Tempat/Tgl Lahir: BANDUNG, 31-02-1995"
    source=KTPParser().parse(OCRResult.from_dict(fixture))
    assert source.data.tanggal_lahir is None
    assert source.field_candidates["tanggal_lahir"]==["31-02-1995"]
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.field_results["tanggal_lahir"].status=="invalid"
    assert "INVALID_CALENDAR_DATE" in {i.code for i in result.field_results["tanggal_lahir"].issues}
    assert source.to_dict()==before



def test_source_low_priority_warning_is_preserved(validation_extraction,reference_date):
    validation_extraction.add_warning("LOW_OCR_CONFIDENCE","nik")
    rules=ValidationRules(review=ReviewRules(low_priority_field_confidence=True))
    result=KTPValidator(rules,reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=="NEEDS_REVIEW"
    assert "LOW_OCR_CONFIDENCE" in result.review_reasons
    assert validation_extraction.field_confidence["nik"]==.96
