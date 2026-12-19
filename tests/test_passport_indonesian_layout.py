"""Fictional faded Indonesian passport with visible values and truncated MRZ."""
from copy import deepcopy
import random
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.exporters.mapper import GMVOutputMapper
from test_passport_layouts import line


def observations():
    return [line('staff item: hp. 080000000000',290,0,650,height=80),
        line('PASPOR',120,130,120),line('P',340,186,20),line('IDN',490,188,70),
        line('B 0000001',740,192,160,height=40),
        line('ORANG FIKTIF UTAMA',340,247,280,height=30,confidence=.96),
        line('INDONESIA',340,316,160),line('29 SEP 1978',340,376,170),
        line('15 JUN 2016',340,437,170),line('15 JUN 2021',765,437,170),
        line('NIKIM 110000000000',50,529,240),line('1A13JB0000CQRO',340,510,250),
        line('0023616',250,550,180,height=60),line('P<IDNUTAMA<<ORANG<FIKTIF<<K<',50,602,510)]


def parse(lines):
    return KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult('mock','fictional','sample_001',success=True,lines=lines))


def test_faded_labels_use_observed_indonesian_type_country_number_and_name_block():
    lines = observations()
    original = deepcopy(lines)
    random.Random(41).shuffle(lines)
    extraction = parse(lines)
    assert extraction.data.nik == 'B 0000001'
    assert extraction.data.nama_lengkap == 'ORANG FIKTIF UTAMA'
    assert extraction.field_confidence['nama_lengkap'] == .96
    assert {'P','IDN','INDONESIA','29 SEP 1978'}.issubset(
        {lines[i].text for i in extraction.field_sources['nama_lengkap']})
    result = KTPValidator().validate(extraction)
    assert result.validation_status == 'READY'
    row, issues = GMVOutputMapper().map(result.to_dict(),'sample_001.jpg')
    assert (row['document_type'],row['nik'],row['name'],row['status']) == (
        'PASPOR','B 0000001','ORANG FIKTIF UTAMA','READY')
    assert not issues
    assert sorted(line.text for line in lines) == sorted(line.text for line in original)


@pytest.mark.parametrize('change', ['wrong_country','no_type','no_nationality','no_birth','no_name','bad_number','wrong_column'])
def test_faded_layout_requires_independent_printed_evidence(change):
    lines = observations()
    if change=='wrong_country':lines[3].text='ABC'
    elif change=='no_type':lines[2].text=''
    elif change=='no_nationality':lines[6].text=''
    elif change=='no_birth':lines[7].text=''
    elif change=='no_name':lines[5].text=''
    elif change=='bad_number':lines[4].text='B OOOOOO1'
    else:lines[5] = line('ORANG FIKTIF UTAMA',1100,247,280,height=30)
    assert KTPValidator().validate(parse(lines)).validation_status != 'READY'


def test_two_observed_passport_numbers_do_not_get_arbitrarily_selected():
    lines = observations()
    lines.append(line('C 0000002',740,194,160,height=40))
    extraction = parse(lines)
    assert extraction.data.nik is None
    assert set(extraction.field_candidates['nik']) == {'B 0000001','C 0000002'}
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'


def test_existing_different_labelled_number_does_not_borrow_name_from_layout():
    lines = observations()
    lines.append(line('Passport No: C0000002',740,140,250))
    extraction = parse(lines)
    assert extraction.data.nama_lengkap is None
    assert KTPValidator().validate(extraction).validation_status == 'NEEDS_REVIEW'
