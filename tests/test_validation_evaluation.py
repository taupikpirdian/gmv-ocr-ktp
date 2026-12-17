from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import runpy
import pytest
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.evaluation.validation_evaluator import assess_truth, profile_metrics, evaluate_validation_directory
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules, ReviewRules


def authored_label():
    fields=runpy.run_path("scripts/create_phase1_dataset.py")["FIELDS"]
    return {"document_type":"ktp","fields":fields}


def test_false_acceptance_and_false_review_denominators(validation_extraction,reference_date):
    sources=[]
    for wrong,score in [(False,.99),(True,.99),(True,.85),(False,.85),(False,.92)]:
        source=deepcopy(validation_extraction)
        if wrong:source.data.nama_lengkap="NAMA SALAH FIKTIF"
        source.field_confidence["nama_lengkap"]=score
        sources.append(source)
    profiles=ValidationRules(review=ReviewRules(low_priority_field_confidence=True)).threshold_profiles()
    expected={"Relaxed":(1.,0.,0),"Balanced":(.5,1/3,20000),"Strict":(.5,2/3,30000)}
    for name,rules in profiles.items():
        results=[KTPValidator(rules,reference_date).validate(s) for s in sources]
        summary,_,_=profile_metrics(name,results,[authored_label()]*5,rules.priority_fields)
        fa,fr,review=expected[name]
        assert summary["false_acceptance_rate"]==fa
        assert summary["false_review_rate"]==pytest.approx(fr)
        assert summary["estimated_review_count_50000"]==review
        assert summary["error_detection_rate"]==1-fa
        assert sum(summary["status_counts"].values())==5
        assert summary["denominators"]["known_incorrect"]==2
        assert summary["denominators"]["known_correct"]==3


def test_partial_and_absent_ground_truth_never_assumed_correct(validation_extraction,reference_date):
    rules=ValidationRules()
    result=KTPValidator(rules,reference_date).validate(validation_extraction)
    label={"document_type":"ktp","fields":{"nik":"0000000000000000"}}
    assert assess_truth(result,label,rules.priority_fields)["correct"] is None
    for labels in [[None],[label]]:
        summary,_,_=profile_metrics("Balanced",[result],labels,rules.priority_fields)
        assert summary["false_acceptance_rate"] is None
        assert summary["false_review_rate"] is None
        assert summary["accuracy_of_ready_documents"] is None


def test_missing_annotated_field_is_error(validation_extraction,reference_date):
    validation_extraction.data.nik=None
    rules=ValidationRules()
    result=KTPValidator(rules,reference_date).validate(validation_extraction)
    truth=assess_truth(result,authored_label(),rules.priority_fields)
    assert truth["correct"] is False and truth["nik_exact"] is False


def test_evaluation_replays_without_ocr_and_saves_no_values(validation_extraction,reference_date,tmp_path):
    source=tmp_path/"source";source.mkdir()
    p=source/"image_0001.json";p.write_text(json.dumps(validation_extraction.to_dict()))
    labels=tmp_path/"labels.json";labels.write_text(json.dumps([{"filename":p.name,**authored_label()}]))
    output=tmp_path/"reports"
    def forbidden(*args):raise AssertionError("OCR must not run")
    summary=evaluate_validation_directory(source,labels,output,ExtractionConfig(),ValidationRules(),
                input_format="extractions",reference_date=reference_date,pipeline_factory=forbidden)
    assert summary["ocr_invocations"]==0 and summary["additional_ocr_for_threshold_comparison"]==0
    assert len(list(output.iterdir()))==6
    for path in output.iterdir():
        assert "0000000000000000" not in path.read_text()
        assert "NAMA FIKTIF" not in path.read_text()
        assert p.name not in path.read_text()
    with pytest.raises(FileExistsError):
        evaluate_validation_directory(source,labels,output,ExtractionConfig(),ValidationRules(),input_format="extractions")
    unannotated=evaluate_validation_directory(source,None,tmp_path/"no_gt",ExtractionConfig(),ValidationRules(),input_format="extractions")
    assert all(p["false_acceptance_rate"] is None for p in unannotated["profiles"])
    assert "N/A" in (tmp_path/"no_gt/validation_report.md").read_text()


def test_one_ocr_per_image_not_per_threshold(validation_extraction,reference_date,tmp_path):
    (tmp_path/"image.png").touch()
    class Pipeline:
        calls=0
        def __init__(self,config):pass
        def extract(self,path):
            Pipeline.calls+=1
            result=deepcopy(validation_extraction)
            result.timing["total_ms"]=result.timing["parser_ms"]
            return result
    summary=evaluate_validation_directory(tmp_path,None,tmp_path/"reports",ExtractionConfig(),ValidationRules(),
                 reference_date=reference_date,pipeline_factory=Pipeline)
    assert Pipeline.calls==1
    assert len(summary["profiles"])==3 and summary["ocr_invocations"]==1
