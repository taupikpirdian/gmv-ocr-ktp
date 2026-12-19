from copy import deepcopy
from datetime import date

import pytest

from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.validators.ktp_validator import KTPValidator


@pytest.mark.parametrize('document', ['ktp', 'sim'])
@pytest.mark.parametrize('warning,field', [
    ('AMBIGUOUS_LABEL', None), ('AMBIGUOUS_LABEL', 'agama'),
    ('LOW_OCR_CONFIDENCE', None), ('LOW_OCR_CONFIDENCE', 'kewarganegaraan'),
])
def test_optional_and_general_warnings_do_not_block_identity(validation_extraction,reference_date,document,warning,field):
    source=validation_extraction;source.document_type=document
    if document=='sim':
        source.enabled_fields += ('no_sim',)
        source.data.no_sim='001234567890';source.field_confidence['no_sim']=.99
    source.status='needs_review';source.add_warning(warning,field)
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert result.validation_status==row['status']=='READY'
    assert not result.review_reasons and not issues


@pytest.mark.parametrize('field', ['nik', 'nama_lengkap'])
def test_ambiguous_identity_label_does_not_block_valid_value(validation_extraction,reference_date,field):
    validation_extraction.add_warning('AMBIGUOUS_LABEL',field)
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    assert result.validation_status=='READY'
    assert any(i.code=='AMBIGUOUS_LABEL' and not i.requires_review for i in result.issues)


@pytest.mark.parametrize('field,value', [
    ('tanggal_lahir','1995-02-31'), ('berlaku_hingga','2030-02-31'),
    ('kewarganegaraan','WNA'), ('no_sim','INVALID'),
])
def test_saved_ready_optional_suppression_stays_ready(validation_extraction,reference_date,field,value):
    from ktp_extractor.exporters.mapper import map_batch_result
    from ktp_extractor.models.batch_result import BatchResult
    payload=KTPValidator(reference_date=reference_date).validate(validation_extraction).to_dict()
    payload['data'][field]=value
    payload['field_results'][field]={'status':'ambiguous'}
    payload['field_fallbacks']={}
    payload['field_omissions']=[]
    row,issues=map_batch_result(BatchResult(1,'doc',1,'COMPLETED','READY',
        source_file='fictional.jpg',structured=payload))
    assert row['status']=='READY' and not issues


BAD_VALUES = [('rw','O01','rw'), ('rt','00I','rt'),
    ('alamat','JL CONTOH NIK: 0000000000000000','address'),
    ('tanggal_penerbitan','2030-02-31','issued_at'),
    ('jenis_kelamin','TIDAK TERBACA','gender'), ('tanggal_lahir','1995-13-40','birthdate'),
    ('pekerjaan','08-02-20-12','occupation'), ('pekerjaan','KARYAWAN 123','occupation'),
    ('pekerjaan','***','occupation')]


@pytest.mark.parametrize('field,value,output', BAD_VALUES)
def test_unclear_requested_fields_are_blank_without_review(validation_extraction,reference_date,field,value,output):
    source=validation_extraction
    if field not in source.enabled_fields:source.enabled_fields += (field,)
    setattr(source.data,field,value);source.field_confidence[field]=.99
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=='READY'
    assert field in result.field_omissions and result.normalized_data[field] is None
    assert source.to_dict()==before and result.to_dict()['data'][field]==value
    assert not any(i.requires_review for i in result.issues if i.field==field)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row[output] is None and row['status']=='READY' and not issues


@pytest.mark.parametrize('confidence', [.5,None])
def test_low_or_unknown_confidence_optional_value_is_blank(validation_extraction,reference_date,confidence):
    source=validation_extraction;source.field_confidence['tanggal_lahir']=confidence
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['birthdate'] is None and result.validation_status=='READY' and not issues
    assert source.data.tanggal_lahir==date(1995,1,1)


def test_readable_values_are_preserved(validation_extraction,reference_date):
    result=KTPValidator(reference_date=reference_date).validate(validation_extraction)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['birthdate']=='1995-01-01' and row['gender']=='MALE'
    assert row['rt']=='001' and row['rw']=='005'
    assert row['address']=='JL. CONTOH NO. 10 BLOK A' and not issues


def test_ambiguous_birth_date_is_omitted_but_candidates_retained(validation_extraction,reference_date):
    source=validation_extraction;source.data.tanggal_lahir=None
    source.field_candidates['tanggal_lahir']=['1995-01-01','1995-01-02']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES','tanggal_lahir')
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert result.validation_status=='READY' and row['birthdate'] is None and not issues
    assert result.to_dict()['field_candidates']['tanggal_lahir']==['1995-01-01','1995-01-02']


@pytest.mark.parametrize('value', ['31-12-2030','TIDAK TERBACA',None,'SEUMUR HIDUP'])
def test_ktp_validity_is_lifetime_by_user_policy(validation_extraction,reference_date,value):
    source=validation_extraction;source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga=value
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.field_fallbacks['berlaku_hingga']=={'value':'SEUMUR HIDUP','source':'USER_DEFAULT'}
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['is_lifetime'] is True and row['valid_until'] is None and not issues
    assert source.to_dict()==before


def test_ktp_lifetime_does_not_require_expiry_ocr_enabled(validation_extraction,reference_date):
    source=validation_extraction
    source.enabled_fields=tuple(f for f in source.enabled_fields if f!='berlaku_hingga')
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,_=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['is_lifetime'] is True


def test_conflicting_ktp_expiry_does_not_trigger_review(validation_extraction,reference_date):
    source=validation_extraction;source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga=None;source.field_candidates['berlaku_hingga']=['31-12-2030','31-12-2031']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES','berlaku_hingga')
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert result.validation_status=='READY' and row['is_lifetime'] is True and not issues


def test_sim_validity_is_not_overridden(validation_extraction,reference_date):
    source=validation_extraction;source.document_type='sim';source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga='31-12-2030'
    source.field_confidence['berlaku_hingga']=.99
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,_=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['is_lifetime'] is False and row['valid_until']=='2030-12-31'
    assert 'berlaku_hingga' not in result.field_fallbacks


@pytest.mark.parametrize('field', ['nik','nama_lengkap'])
def test_unreadable_nik_and_name_still_require_review(validation_extraction,reference_date,field):
    source=validation_extraction;setattr(source.data,field,None)
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=='NEEDS_REVIEW' and field not in result.field_omissions


def test_newly_approved_field_conflicts_are_omitted(validation_extraction,reference_date):
    source=validation_extraction;source.data.kecamatan=None
    source.field_candidates['kecamatan']=['CONTOH A','CONTOH B'];source.add_warning('MULTIPLE_FIELD_CANDIDATES','kecamatan')
    result=KTPValidator(reference_date=reference_date).validate(source)
    assert result.validation_status=='READY' and 'kecamatan' in result.field_omissions


def test_policy_recorded_in_excel_and_export_summary(validation_extraction,reference_date,tmp_path):
    from ktp_extractor.exporters.excel import description
    from ktp_extractor.exporters.json_array import JSONExportWriter
    from ktp_extractor.exporters.mapper import map_batch_result
    from ktp_extractor.models.batch_result import BatchResult
    source=validation_extraction;source.data.rw='O01'
    validated=KTPValidator(reference_date=reference_date).validate(source)
    item=BatchResult(1,'doc',1,'COMPLETED',validated.validation_status,source_file='fictional.jpg',
        relative_path='fictional.jpg',structured=validated.to_dict())
    row,issues=map_batch_result(item)
    note=description(item,row,issues)
    assert 'Kolom dikosongkan' in note and 'RW' in note and 'SEUMUR HIDUP' in note
    writer=JSONExportWriter(tmp_path);writer.write(item);writer.close()
    summary=writer.finalize({'status':'COMPLETED','workers':1,'performance':{'elapsed_seconds':1},
        'summary':{'processed':1,'discovered':1,'pending':0}})
    assert summary['ktp_lifetime_defaults']==1
    assert summary['optional_fields_omitted']=={'rw':1}
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET
    with ZipFile(tmp_path/'ready_result.xlsx') as archive:
        sheet=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    assert sheet.find(".//s:c[@r='AA2']/s:is/s:t",ns).text == 'SEUMUR HIDUP'
