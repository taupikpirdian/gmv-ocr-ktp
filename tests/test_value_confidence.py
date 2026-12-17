"""Fictional OCR observations: label confidence must not override readable values."""
import pytest

from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules, ReviewRules

STRICT_CONFIDENCE=ValidationRules(review=ReviewRules(low_priority_field_confidence=True))


def line(text, confidence, x, y, right):
    return OCRLine(text, confidence, [[x,y],[right,y],[right,y+20],[x,y+20]])


@pytest.mark.parametrize('document', ['ktp', 'sim'])
@pytest.mark.parametrize('following_row', [False, True])
@pytest.mark.parametrize('label_confidence,value_confidence,expected', [
    (.5,1.,'READY'), (None,1.,'READY'), (1.,.5,'NEEDS_REVIEW'),
    (1.,None,'NEEDS_REVIEW'),
])
def test_identity_confidence_comes_from_value_observations(document,following_row,label_confidence,value_confidence,expected):
    lines = ([line('PROVINSI JAWA BARAT',1.,40,20,900),
              line('KOTA BANDUNG',1.,40,50,900)] if document=='ktp' else
             [line('SURAT IZIN MENGEMUDI',1.,40,20,900)])
    identifier='nik' if document=='ktp' else 'no_sim'
    for label,value,y in [('NIK' if document=='ktp' else 'No. SIM',
                            '0000000000000000' if document=='ktp' else '001234567890',100),
                           ('Nama','BUDI FIKTIF',200)]:
        lines.extend([line(label,label_confidence,40,y,230),
                      line(value,value_confidence,330,y+35 if following_row else y,950)])
    extraction=KTPParser().parse(OCRResult('mock','none','sample_001',success=True,lines=lines))
    result=KTPValidator(STRICT_CONFIDENCE).validate(extraction)
    assert result.validation_status==expected
    assert extraction.data.nama_lengkap=='BUDI FIKTIF'
    for field in (identifier,'nama_lengkap'):
        assert result.field_results[field].status=='valid'
        assert result.field_results[field].ocr_confidence==value_confidence
        # Both label and value remain traceable even though only values are scored.
        assert len(extraction.field_sources[field])==2


def test_combined_label_and_value_retains_observed_low_confidence():
    lines=[line('PROVINSI JAWA BARAT',1.,40,20,900),
           line('KOTA BANDUNG',1.,40,50,900),
           line('NIK: 0000000000000000',1.,40,100,950),
           line('Nama: NAMA FIKTIF',.5,40,200,950)]
    extraction=KTPParser().parse(OCRResult('mock','none','sample_001',success=True,lines=lines))
    result=KTPValidator(STRICT_CONFIDENCE).validate(extraction)
    assert result.validation_status=='NEEDS_REVIEW'
    assert result.field_results['nama_lengkap'].ocr_confidence==.5
