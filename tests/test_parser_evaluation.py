from copy import deepcopy
import json
from pathlib import Path
import pytest
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.evaluation.runner import evaluate_directory


def test_evaluation_missing_values_and_no_identity_leaks(tmp_path):
    fixture=json.loads(Path("tests/fixtures/complete_ktp.json").read_text())
    paths=tmp_path/"images";paths.mkdir()
    (paths/"document.png").touch()
    label={"filename":"document.png","document_type":"ktp","fields":{"nik":"0000000000000000","nama":"NAMA FIKTIF"},"transcription":"\n".join(l["text"] for l in fixture["lines"])}
    labels=tmp_path/"labels.json";labels.write_text(json.dumps([label]))
    class Pipeline:
        def __init__(self,config):self.config=config
        def extract(self,path):
            data=deepcopy(fixture)
            data["lines"]=[l for l in data["lines"] if not l["text"].startswith("NIK")]
            result=KTPParser(self.config).parse(OCRResult.from_dict(data))
            result.timing.update(ocr_ms=10.,total_ms=12.,initialization_ms=0.)
            return result
    output=tmp_path/"evaluation"
    result=evaluate_directory(paths,labels,output,ExtractionConfig(),pipeline_factory=Pipeline)
    assert result["runs"][0]["accuracy"]["nik_exact"] == 0
    assert result["runs"][0]["needs_review_rate"] == 1
    assert result["runs"][0]["false_extraction_rate"] is None
    assert len(list(output.iterdir())) == 4
    for p in output.iterdir():
        assert "0000000000000000" not in p.read_text()
        assert "NAMA FIKTIF" not in p.read_text()
    with pytest.raises(FileExistsError):evaluate_directory(paths,labels,output,ExtractionConfig(),pipeline_factory=Pipeline)
    empty=evaluate_directory(paths,None,tmp_path/"unannotated",ExtractionConfig(),pipeline_factory=Pipeline)
    assert empty["runs"][0]["accuracy"]["nik_exact"] is None
    assert "N/A" in (tmp_path/"unannotated/evaluation_report.md").read_text()
