import pytest
from ktp_extractor.validators.confidence_scorer import ConfidenceScorer
from ktp_extractor.validators.validation_rules import ConfidenceRules, ValidationRules


@pytest.mark.parametrize("value,category",[(1.,"high"),(.95,"high"),(.94,"medium"),(.8,"medium"),
    (.79,"low"),(0.,"low"),(None,"unknown"),(float("nan"),"unknown"),(1.2,"unknown"),
    (True,"unknown"),("0.99","unknown")])
def test_classification(value,category):
    assert ConfidenceScorer().classify(value)==category


def test_configurable_threshold_and_separate_label_quality():
    assert ConfidenceScorer(ConfidenceRules(.9,.7,.85)).classify(.91)=="high"
    quality=ConfidenceScorer.matching_quality({"strategies":["fuzzy"],"label_similarity":.88})
    assert quality=={"category":"fuzzy","strategies":["fuzzy"],"label_similarity":.88}
    assert ConfidenceScorer.matching_quality(None)["category"]=="unknown"
    assert ConfidenceScorer.matching_quality(None,True)["category"]=="ambiguous"


@pytest.mark.parametrize("kwargs",[{"high":.7,"medium":.9},{"priority_minimum":1.1},{"high":float("nan")},{"medium":True}])
def test_invalid_config(kwargs):
    with pytest.raises(ValueError):ConfidenceRules(**kwargs)


def test_threshold_profiles_configurable():
    profiles=ValidationRules().threshold_profiles({"Relaxed":.7,"Balanced":.85,"Strict":.99})
    assert profiles["Balanced"].confidence.priority_minimum==.85
