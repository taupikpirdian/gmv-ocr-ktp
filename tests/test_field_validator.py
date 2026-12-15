from datetime import date
import pytest
from ktp_extractor.validators.field_validator import FieldValidator
from ktp_extractor.validators.validation_rules import ValidationRules


def validate(name, value, **kwargs):
    return FieldValidator(ValidationRules(), date(2026,12,15)).validate(name, value, **kwargs)


def codes(result):
    return {issue.code for issue in result.issues}


@pytest.mark.parametrize("value,status,code", [
    ("0000000000000000","valid",None), ("000000000000000","invalid","INVALID_NIK_LENGTH"),
    ("00000000000000000","invalid","INVALID_NIK_LENGTH"),
    ("000000000000000O","ambiguous","AMBIGUOUS_NIK"),
    ("0000-000000000000","invalid","INVALID_NIK_CHARACTERS"),
    ("０"*16,"invalid","INVALID_NIK_CHARACTERS"),
    (None,"missing","FIELD_REQUIRED_FOR_REVIEW"), (123,"invalid","INVALID_NIK_CHARACTERS")])
def test_nik(value,status,code):
    result, normalized=validate("nik",value)
    assert result.status==status
    assert normalized==value
    if code: assert code in codes(result)


@pytest.mark.parametrize("value", ["A", "李", "D'FIKTIF", "Dr. NAMA-FIKTIF, S.H.", "NAMA  FIKTIF", "BUDI PEKERJAAN JAYA"])
def test_valid_name(value):
    result, normalized=validate("nama_lengkap",value)
    assert result.status=="valid"
    assert normalized==value


@pytest.mark.parametrize("value,status,code", [
    (None,"missing","FIELD_REQUIRED_FOR_REVIEW"), ("1234","invalid","INVALID_NAME_FORMAT"),
    ("!!!","invalid","INVALID_NAME_FORMAT"), ("BUDI NIK: 0000000000000000","invalid","FIELD_LABEL_CONTAMINATION"),
    ("NAMA\x00 FIKTIF","invalid","CONTROL_CHARACTERS")])
def test_invalid_name(value,status,code):
    result,_=validate("nama_lengkap",value)
    assert result.status==status and code in codes(result)


@pytest.mark.parametrize("value,status,code", [
    ("2000-02-29","valid",None), (date(2000,2,29),"valid",None),
    ("1900-02-29","invalid","INVALID_CALENDAR_DATE"), ("2024-02-30","invalid","INVALID_CALENDAR_DATE"),
    ("2027-01-01","invalid","FUTURE_BIRTH_DATE"), ("1995-01","invalid","INVALID_DATE_FORMAT"),
    ("01-01-1995","invalid","INVALID_DATE_FORMAT"), ("0001-01-01","valid",None)])
def test_birth_date(value,status,code):
    result,_=validate("tanggal_lahir",value)
    assert result.status==status
    if code:assert code in codes(result)


def test_ambiguous_date_and_multiple_candidates():
    result,_=validate("tanggal_lahir",None,source_codes={"AMBIGUOUS_DATE"})
    assert result.status=="ambiguous"
    result,_=validate("nik",None,candidates=["0000000000000000","0000000000000001"])
    assert result.status=="ambiguous"


@pytest.mark.parametrize("field", ["rt","rw"])
def test_rt_rw(field):
    result,normalized=validate(field,"001")
    assert result.status=="valid" and normalized=="001"
    result,normalized=validate(field,None)
    assert result.status=="missing" and normalized is None
    assert not any(i.requires_review for i in result.issues)
    assert validate(field,"O01")[0].status=="invalid"


def test_address_preserves_multiline():
    value="JL. CONTOH\nBLOK A"
    result,normalized=validate("alamat",value)
    assert result.status=="valid" and normalized==value
    assert validate("alamat","Alamat")[0].status=="invalid"
    assert validate("alamat","JL. CONTOH RT/RW: 001/005")[0].status=="invalid"


@pytest.mark.parametrize("name,value,normalized", [("jenis_kelamin","laki - laki","LAKI-LAKI"),
    ("jenis_kelamin","perempuan","PEREMPUAN"),("kewarganegaraan"," wni ","WNI"),
    ("kewarganegaraan","WNA","WNA")])
def test_explicit_normalization(name,value,normalized):
    result,value_out=validate(name,value)
    assert result.status=="valid" and value_out==normalized


@pytest.mark.parametrize("name,value,code", [("jenis_kelamin","UNCERTAIN","UNKNOWN_GENDER_VALUE"),
    ("kewarganegaraan","TIDAK TERBACA","UNKNOWN_NATIONALITY_VALUE")])
def test_unknown_values_preserved(name,value,code):
    result,normalized=validate(name,value)
    assert result.status=="ambiguous" and normalized==value and code in codes(result)


def test_free_text_and_unchecked_optional():
    assert validate("tempat_lahir","LOCATIE FIKTIF LUAR NEGERI")[0].status=="valid"
    assert validate("provinsi","WILAYAH FIKTIF")[0].status=="valid"
    assert validate("pekerjaan","PEKERJAAN FIKTIF BARU")[0].status=="valid"
    assert validate("agama","LAINNYA")[0].status=="unchecked"
