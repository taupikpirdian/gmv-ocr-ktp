from pathlib import Path
import json
from typer.testing import CliRunner
from ktp_extractor.cli import app
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.validators.validation_rules import ValidationRules


def test_validate_cli_no_ocr_or_identity_logging(validation_extraction,tmp_path,monkeypatch):
    from ktp_extractor import cli
    def forbidden(*args):raise AssertionError("OCR must not run")
    monkeypatch.setattr(cli,"ExtractionPipeline",forbidden)
    source=tmp_path/"image_0001.json";source.write_text(json.dumps(validation_extraction.to_dict()))
    output=tmp_path/"private/image_0002.json"
    response=CliRunner().invoke(app,["validate","--input",str(source),"--output",str(output),"--reference-date","2026-12-15"])
    assert response.exit_code==0,response.stdout
    assert "READY" in response.stdout and "unreviewed" in response.stdout
    assert "0000000000000000" not in response.stdout and "NAMA FIKTIF" not in response.stdout
    payload=json.loads(output.read_text())
    assert payload["data"]==validation_extraction.to_dict()["data"]
    assert payload["validation_status"]=="READY"
    again=CliRunner().invoke(app,["validate","--input",str(source),"--output",str(output)])
    assert again.exit_code==1 and "OUTPUT_EXISTS" in again.stdout
    denied=CliRunner().invoke(app,["validate","--input",str(source),"--output",str(source),"--overwrite"])
    assert denied.exit_code==1


def test_combined_configuration(tmp_path):
    data=json.loads(Path("config.example.json").read_text())
    data["validation"]={"confidence":{"priority_minimum":.85,"high":.95,"medium":.8},
                         "priority_fields":["nik","nama_lengkap"]}
    p=tmp_path/"config.json";p.write_text(json.dumps(data))
    assert ExtractionConfig.load(p).ocr_config().language=="id-ID"
    assert ValidationRules.load(p).confidence.priority_minimum==.85


def test_invalid_json_safe(tmp_path):
    p=tmp_path/"input.json";p.write_text('{"data":"PRIVATE_FIKTIF_0000000000000000"}')
    response=CliRunner().invoke(app,["validate","--input",str(p)])
    assert response.exit_code==1
    assert "PRIVATE_FIKTIF" not in response.stdout and "Traceback" not in response.stdout


def test_from_dict_keeps_invalid_scalar_and_source_timing(validation_extraction):
    payload=validation_extraction.to_dict()
    payload["data"]["nik"]=123
    source=ExtractionResult.from_dict(payload)
    assert source.data.nik==123



def test_cli_extract_defaults_to_validation(validation_extraction,tmp_path,monkeypatch):
    from ktp_extractor import cli
    from ktp_extractor.validators.ktp_validator import KTPValidator
    class Pipeline:
        calls=0
        def __init__(self,config):pass
        def extract(self,path):
            Pipeline.calls+=1
            return validation_extraction
        def extract_validated(self,path,rules,reference_date):
            return KTPValidator(rules,reference_date).validate(self.extract(path))
    monkeypatch.setattr(cli,"ExtractionPipeline",Pipeline)
    output=tmp_path/"out/image_0001.json"
    response=CliRunner().invoke(app,["extract","--image","fictional.jpg","--output",str(output),"--reference-date","2026-12-15"])
    assert response.exit_code==0,response.stdout
    payload=json.loads(output.read_text())
    assert payload["validation_status"]=="READY"
    assert payload["status"]=="extracted"
    assert Pipeline.calls==1
    assert "NAMA FIKTIF" not in response.stdout
    second=tmp_path/"out/image_0002.json"
    response=CliRunner().invoke(app,["extract","--image","fictional.jpg","--output",str(second),"--extraction-only"])
    assert response.exit_code==0
    assert "validation_status" not in json.loads(second.read_text())
