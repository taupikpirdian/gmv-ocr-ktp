from copy import deepcopy

import pytest
from PIL import Image

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.pipeline import ExtractionPipeline


def observation(text,box,confidence=1.):
    left,top,right,bottom=box
    return OCRLine(text,confidence,[[left,top],[right,top],[right,bottom],[left,bottom]])


@pytest.mark.parametrize('recovered,expected_status', [
    (['001234567890'],'READY'), (['O01234567890'],'NEEDS_REVIEW'),
    (['001234567890','001234567891'],'NEEDS_REVIEW'), (None,'NEEDS_REVIEW'),
])
@pytest.mark.parametrize('expiry_label',['Berlaku','Beriaku','Nerlaku'])
def test_sim_merged_number_and_expiry_get_one_bounded_recovery(tmp_path,recovered,expected_status,expiry_label):
    path=tmp_path/'fictional.png';Image.new('RGB',(600,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
        observation('Nama: BUDI FIKTIF',(100,80,400,100)),
        observation('Pekerjaan: SWASTA',(100,160,400,180)),
        observation('No. SIM',(100,200,180,220)),
        observation(expiry_label+' s/d: O01234567890',(100,203,380,238)),
    ])
    class Engine:
        def __init__(self):self.calls=[]
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls.append(array.shape)
            if len(self.calls)==1:return deepcopy(primary)
            if recovered is None:raise RuntimeError('optional recovery failed')
            return OCRResult('mock','none','sample_001',success=True,
                lines=[observation(text,(10,10,180,55)) for text in recovered])
    engine=Engine();result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert result.validation_status==expected_status
    assert len(engine.calls)==2
    assert engine.calls[1][0]<100 and engine.calls[1][1]<engine.calls[0][1]*2
    if expected_status=='READY':
        assert result.extraction.data.no_sim=='001234567890'
        assert result.field_results['no_sim'].ocr_confidence==1.
        assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'
    else:
        assert result.extraction.data.no_sim is None


@pytest.mark.parametrize('number,expiry,expected', [
    ('No. SIM: 001234567890','Berlaku s/d: 30-12-2030','READY'),
    ('No. SIM','Berlaku s/d: 30-12-2030','NEEDS_REVIEW'),
])
def test_sim_without_merged_observation_does_not_trigger_second_ocr(tmp_path,number,expiry,expected):
    path=tmp_path/'fictional.png';Image.new('RGB',(600,500),'white').save(path)
    class Engine:
        def __init__(self):self.calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            return OCRResult('mock','none','sample_001',success=True,lines=[
                observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
                observation('Nama: BUDI FIKTIF',(100,80,400,100)),
                observation(number,(100,200,400,220)),
                observation(expiry,(100,230,400,250)),
            ])
    engine=Engine();result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert result.validation_status==expected
    assert engine.calls==1


def test_missing_number_under_normal_expiry_box_gets_a_bounded_retry(tmp_path):
    path=tmp_path/'fictional.png';Image.new('RGB',(600,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
        observation('Nama: BUDI FIKTIF',(100,80,400,100)),
        observation('No. SIM',(100,200,180,220)),
        observation('Berlaku s/d: 30-12-2030',(100,216,300,232)),
    ])
    class Engine:
        def __init__(self):self.calls=[]
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls.append(array.shape)
            if len(self.calls)==1:return deepcopy(primary)
            # The crop extends beyond the expiry text, so no trailing ID digit is cut off.
            assert array.shape[1] >= 600
            return OCRResult('mock','none',image_id,success=True,
                lines=[observation('001234567890',(5,10,450,55),.96)])
    engine=Engine();result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert len(engine.calls)==2
    assert result.validation_status=='READY'
    assert result.extraction.data.no_sim=='001234567890'
    assert result.extraction.field_confidence['no_sim']==.96


@pytest.mark.parametrize('invalid', [False, True])
def test_damaged_merged_observation_recovers_missing_or_invalid_number(tmp_path, invalid):
    path=tmp_path/'fictional.png'; Image.new('RGB',(600,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
        observation('Nama: BUDI FIKTIF',(100,80,400,100)),
        observation('No. SIM',(100,200,180,220)),
        observation('Berke 90: 001234567890',(100,200,400,255)),
    ])
    if invalid:
        primary.lines.append(observation('VSS70470',(200,198,400,230)))
    class Engine:
        calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            if self.calls==1:return deepcopy(primary)
            return OCRResult('mock','none',image_id,success=True,lines=[
                observation('001234567890',(10,10,450,55),.95)])
    engine=Engine(); result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert engine.calls==2
    assert result.validation_status=='READY'
    assert result.extraction.data.no_sim=='001234567890'
    assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'
    assert result.extraction.field_confidence['no_sim']==.95


@pytest.mark.parametrize('retry', ['labelled', 'bare', 'conflict', 'failed'])
def test_missing_label_inside_merged_personal_block_requires_new_observed_label(tmp_path,retry):
    path=tmp_path/'fictional.png'; Image.new('RGB',(600,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
        observation('Nama: BUDI FIKTIF',(100,80,400,100)),
        observation('Pekerjaan: SWASTA',(100,160,400,180)),
        observation('unreadable: 999999999999',(100,178,400,235)),
    ])
    class Engine:
        calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            if self.calls==1:return deepcopy(primary)
            assert array.shape[0] < 200 and array.shape[1] < 1200
            if retry=='failed':raise RuntimeError('optional retry failed')
            observations=[observation('001234567890',(300,60,650,105),.96)]
            if retry!='bare':observations.append(observation('No. SIM',(10,60,240,105),.6))
            if retry=='conflict':observations.append(observation('001234567891',(300,65,650,110),.96))
            return OCRResult('mock','none',image_id,success=True,lines=observations)
    engine=Engine(); result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert engine.calls==2
    assert result.extraction.data.nama_lengkap=='BUDI FIKTIF'
    assert result.validation_status==('READY' if retry=='labelled' else 'NEEDS_REVIEW')
    if retry=='labelled':
        assert result.extraction.data.no_sim=='001234567890'
        assert result.extraction.field_confidence['no_sim']==.96
        assert max(result.extraction.field_sources['no_sim']) >= len(primary.lines)


@pytest.mark.parametrize('conflict', [False, True])
def test_readable_or_conflicting_numbers_are_not_replaced_by_retry(tmp_path,conflict):
    path=tmp_path/'fictional.png'; Image.new('RGB',(600,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,45)),
        observation('Nama: BUDI FIKTIF',(100,80,400,100)),
        observation('No. SIM: 001234567890',(100,200,400,220)),
        observation('Berke 90: 999999999999',(100,200,400,255)),
    ])
    if conflict:primary.lines.append(observation('No. SIM: 001234567891',(100,260,400,280)))
    class Engine:
        calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            assert self.calls==1
            return deepcopy(primary)
    engine=Engine(); result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert engine.calls==1
    assert result.validation_status==('NEEDS_REVIEW' if conflict else 'READY')
