from copy import deepcopy
import pytest
from PIL import Image
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.models.ocr_result import OCRResult
from test_ktp_fragment_identity import document
from test_passport_layouts import line


@pytest.mark.parametrize('retry,expected', [
    (['0000000101900001'], '0000000101900001'),
    (['0000000106900001'], '0000000106900001'),
    (['0000010101900001'], None),
    (['0000000101900001', '0000000101900002'], None),
    (['O000000101900001'], '0000000106900001'),
    (None, '0000000106900001'),
])
def test_nik_retry_selects_only_an_observed_corroborated_number(tmp_path,retry,expected):
    path=tmp_path/'fictional.png';Image.new('RGB',(1000,500),'white').save(path)
    primary=document()
    primary.lines[3].text=': 0000000106900001'
    class Engine:
        calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            if self.calls==1:return deepcopy(primary)
            assert array.shape[0] < 120
            if retry is None:raise RuntimeError('optional retry failed')
            return OCRResult('mock','fictional',image_id,success=True,
                lines=[line(text,10,10,500,confidence=.94) for text in retry])
    engine=Engine()
    result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert engine.calls==2
    assert result.extraction.data.nik==expected
    assert result.extraction.data.nama_lengkap=='ORANG FIKTIF'
    assert result.validation_status==('NEEDS_REVIEW' if expected is None else 'READY')
    if expected=='0000000101900001':
        assert result.extraction.field_confidence['nik']==.94
        assert any(w.code=='NIK_REOBSERVED' for w in result.extraction.warnings)
        assert max(result.extraction.field_sources['nik']) >= len(primary.lines)


def test_matching_nik_and_birth_need_no_retry(tmp_path):
    path=tmp_path/'fictional.png';Image.new('RGB',(1000,500),'white').save(path)
    class Engine:
        calls=0
        def initialize(self):pass
        def infer(self,array,image_id):
            self.calls+=1
            return deepcopy(document())
    engine=Engine();result=ExtractionPipeline(engine=engine).extract_validated(path)
    assert engine.calls==1
    assert result.validation_status=='READY'
