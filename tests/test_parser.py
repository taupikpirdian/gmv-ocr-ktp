import copy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import random
import stat
import pytest
from typer.testing import CliRunner
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.models.ocr_result import OCRResult, OCRLine
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.parsers.normalizer import normalize_text
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.storage import write_structured

FIXTURE = Path(__file__).parent/"fixtures/complete_ktp.json"

@pytest.fixture
def ocr():
    return OCRResult.from_dict(json.loads(FIXTURE.read_text()))


def parse(ocr, config=None):
    return KTPParser(config).parse(ocr)


def change(ocr, prefix, text):
    next(line for line in ocr.lines if line.text.startswith(prefix)).text = text


def codes(result):
    return {w.code for w in result.warnings}


def test_complete(ocr):
    legacy_fields = tuple(k for k in ALL_FIELDS if k not in {"tempat_penerbitan", "tanggal_penerbitan"})
    result = parse(ocr, ExtractionConfig(enabled_fields=legacy_fields))
    assert result.status == "extracted", result.safe_summary()
    assert result.document_type == "ktp"
    assert result.data.nik == "0000000000000000"
    assert result.data.nama_lengkap == "Dr. NAMA FIKTIF, S.H."
    assert result.data.tanggal_lahir == date(1995,1,1)
    assert result.data.alamat == "JL. CONTOH NO. 10 BLOK A"
    assert result.data.rt == "001" and result.data.rw == "005"
    assert result.data.golongan_darah == "O"
    assert result.data.jenis_kelamin == "LAKI-LAKI"
    assert result.data.kabupaten_kota == "KOTA BANDUNG"
    assert result.data.provinsi == "JAWA BARAT"
    assert result.data.berlaku_hingga == "SEUMUR HIDUP"
    assert result.field_confidence["alamat"] == .88


def test_spatial_order_and_scaling(ocr):
    expected = parse(ocr).to_dict()["data"]
    random.Random(42).shuffle(ocr.lines)
    for line in ocr.lines:
        line.bounding_box = [[x*5,y*5] for x,y in line.bounding_box]
    assert parse(ocr).to_dict()["data"] == expected


def test_split_label_value_tokens(ocr):
    ocr.lines = [line for line in ocr.lines if not line.text.startswith("NIK")]
    for text,x,right in [("N",40,60),("I",65,75),("K",80,100),("0000 0000 0000 0000",330,950)]:
        ocr.lines.append(OCRLine(text,.9,[[x,115],[right,115],[right,139],[x,139]]))
    assert parse(ocr).data.nik == "0000000000000000"

@pytest.mark.parametrize("value", ["000000000000000", "00O0000000000000", "001S000000000000"])
def test_invalid_nik(ocr,value):
    change(ocr,"NIK", "NIK: "+value)
    result = parse(ocr)
    assert result.data.nik == value
    assert "INVALID_NIK_FORMAT" in codes(result)
    assert result.status == "needs_review"
    if not value.isdigit(): assert "AMBIGUOUS_NIK" in codes(result)


def test_name_without_colon_and_preserve_punctuation(ocr):
    change(ocr,"Nama", "Nama Dr. NAMA FIKTIF, S.H.")
    assert parse(ocr).data.nama_lengkap == "Dr. NAMA FIKTIF, S.H."


def test_value_words_are_not_labels(ocr):
    change(ocr,"Nama", "Nama : Prof. PEKERJAAN KECAMATAN, S.H.")
    assert parse(ocr).data.nama_lengkap == "Prof. PEKERJAAN KECAMATAN, S.H."


def test_fuzzy_label_only(ocr):
    change(ocr,"Pekerjaan", "Pekerjaam : WIRASWASTA")
    result = parse(ocr)
    assert result.data.pekerjaan == "WIRASWASTA"
    assert result.field_matching_quality["pekerjaan"]["strategies"] == ["fuzzy"]
    assert parse(ocr, ExtractionConfig(fuzzy_threshold=99)).data.pekerjaan is None

@pytest.mark.parametrize("value", ["01-01-1995","01/01/1995","01.01.1995"])
def test_birth_dates(ocr,value):
    change(ocr,"Tempat", "Tempat / Tgl Lahir : BANDUNG, "+value)
    assert parse(ocr).data.tanggal_lahir == date(1995,1,1)


def test_invalid_date_does_not_use_other_dates(ocr):
    change(ocr,"Tempat", "Tempat/Tgl Lahir: BANDUNG, 31-02-1995")
    change(ocr,"Berlaku", "Berlaku Hingga : 01-01-2030")
    result = parse(ocr)
    assert result.data.tanggal_lahir is None
    assert "INVALID_DATE_FORMAT" in codes(result)
    assert result.status == "needs_review"


def test_ambiguous_dates(ocr):
    change(ocr,"Tempat", "Tempat/Tgl Lahir: BANDUNG, 01-01-1995 02-01-1995")
    result = parse(ocr)
    assert result.data.tanggal_lahir is None
    assert "AMBIGUOUS_DATE" in codes(result)


def test_conflicts(ocr):
    ocr.lines.append(OCRLine("NIK: 0000000000000001",.99,[[40,680],[950,680],[950,704],[40,704]]))
    result = parse(ocr)
    assert result.data.nik is None
    assert result.data.no_sim is None
    assert "MULTIPLE_FIELD_CANDIDATES" in codes(result)
    assert result.status == "needs_review"


def test_priority_missing(ocr):
    ocr.lines = [line for line in ocr.lines if not line.text.startswith("NIK")]
    result = parse(ocr)
    assert result.data.nik is None
    assert result.data.no_sim is None and "nik" in result.missing_fields
    assert result.status == "needs_review"


def test_optional_missing_partial(ocr):
    ocr.lines = [line for line in ocr.lines if not line.text.startswith("Pekerjaan")]
    assert parse(ocr).status == "partial"


def test_bbox_fallback(ocr):
    for line in ocr.lines: line.bounding_box = []
    result = parse(ocr)
    assert "BOUNDING_BOX_UNAVAILABLE" in codes(result)
    assert result.data.alamat == "JL. CONTOH NO. 10 BLOK A"


def test_non_ktp(ocr):
    ocr.lines[0].text = "INVOICE PENJUALAN FIKTIF"
    result = parse(ocr)
    assert result.document_type == "non_ktp"
    assert result.status == "unsupported_document"
    assert all(value is None for value in result.to_dict()["data"].values())


def test_unknown_not_just_nik():
    ocr = OCRResult("mock","none","sample_001",success=True,lines=[OCRLine("NIK: 0000000000000000",None,[])])
    result = parse(ocr)
    assert result.document_type == "unknown"
    assert "DOCUMENT_TYPE_UNKNOWN" in codes(result)
    assert result.status == "needs_review"


def test_ktp_single_provinsi_header_and_partial_core_fields():
    lines = [
        OCRLine("PROVINSI DKI JAKARTA", 0.99, []),
        OCRLine("3215261910550002", 0.95, []),
        OCRLine("Gol. Darah: B", 0.95, []),
        OCRLine("Agama: KATHOLIK", 0.95, []),
        OCRLine("Kewarganegaraan: WNI", 0.95, []),
    ]
    result = parse(OCRResult("mock", "none", "sample_dki", success=True, lines=lines))
    assert result.document_type == "ktp"
    assert "DOCUMENT_TYPE_UNKNOWN" not in codes(result)


def test_ktp_multiple_specific_fields_without_headers_or_core_pair():
    lines = [
        OCRLine("RT/RW: 010/013", 0.95, []),
        OCRLine("Kel/Desa: PEJAGALAN", 0.95, []),
        OCRLine("Kecamatan: PENJARINGAN", 0.95, []),
        OCRLine("Agama: KATHOLIK", 0.95, []),
        OCRLine("Status Perkawinan: KAWIN", 0.95, []),
    ]
    result = parse(OCRResult("mock", "none", "sample_fields", success=True, lines=lines))
    assert result.document_type == "ktp"
    assert "DOCUMENT_TYPE_UNKNOWN" not in codes(result)


def test_sim_extraction_and_validation():
    from ktp_extractor.exporters.mapper import GMVOutputMapper
    from ktp_extractor.models.ktp_data import ALL_FIELDS
    from ktp_extractor.parsers.ktp_parser import KTPParser
    from ktp_extractor.validators.ktp_validator import KTPValidator

    lines = [
        OCRLine("12/10/17", 0.9, []),
        OCRLine("SURAT IZIN MENGEMUDI", 0.99, []),
        OCRLine("(Driving License)", 0.99, []),
        OCRLine("Nama : WANTO PHANG PRIA", 0.98, []),
        OCRLine("Alamat : JL MASJID AT-TAQWA NO.116", 0.98, []),
        OCRLine("RT : 05/08 KEMBANGAN UTARA", 0.98, []),
        OCRLine("JAKARTA BARAT", 0.98, []),
        OCRLine("Tempat & : KIJANG", 0.98, []),
        OCRLine("Tgl.Lahir : 26-07-1964", 0.98, []),
        OCRLine("Tinggi : 170 cm", 0.98, []),
        OCRLine("Pekerjaan : WIRASWASTA", 0.98, []),
        OCRLine("No. SIM : 1219170903015", 0.98, []),
        OCRLine("Berlaku s/d : 26-07-2022", 0.98, []),
        OCRLine("TANGERANG KOTA, 15-09-2017", 0.98, []),
    ]
    result = KTPParser(ExtractionConfig(enabled_fields=ALL_FIELDS)).parse(
        OCRResult("mock", "none", "sample_sim", success=True, lines=lines)
    )
    assert result.document_type == "sim"
    assert result.data.nik is None
    assert result.data.no_sim == "1219170903015"
    assert result.data.nama_lengkap == "WANTO PHANG"
    assert result.data.jenis_kelamin == "LAKI-LAKI"
    assert result.data.rt == "05"
    assert result.data.rw == "08"
    assert result.data.tempat_lahir == "KIJANG"
    assert result.data.tanggal_lahir.isoformat() == "1964-07-26"
    assert result.data.pekerjaan == "WIRASWASTA"
    assert result.data.berlaku_hingga == "26-07-2022"
    assert result.data.tempat_penerbitan == "TANGERANG KOTA"
    assert result.data.tanggal_penerbitan.isoformat() == "2017-09-15"

    validation = KTPValidator().validate(result)
    assert validation.validation_status == "READY"
    mapped, issues = GMVOutputMapper().map(validation.to_dict(), "sample_sim.jpg")
    assert not issues
    assert mapped["document_type"] == "SIM"
    assert mapped["status"] == "READY"
    assert mapped["no_sim"] == "1219170903015"
    assert mapped["name"] == "WANTO PHANG"
    assert mapped["gender"] == "MALE"
    assert mapped["birthdate"] == "1964-07-26"
    assert mapped["valid_until"] == "2022-07-26"
    assert mapped["issued_in"] == "TANGERANG KOTA"
    assert mapped["issued_at"] == "2017-09-15"


def test_empty():
    result = parse(OCRResult("apple-vision","accurate","sample_001"))
    assert result.status == "failed"
    assert "EMPTY_OCR_RESULT" in codes(result)


def test_no_confidence(ocr):
    next(line for line in ocr.lines if line.text.startswith("Nama")).confidence = None
    result = parse(ocr)
    assert result.field_confidence["nama_lengkap"] is None
    assert result.field_matching_quality["nama_lengkap"] is not None


def test_configuration_and_serialization(ocr):
    config = ExtractionConfig(enabled_fields=("nik","nama_lengkap"))
    result = parse(ocr, config)
    assert set(result.to_dict()["data"]) == {"nik","nama_lengkap"}
    assert set(result.to_dict()["field_confidence"]) == {"nik","nama_lengkap"}
    assert result.status == "extracted"
    complete = parse(ocr).to_dict()
    assert complete["data"]["tanggal_lahir"] == "1995-01-01"
    json.dumps(complete)


def test_normalization_without_character_repair(ocr):
    assert normalize_text(" NAMA\u200b  FIKTIF\x00 ") == "NAMA FIKTIF"
    change(ocr,"Nama", "Ｎａｍａ ： Dr. OIS FIKTIF, S.H.")
    assert parse(ocr).data.nama_lengkap == "Dr. OIS FIKTIF, S.H."


def test_private_storage_no_overwrite(ocr,tmp_path):
    result = parse(ocr)
    output = tmp_path/"output/image_0001.json"
    write_structured(output,result)
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert stat.S_IMODE(output.parent.stat().st_mode) == 0o700
    with pytest.raises(FileExistsError): write_structured(output,result)
    write_structured(output,result,overwrite=True)
    with pytest.raises(ValueError): write_structured(tmp_path/"0000000000000000.json",result)


def test_cli_parse_and_privacy(tmp_path):
    from ktp_extractor.cli import app
    output = tmp_path/"output/image_0001.json"
    runner = CliRunner()
    response = runner.invoke(app,["parse","--input",str(FIXTURE),"--output",str(output)])
    assert response.exit_code == 0, response.stdout
    assert "Dr. NAMA FIKTIF" not in response.stdout
    assert "0000000000000000" not in response.stdout
    assert "extraction_status" in response.stdout
    assert output.exists()
    response = runner.invoke(app,["parse","--input",str(FIXTURE),"--output",str(output)])
    assert response.exit_code == 1
    assert "OUTPUT_EXISTS" in response.stdout
    response = runner.invoke(app,["parse","--input",str(tmp_path/"private_missing.json")])
    assert response.exit_code == 1
    assert "private_missing" not in response.stdout
    assert "Traceback" not in response.stdout


def test_pipeline_one_ocr_per_image_and_one_init(ocr,tmp_path):
    from PIL import Image
    path = tmp_path/"image.png"; Image.new("RGB",(1280,720)).save(path)
    class Engine:
        calls = 0
        initializations = 0
        def initialize(self): self.initializations += 1
        def infer(self, array, image_id):
            self.calls += 1
            return copy.deepcopy(ocr)
    engine = Engine()
    pipeline = ExtractionPipeline(engine=engine)
    assert pipeline.extract(path).status == "extracted"
    assert pipeline.extract(path).status == "extracted"
    assert engine.calls == 2 and engine.initializations == 1
    result = pipeline.extract(tmp_path/"NAMA_FIKTIF_missing.jpg")
    assert result.status == "failed"
    assert "IMAGE_READ_ERROR" in codes(result)
    assert "NAMA_FIKTIF" not in str(result.safe_summary())


def test_runtime_defaults_no_paddle_import():
    import subprocess
    import sys
    script = "from ktp_extractor.config import ExtractionConfig; from ktp_extractor.pipeline import ExtractionPipeline; import sys; p=ExtractionPipeline(); assert p.engine.config.profile=='accurate'; assert p.engine.config.language=='id-ID'; assert p.engine.config.language_correction is True; assert not any(n.startswith(('paddle','paddlex')) for n in sys.modules)"
    completed = subprocess.run([sys.executable,"-c",script],capture_output=True,text=True)
    assert completed.returncode == 0


def test_parser_overhead(ocr):
    results = [parse(ocr) for _ in range(20)]
    assert all(r.status == "extracted" for r in results)
    # Measure, do not enforce a flaky wall-clock limit on shared CI hosts.
    assert all(r.timing["parser_ms"] >= 0 for r in results)


def test_config_file_rejects_other_engines(tmp_path):
    path = tmp_path/"config.json"
    path.write_text(json.dumps({"ocr":{"engine":"paddleocr"}}))
    with pytest.raises(ValueError): ExtractionConfig.load(path)
    config = ExtractionConfig.load(Path("config.example.json"))
    assert config.ocr_config().profile == "accurate"


@pytest.mark.parametrize("separator", ["-", ";", "=", "："])
def test_label_separators(ocr,separator):
    change(ocr,"Nama", "Nama"+separator+" Dr. NAMA FIKTIF, S.H.")
    result=parse(ocr)
    assert result.data.nama_lengkap == "Dr. NAMA FIKTIF, S.H."


def test_ocr_failure_with_partial_lines_is_not_extracted(ocr):
    ocr.success=False
    ocr.error="engine_failure_private_value"
    result=parse(ocr)
    assert result.status == "failed"
    assert result.data.nik is None
    assert result.data.no_sim is None
    assert "engine_failure_private_value" not in str(result.safe_summary())


def test_label_only_following_value_row(ocr):
    change(ocr,"NIK", "NIK")
    ocr.lines.append(OCRLine("0000000000000000",.9,[[330,140],[950,140],[950,151],[330,151]]))
    assert parse(ocr).data.nik == "0000000000000000"



def test_incomplete_ocr_failure_without_error_message(ocr):
    ocr.success=False
    ocr.error=None
    result=parse(ocr)
    assert result.status == "failed"
    assert "OCR_ERROR" in codes(result)
    assert all(v is None for v in result.to_dict()["data"].values())


def test_confidence_multiline_unknown_is_null(ocr):
    next(line for line in ocr.lines if line.text=="BLOK A").confidence=None
    assert parse(ocr).field_confidence["alamat"] is None


def test_parser_exception_sanitized(ocr,monkeypatch):
    parser=KTPParser()
    def fail(*args):raise ValueError("Dr. NAMA FIKTIF, S.H. 0000000000000000")
    monkeypatch.setattr(parser,"_parse",fail)
    result=parser.parse(ocr)
    assert result.status == "failed"
    assert codes(result)=={"PARSER_ERROR"}
    assert "NAMA FIKTIF" not in str(result.safe_summary())


def test_no_language_fallback(monkeypatch):
    from types import SimpleNamespace
    import sys
    from ktp_extractor.engines import apple_vision_engine as module
    class Request:
        def setRecognitionLevel_(self,value):pass
        def supportedRecognitionLanguagesAndReturnError_(self,error):return ["en-US"],None
    fake=SimpleNamespace(VNRecognizeTextRequest=SimpleNamespace(alloc=lambda:SimpleNamespace(init=lambda:Request())),
                         VNRequestTextRecognitionLevelFast=0,VNRequestTextRecognitionLevelAccurate=1)
    monkeypatch.setitem(sys.modules,"Vision",fake)
    monkeypatch.setattr(module.platform,"system",lambda:"Darwin")
    engine=module.AppleVisionEngine(ExtractionConfig().ocr_config())
    with pytest.raises(RuntimeError,match="recognition_language_unsupported"):engine.initialize()
    assert engine.selected == []



def test_name_word_resembling_other_label_in_separate_fragment(ocr):
    ocr.lines=[line for line in ocr.lines if not line.text.startswith("Nama")]
    ocr.lines.extend([
        OCRLine("Nama : BUDI",.9,[[40,155],[250,155],[250,179],[40,179]]),
        OCRLine("PEKERJAAN JAYA",.9,[[400,155],[850,155],[850,179],[400,179]])])
    result=parse(ocr)
    assert result.data.nama_lengkap == "BUDI PEKERJAAN JAYA"
    assert result.data.pekerjaan == "WIRASWASTA"



def test_cli_extract_missing_image_safe(tmp_path):
    from ktp_extractor.cli import app
    response=CliRunner().invoke(app,["extract","--image",str(tmp_path/"NAMA_FIKTIF_private.jpg")])
    assert response.exit_code == 1
    assert "IMAGE_READ_ERROR" in response.stdout
    assert "NAMA_FIKTIF" not in response.stdout
    assert "Traceback" not in response.stdout



def test_cli_cannot_overwrite_ocr_input(tmp_path):
    from ktp_extractor.cli import app
    source=tmp_path/"image_0001.json"
    original=FIXTURE.read_bytes(); source.write_bytes(original)
    response=CliRunner().invoke(app,["parse","--input",str(source),"--output",str(source),"--overwrite"])
    assert response.exit_code == 1
    assert source.read_bytes() == original


def test_extract_cannot_write_json_over_source_image(tmp_path):
    from ktp_extractor.cli import app
    source=tmp_path/"image_0001.jpg"; source.write_bytes(b"fictional original")
    response=CliRunner().invoke(app,["extract","--image",str(source),"--output",str(source),"--overwrite"])
    assert response.exit_code == 1
    assert source.read_bytes() == b"fictional original"
