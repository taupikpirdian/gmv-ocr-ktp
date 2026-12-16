from copy import deepcopy
from datetime import date

import pytest

from ktp_extractor.exporters.mapper import GMVOutputMapper
from ktp_extractor.validators.ktp_validator import KTPValidator


@pytest.fixture
def sim_extraction(validation_extraction):
    source = validation_extraction
    source.document_type = 'sim'
    source.enabled_fields += ('no_sim',)
    source.data.no_sim = '001234567890'
    source.field_confidence['no_sim'] = .99
    return source


FIELDS=[('pekerjaan','occupation'),('kecamatan','district'),('tempat_lahir','birthplace'),
    ('golongan_darah','blood_type'),('tempat_penerbitan','issued_in'),('agama','religion'),
    ('kelurahan_desa','village'),('status_perkawinan','marital_status'),('provinsi','province'),('kabupaten_kota','city')]


@pytest.mark.parametrize('field,output',FIELDS)
def test_additional_ambiguous_fields_are_blank_and_do_not_require_review(validation_extraction,reference_date,field,output):
    source=validation_extraction
    if field not in source.enabled_fields:source.enabled_fields += (field,)
    setattr(source.data,field,None)
    source.field_candidates[field]=['CONTOH A','CONTOH B']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES',field)
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=reference_date).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert result.validation_status=='READY' and row[output] is None and not issues
    assert field in result.field_omissions and result.normalized_data[field] is None
    assert source.to_dict()==before


@pytest.mark.parametrize('value',[None,'TIDAK TERBACA','31-02-2030'])
def test_sim_unreadable_expiry_defaults_from_processing_date(sim_extraction,value):
    source=sim_extraction;source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga=value;source.field_confidence['berlaku_hingga']=.99
    before=deepcopy(source.to_dict())
    result=KTPValidator(reference_date=date(2020,1,1),processing_date=date(2026,12,16)).validate(source)
    assert result.policy['processing_date']=='2026-12-16'
    assert result.field_fallbacks['berlaku_hingga']=={'value':'2028-12-16','source':'USER_DEFAULT'}
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['valid_until']=='2028-12-16' and row['is_lifetime'] is False
    assert row['status']=='READY' and not issues and source.to_dict()==before


def test_sim_readable_expiry_preserved(sim_extraction,reference_date):
    source=sim_extraction;source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga='31-12-2030';source.field_confidence['berlaku_hingga']=.99
    result=KTPValidator(reference_date=reference_date,processing_date=date(2026,12,16)).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['valid_until']=='2030-12-31' and row['is_lifetime'] is False and not issues
    assert 'berlaku_hingga' not in result.field_fallbacks


def test_sim_conflicting_expiry_and_low_confidence_use_default(sim_extraction,reference_date):
    source=sim_extraction;source.enabled_fields += ('berlaku_hingga',)
    source.data.berlaku_hingga='31-12-2030';source.field_confidence['berlaku_hingga']=.5
    source.field_candidates['berlaku_hingga']=['31-12-2030','31-12-2031']
    source.add_warning('MULTIPLE_FIELD_CANDIDATES','berlaku_hingga')
    result=KTPValidator(reference_date=reference_date,processing_date=date(2026,12,16)).validate(source)
    row,issues=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['valid_until']=='2028-12-16' and row['status']=='READY' and not issues
    assert result.to_dict()['field_candidates']['berlaku_hingga']==['31-12-2030','31-12-2031']


def test_sim_expiry_handles_leap_day(validation_extraction,reference_date):
    source=validation_extraction;source.document_type='sim';source.data.berlaku_hingga=None
    result=KTPValidator(reference_date=reference_date,processing_date=date(2024,2,29)).validate(source)
    row,_=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['valid_until']=='2026-02-28' and row['is_lifetime'] is False


def test_ktp_remains_lifetime_and_nik_name_remain_required(validation_extraction,reference_date):
    source=validation_extraction;source.data.nama_lengkap=None
    result=KTPValidator(reference_date=reference_date,processing_date=date(2026,12,16)).validate(source)
    row,_=GMVOutputMapper().map(result.to_dict(),'fictional.jpg')
    assert row['is_lifetime'] is True and row['valid_until'] is None
    assert result.validation_status=='NEEDS_REVIEW' and 'nama_lengkap' not in result.field_omissions


def test_sim_default_recorded_in_summary_and_notes(validation_extraction,reference_date,tmp_path):
    from ktp_extractor.exporters.json_array import JSONExportWriter
    from ktp_extractor.exporters.excel import description
    from ktp_extractor.exporters.mapper import map_batch_result
    from ktp_extractor.models.batch_result import BatchResult
    source=validation_extraction;source.document_type='sim';source.data.berlaku_hingga=None
    validated=KTPValidator(reference_date=reference_date,processing_date=date(2026,12,16)).validate(source)
    item=BatchResult(1,'doc',1,'COMPLETED',validated.validation_status,source_file='fictional.jpg',
        relative_path='fictional.jpg',structured=validated.to_dict())
    row,issues=map_batch_result(item)
    assert 'fallback 2 tahun' in description(item,row,issues) and '2028-12-16' in description(item,row,issues)
    writer=JSONExportWriter(tmp_path);writer.write(item);writer.close()
    summary=writer.finalize({'status':'COMPLETED','workers':1,'performance':{'elapsed_seconds':1},
        'summary':{'processed':1,'discovered':1,'pending':0}})
    assert summary['sim_validity_defaults']==1 and summary['ktp_lifetime_defaults']==0
