"""Fictional data only. Writer scale test does not invoke OCR."""
import copy
import csv
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import stat
import threading
from time import sleep
import pytest
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult,OCRLine
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.exporters.mapper import GMVOutputMapper,OUTPUT_FIELDS,FIELD_MAPPING,validate_record
from ktp_extractor.exporters.json_array import IncrementalJSONArray,JSONExportWriter
from ktp_extractor.batch.configuration import BatchConfig,OutputConfig
from ktp_extractor.batch.processor import BatchProcessor
from ktp_extractor.batch.control import BatchControl
from batch_fakes import FakeRuntime


def payload(**data):
    return {'document_type':'ktp','data':data,'field_results':{},'warnings':[]}


@pytest.mark.parametrize('value,expected', [
    ('* : BUDHA', 'BUDHA'), (' : * BUDHA * : ', 'BUDHA'),
    ('• ： ISLAM |', 'ISLAM'), ('* : ', None),
    ('_: KARYAWAN SWASTA', 'KARYAWAN SWASTA'),
    ('= ¡ ¿ < % $ | ! " › + © ® # KARYAWAN _*| SWASTA', 'KARYAWAN SWASTA'),
])
def test_ocr_boundary_symbols_are_removed_from_export_values(value, expected):
    source = payload(agama=value)
    before = copy.deepcopy(source)
    row, _ = GMVOutputMapper().map(source, 'fictional.jpg')
    assert row['religion'] == expected
    assert source == before


@pytest.mark.parametrize('field', [
    'nama_lengkap', 'tempat_lahir', 'alamat', 'kelurahan_desa', 'kecamatan',
    'kabupaten_kota', 'provinsi', 'agama', 'status_perkawinan', 'pekerjaan', 'tempat_penerbitan',
])
def test_noise_cleaning_applies_to_every_text_field(field):
    source = payload(**{field: '_: CONTOH_*| TEKS ©'})
    before = copy.deepcopy(source)
    row, _ = GMVOutputMapper().map(source, 'original_file.jpg')
    assert row[FIELD_MAPPING[field]] == 'CONTOH TEKS'
    assert source == before
    assert row['source_file'] == 'original_file.jpg'


@pytest.mark.parametrize('value', ['08-02-20-12', '2026-12-17', 'KARYAWAN 123', 'SWASTA ²',
                                  'PEGAWAI １２', '***', 123])
def test_invalid_occupation_is_blank_even_for_saved_ready_result(value):
    source = payload(pekerjaan=value)
    source['validation_status'] = 'READY'
    original = copy.deepcopy(source)
    row, issues = GMVOutputMapper().map(source, 'fictional.jpg')
    assert row['occupation'] is None
    assert row['status'] == 'READY' and not issues
    assert source == original


def test_export_cleaning_preserves_meaningful_punctuation():
    source = payload(nama_lengkap="* : Dr. D'CONTOH, S.H.",
                     alamat=': JL. CONTOH A:3 NO. 1/2 - BLOK B',
                     pekerjaan='* : KARYAWAN SWASTA')
    row, _ = GMVOutputMapper().map(source, 'original*:name.jpg')
    assert row['name'] == "Dr. D'CONTOH, S.H."
    assert row['address'] == 'JL. CONTOH A:3 NO. 1/2 - BLOK B'
    assert row['occupation'] == 'KARYAWAN SWASTA'
    assert row['source_file'] == 'original*:name.jpg'


def test_exact_schema_mapping_and_no_mutation():
    values={key:'NILAI FIKTIF' for key in FIELD_MAPPING}
    values.update(nik='0000000000000000',no_sim='001234567890',tanggal_lahir='1953-11-05',jenis_kelamin='LAKI-LAKI',
        golongan_darah='AB',rt='008',rw='016',kewarganegaraan='WNI',berlaku_hingga='SEUMUR HIDUP',
        tanggal_penerbitan='02-10-2015')
    source=payload(**values);original=copy.deepcopy(source)
    mapped,issues=GMVOutputMapper().map(source,'KTP fiktif é_日本.jpeg')
    assert tuple(mapped)==OUTPUT_FIELDS and len(mapped)==29
    assert mapped['document_type']=='KTP'
    assert mapped['source_file']=='KTP fiktif é_日本.jpeg'
    assert mapped['nik']=='0000000000000000' and mapped['rt']=='008' and mapped['rw']=='016'
    assert mapped['no_sim']=='001234567890'
    assert mapped['birthdate']=='1953-11-05' and mapped['issued_at']=='2015-10-02'
    assert mapped['gender']=='MALE' and mapped['blood_type']=='AB'
    assert mapped['citizenship']=='WNI' and mapped['nationality_code']=='ID'
    assert mapped['is_lifetime'] is True and mapped['valid_until'] is None
    for internal,external in FIELD_MAPPING.items():
        if internal not in {'nik','no_sim','tanggal_lahir','jenis_kelamin','golongan_darah','rt','rw','kewarganegaraan','berlaku_hingga','tanggal_penerbitan'}:
            assert mapped[external]=='NILAI FIKTIF'
    assert source==original and not issues

@pytest.mark.parametrize('value,expected',[('LAKI-LAKI','MALE'),('PEREMPUAN','FEMALE'),('?',None)])
def test_gender(value,expected):assert GMVOutputMapper().map(payload(jenis_kelamin=value),'a.jpg')[0]['gender']==expected

@pytest.mark.parametrize('value,expected',[('A','A'),('b','B'),('AB','AB'),('O','O'),('-',None),('',None),('?',None)])
def test_blood(value,expected):assert GMVOutputMapper().map(payload(golongan_darah=value),'a.jpg')[0]['blood_type']==expected

@pytest.mark.parametrize('value,citizenship,code',[('WNI','WNI','ID'),('WNA','WNA',None),('WNA JEPANG','WNA','JP'),
    ('WNA JP','WNA','JP'),('WNA NEGARA TIDAK DIKENAL','WNA',None),('?',None,None)])
def test_nationality(value,citizenship,code):
    row,_=GMVOutputMapper().map(payload(kewarganegaraan=value),'a.jpg')
    assert row['citizenship']==citizenship and row['nationality_code']==code

@pytest.mark.parametrize('value,expiry,lifetime',[('SEUMUR HIDUP',None,True),('31-12-2030','2030-12-31',False),
    ('2030-12-31','2030-12-31',False),(None,None,None),('TIDAK TERBACA',None,None),('31-02-2030',None,None)])
def test_lifetime(value,expiry,lifetime):
    row,_=GMVOutputMapper().map(payload(berlaku_hingga=value),'a.jpg')
    assert row['valid_until']==expiry and row['is_lifetime'] is lifetime

@pytest.mark.parametrize('nik',['0000','00000000000000000','O000000000000000','０'*16,''])
def test_invalid_nik_null(nik):assert GMVOutputMapper().map(payload(nik=nik),'a.jpg')[0]['nik'] is None

def test_ambiguous_and_disabled_fields_null():
    source=payload(nik='0000000000000000',nama_lengkap='NAMA FIKTIF',tanggal_lahir=date(1990,1,1))
    source['field_candidates']={'nik':['0000000000000000','1111111111111111'],'tanggal_lahir':['01-01-1990','02-01-1990']}
    row,issues=GMVOutputMapper().map(source,'a.jpg')
    assert row['nik'] is None and row['birthdate'] is None and row['name']=='NAMA FIKTIF'
    assert row['religion'] is None and row['is_lifetime'] is None and issues

def fixture_with_footer():
    source=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    source['image_size']=[1600,900]
    for text,x,y,width in [('JAKARTA UTARA',1150,720,390),('02-10-2015',1150,765,300)]:
        source['lines'].append({'text':text,'confidence':.91,'bounding_box':[[x,y],[x+width,y],[x+width,y+25],[x,y+25]]})
    return source


def test_issued_fields_and_birth_date_separation():
    source=fixture_with_footer();source['lines'].reverse()
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tempat_penerbitan=='JAKARTA UTARA'
    assert result.data.tanggal_penerbitan==date(2015,10,2)
    assert result.data.tanggal_lahir==date(1995,1,1)
    assert result.field_confidence['tanggal_penerbitan']==.91
    assert result.data.berlaku_hingga=='SEUMUR HIDUP'


def test_header_not_issued_place_and_missing_boxes():
    source=fixture_with_footer();source['lines']=[r for r in source['lines'] if r['text']!='JAKARTA UTARA']
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tempat_penerbitan is None and result.data.tanggal_penerbitan==date(2015,10,2)
    for row in source['lines']:row['bounding_box']=[]
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tempat_penerbitan is None and result.data.tanggal_penerbitan is None


def test_invalid_issued_date_and_conflicts():
    source=fixture_with_footer();source['lines'][-1]['text']='31-02-2015'
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tanggal_penerbitan is None and result.field_candidates['tanggal_penerbitan']==['31-02-2015']
    source=fixture_with_footer();extra=copy.deepcopy(source['lines'][-1]);extra['text']='03-10-2015'
    for point in extra['bounding_box']:point[1]+=50
    source['lines'].append(extra)
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tanggal_penerbitan is None
    assert any(w.code=='MULTIPLE_FIELD_CANDIDATES' and w.field=='tanggal_penerbitan' for w in result.warnings)


def test_arrays_incremental_and_no_overwrite(tmp_path):
    path=tmp_path/'results.json';writer=IncrementalJSONArray(path)
    row,_=GMVOutputMapper().map(payload(nama_lengkap='NAMA FIKTIF'),'a.jpg')
    writer.append(row);assert not path.exists()
    writer.append(row);writer.finalize()
    assert len(json.loads(path.read_text()))==2 and tuple(json.loads(path.read_text())[0])==OUTPUT_FIELDS
    assert stat.S_IMODE(path.stat().st_mode)==0o600
    with pytest.raises(FileExistsError):IncrementalJSONArray(path)


def test_empty_and_partial_json(tmp_path):
    writer=IncrementalJSONArray(tmp_path/'results.json');writer.finalize(partial=True)
    assert json.loads((tmp_path/'results.partial.json').read_text())==[]
    assert not (tmp_path/'results.json').exists()


def test_large_writer_50000_objects(tmp_path):
    writer=IncrementalJSONArray(tmp_path/'results.json')
    row,_=GMVOutputMapper().map(payload(nik='0000000000000000'),'fictitious.png')
    for _ in range(50000):writer.append(row)
    assert writer.count==50000;writer.finalize()
    with (tmp_path/'results.json').open(encoding='utf-8') as stream:records=json.load(stream)
    assert len(records)==50000
    assert all(tuple(record)==OUTPUT_FIELDS and record['nik']=='0000000000000000' for record in records)
    for record in records:validate_record(record)

@pytest.mark.parametrize('workers',[1,2])
def test_export_batch_parallel_failures_duplicate_names(tmp_path,workers):
    from batch_fakes import ExportRuntime
    root=tmp_path/'input';root.mkdir()
    for subfolder in ('a','b'):
        folder=root/subfolder;folder.mkdir();(folder/'KTP 日本 é.jpeg').write_text('ok')
    (root/'broken.jpg').write_text('corrupt');(root/'invoice.png').write_text('unsupported')
    (root/'review.png').write_text('review')
    cfg=BatchConfig(workers=workers,output=OutputConfig(save_structured_results=True))
    processor=BatchProcessor(cfg,runtime_factory=ExportRuntime)
    result=processor.run(root,tmp_path/'out',limit=None,interactive=False)
    directory=processor.run_directory
    records=json.loads((directory/'results.json').read_text())
    failed=json.loads((directory/'failed.json').read_text())
    summary=json.loads((directory/'summary.json').read_text())
    assert summary['input_path']==str(root.resolve())
    assert len(records)==3 and len(failed)==2 and summary['processed']==5
    assert summary['extracted']==summary['ready']+summary['needs_review']==3
    assert summary['failed']==1 and summary['unsupported']==1
    assert summary['extracted']+summary['failed']+summary['unsupported']==summary['processed']
    assert sum(row['source_file']=='KTP 日本 é.jpeg' for row in records)==2
    assert all(row['status'] in {'READY','NEEDS_REVIEW'} for row in records)
    assert all(row['status'] in {'FAILED','UNSUPPORTED'} for row in failed)
    assert all(tuple(row)==OUTPUT_FIELDS for row in records)
    with (directory/'manifest.csv').open() as stream:manifest=list(csv.DictReader(stream))
    assert {'a/KTP 日本 é.jpeg','b/KTP 日本 é.jpeg'}.issubset({r['relative_path'] for r in manifest})
    assert len({r['document_id'] for r in manifest})==5
    assert 'KTP 日本' not in (directory/'batch_summary.json').read_text()
    assert 'NAMA FIKTIF' not in (directory/'batch_report.md').read_text()
    assert result['status']=='COMPLETED' and not list(directory.glob('*.tmp'))
    for path in directory.iterdir():assert stat.S_IMODE(path.stat().st_mode)==(0o700 if path.is_dir() else 0o600)
    copies=directory/'failure-images/batch-001'
    assert (copies/'broken.jpg').read_bytes()==(root/'broken.jpg').read_bytes()
    assert (copies/'invoice.png').read_bytes()==(root/'invoice.png').read_bytes()
    assert len(list(copies.rglob('*')))==2
    assert summary['failure_images_copied']==2
    assert (directory/'review-images/batch-001/review.png').read_bytes()==(root/'review.png').read_bytes()
    assert summary['review_images']['images_copied']==1
    assert summary['success_images']['images_copied']==2
    assert len(list((directory/'success-images').rglob('*.jpeg')))==2


def test_partial_batch_cancellation(tmp_path):
    from batch_fakes import ExportRuntime
    root=tmp_path/'input';root.mkdir()
    for i in range(20):(root/f'{i:03d}.jpg').write_text('slow')
    control=BatchControl()
    def progress(snapshot,sample):
        if snapshot.processed>=2:control.stop()
    cfg=BatchConfig(workers=2,queue_size=2,output=OutputConfig(save_structured_results=True))
    processor=BatchProcessor(cfg,control=control,runtime_factory=ExportRuntime,progress_callback=progress)
    result=processor.run(root,tmp_path/'out',interactive=False)
    directory=processor.run_directory
    records=json.loads((directory/'results.partial.json').read_text())
    summary=json.loads((directory/'summary.json').read_text())
    assert summary['input_path']==str(root.resolve())
    assert result['status']=='CANCELLED' and len(records)==summary['extracted']
    assert summary['processed']+summary['cancelled']==20
    assert not (directory/'results.json').exists()
    assert json.loads((directory/'failed.partial.json').read_text())==[]


def test_explicit_fields_are_null_in_export(tmp_path):
    from batch_fakes import ExportRuntime
    # Mapper only sees serialized enabled fields; disabled fields never inferred.
    source=payload(nama_lengkap='NAMA FIKTIF')
    row,_=GMVOutputMapper().map(source,'a.jpg')
    assert row['type'] == 'INDIVIDUAL'
    assert all(row[k] is None for k in OUTPUT_FIELDS if k not in {'source_file','document_type','status','name','type'})


def test_no_expiry_or_birth_date_used_as_issue():
    source=fixture_with_footer();source['lines']=source['lines'][:-2]
    source['lines'][-1]['text']='Berlaku Hingga : 31-12-2030'
    parsed=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    row,_=GMVOutputMapper().map(parsed.to_dict(),'a.jpg')
    assert row['birthdate']=='1995-01-01' and row['valid_until']=='2030-12-31'
    assert row['issued_at'] is None and row['issued_in'] is None

@pytest.mark.parametrize('scale',[.3,3.0])
def test_footer_relative_coordinates(scale):
    source=fixture_with_footer()
    for line in source['lines']:
        line['bounding_box']=[[x*scale+100,y*scale+40] for x,y in line['bounding_box']]
    result=KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(OCRResult.from_dict(source))
    assert result.data.tempat_penerbitan=='JAKARTA UTARA'
    assert result.data.tanggal_penerbitan==date(2015,10,2)


def test_finalization_does_not_replace_existing_output(tmp_path):
    writer=IncrementalJSONArray(tmp_path/'results.json')
    row,_=GMVOutputMapper().map(payload(),'a.jpg');writer.append(row)
    (tmp_path/'results.json').write_text('[{"existing":true}]')
    with pytest.raises(FileExistsError):writer.finalize()
    assert json.loads((tmp_path/'results.json').read_text())==[{'existing':True}]
    writer.stream.close()
