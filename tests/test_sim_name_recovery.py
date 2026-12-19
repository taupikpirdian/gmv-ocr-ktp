from copy import deepcopy
import pytest
from PIL import Image
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.pipeline import ExtractionPipeline
from test_sim_number_recovery import observation


@pytest.mark.parametrize('retry,expected', [
    (['Nama: ORANG FIKTIF'],'ORANG FIKTIF'),
    (['Nama: ORANG FIKTIF','Nama: ORANG LAIN'],None),
    (['ALAMAT: JL FIKTIF'],None), (None,None)])
@pytest.mark.parametrize('damaged_name',['NamamAN JL FIKTIF APT CONTOH','ama : EDOURI SELATAN'])
def test_sim_merged_name_and_address_get_a_bounded_name_retry(tmp_path,retry,expected,damaged_name):
    path=tmp_path/'fictional.png';Image.new('RGB',(700,500),'white').save(path)
    primary=OCRResult('mock','none','sample_001',success=True,lines=[
        observation('SURAT IZIN MENGEMUDI',(50,20,500,40)),
        observation(damaged_name,(90,80,550,124)),
        observation('RT: 01/02 FIKTIF',(200,126,500,144)),
        observation('Tempat & : JAKARTA',(200,160,400,180)),
        observation('No. SIM: 001234567890',(200,240,500,260)),
        observation('Berlaku s/d: 01-01-2030',(200,270,500,290)),
    ])
    class Engine:
        def __init__(self):self.calls=[]
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls.append(array.shape)
            if len(self.calls)==1:return deepcopy(primary)
            assert array.shape[0] <= 70
            if retry is None:raise RuntimeError('optional retry failed')
            return OCRResult('mock','none',image_id,success=True,lines=[
                observation(text,(10,5,400,55),.97) for text in retry])
    engine=Engine();result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert len(engine.calls)==2
    assert result.extraction.data.nama_lengkap==expected
    assert result.extraction.data.no_sim=='001234567890'
    assert result.validation_status==('READY' if expected else 'NEEDS_REVIEW')
    if expected:
        assert result.extraction.field_confidence['nama_lengkap']==.97
        assert max(result.extraction.field_sources['nama_lengkap'])>=len(primary.lines)
