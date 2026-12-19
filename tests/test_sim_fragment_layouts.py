import pytest
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from test_passport_layouts import line


@pytest.mark.parametrize('label', ['Vo. SIM', 'O. SI', 'No. SIP', 'No. SIM'])
def test_sim_number_uses_own_geometry_despite_tall_reordered_expiry(label):
    observations=[line('SURAT IZIN MENGEMUDI',50,20,400),
        line('Nama: ORANG FIKTIF',80,100,300),
        line('Tgl.Lahir: 01-01-1990',220,220,280),
        line('Peker aan',220,280,95), line(': SWASTA',350,280,120),
        line(label,220,310,80), line(': 0012345678901',350,310,180),
        line('Berlaku s/d: 30-12-2030',220,305,300,height=43)]
    result=KTPParser().parse(OCRResult('mock','fictional','sample_001',success=True,lines=observations))
    assert result.data.no_sim=='0012345678901'
    assert set(result.field_sources['no_sim'])=={5,6}
    assert KTPValidator().validate(result).validation_status=='READY'


def test_sim_footer_number_cannot_be_selected_using_a_distant_label():
    observations=[line('SURAT IZIN MENGEMUDI',50,20,400),
        line('Nama: ORANG FIKTIF',80,100,300),line('Vo. SIM',220,310,80),
        line('Berlaku s/d: 30-12-2030',220,340,300),
        line('0012345678901',350,450,180)]
    result=KTPParser().parse(OCRResult('mock','fictional','sample_001',success=True,lines=observations))
    assert result.data.no_sim is None


def test_two_numbers_beside_damaged_sim_label_remain_a_conflict():
    observations=[line('SURAT IZIN MENGEMUDI',50,20,400),
        line('Nama: ORANG FIKTIF',80,100,300),line('Vo. SIM',220,310,80),
        line('0012345678901',350,310,180),line('0012345678902',350,311,180)]
    result=KTPParser().parse(OCRResult('mock','fictional','sample_001',success=True,lines=observations))
    assert result.data.no_sim is None
    assert KTPValidator().validate(result).validation_status=='NEEDS_REVIEW'
