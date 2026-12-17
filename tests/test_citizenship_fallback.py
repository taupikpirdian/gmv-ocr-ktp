from copy import deepcopy

import pytest

from ktp_extractor.exporters.excel import description
from ktp_extractor.exporters.mapper import GMVOutputMapper, map_batch_result
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules


@pytest.mark.parametrize('value', [None, '', 'TIDAK TERBACA', 'WN1', 123])
def test_missing_or_unreadable_citizenship_uses_recorded_user_default(validation_extraction, reference_date, value):
    source = validation_extraction;source.data.kewarganegaraan = value
    before = deepcopy(source.to_dict())
    result = KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status == 'READY'
    assert result.normalized_data['kewarganegaraan'] == 'WNI'
    assert result.field_fallbacks['kewarganegaraan'] == {'value':'WNI','source':'USER_DEFAULT'}
    assert source.to_dict() == before and result.to_dict()['data']['kewarganegaraan'] == value
    assert any(i.code == 'CITIZENSHIP_DEFAULTED' and not i.requires_review for i in result.issues)
    row, issues = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['citizenship'] == 'WNI' and row['nationality_code'] == 'ID'
    assert row['citizenship_source'] == 'USER_DEFAULT' and not issues
    assert row['status'] == 'READY'


@pytest.mark.parametrize('value', ['WNA', 'WNA JEPANG', 'WNA TIDAK TERBACA'])
def test_observed_foreign_citizenship_is_never_defaulted(validation_extraction, reference_date, value):
    validation_extraction.data.kewarganegaraan = value
    result = KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert 'kewarganegaraan' not in result.field_fallbacks
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['citizenship'] == 'WNA' and row['citizenship_source'] == 'OCR'


def test_foreign_candidate_conflict_is_optional(validation_extraction, reference_date):
    source = validation_extraction;source.data.kewarganegaraan = None
    source.field_candidates['kewarganegaraan'] = ['WNI','WNA']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES','kewarganegaraan')
    result = KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status == 'READY' and 'kewarganegaraan' not in result.field_fallbacks
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['citizenship'] is None and row['citizenship_source'] is None
    assert row['status'] == 'READY'


def test_fallback_does_not_clear_other_field_review(validation_extraction, reference_date):
    source = validation_extraction;source.data.kewarganegaraan = None;source.data.nik = None
    result = KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status == 'NEEDS_REVIEW'
    assert 'MISSING_PRIORITY_FIELD' in result.review_reasons
    assert result.field_fallbacks['kewarganegaraan']['value'] == 'WNI'


def test_unreadable_candidate_warning_no_longer_blocks_export(validation_extraction, reference_date):
    source = validation_extraction;source.data.kewarganegaraan = None
    source.field_candidates['kewarganegaraan'] = ['WN1','W?I']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES','kewarganegaraan')
    result = KTPValidator(reference_date=reference_date).validate(source)
    row, issues = map_batch_result(BatchResult(1,'doc',1,'COMPLETED',result.validation_status,
        structured=result.to_dict(),source_file='fictional.jpg'))
    assert row['status'] == 'READY' and row['citizenship'] == 'WNI' and not issues
    assert 'fallback WNI' in description(BatchResult(1,'doc',1,'COMPLETED',result.validation_status,
        structured=result.to_dict()),row,issues)


def test_disabled_field_is_not_filled(validation_extraction, reference_date):
    source = validation_extraction
    source.enabled_fields = tuple(f for f in source.enabled_fields if f != 'kewarganegaraan')
    result = KTPValidator(reference_date=reference_date).validate(source)
    assert 'kewarganegaraan' not in result.field_fallbacks
    row, _ = GMVOutputMapper().map(result.to_dict(), 'fictional.jpg')
    assert row['citizenship'] is None and row['citizenship_source'] is None


@pytest.mark.parametrize('document,status,ocr', [('unknown','partial','success'),
    ('non_ktp','unsupported_document','success'), ('ktp','failed','failed')])
def test_no_default_for_failed_or_unclassified_documents(validation_extraction, reference_date, document, status, ocr):
    source = validation_extraction;source.data.kewarganegaraan = None
    source.document_type=document;source.status=status;source.ocr_status=ocr
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert not result.field_fallbacks


def test_explicit_priority_still_requires_observed_citizenship(validation_extraction, reference_date):
    source=validation_extraction;source.data.kewarganegaraan=None
    rules=ValidationRules.from_dict({'priority_fields':['nik','nama_lengkap','kewarganegaraan']})
    result=KTPValidator(rules,reference_date).validate(source)
    assert result.validation_status == 'NEEDS_REVIEW'


def test_export_summary_counts_user_defaults(validation_extraction, reference_date, tmp_path):
    from ktp_extractor.exporters.json_array import JSONExportWriter
    source=validation_extraction;source.data.kewarganegaraan=None
    validated=KTPValidator(reference_date=reference_date).validate(source)
    writer=JSONExportWriter(tmp_path)
    writer.write(BatchResult(1,'doc',1,'COMPLETED',validated.validation_status,
        source_file='fictional.jpg',relative_path='fictional.jpg',structured=validated.to_dict()))
    writer.close()
    exported=writer.finalize({'status':'COMPLETED','workers':1,'performance':{'elapsed_seconds':1},
        'summary':{'processed':1,'discovered':1,'pending':0}})
    assert exported['citizenship_defaults'] == 1
