import json
from pathlib import Path
import pytest
from PIL import Image
from ktp_extractor.models.ocr_result import OCRLine, OCRResult, vision_box, pixel_box
from ktp_extractor.processors.image_processor import load_image, preprocess, PreprocessConfig, ImageInputError
from ktp_extractor.benchmark.metrics import summarize
from ktp_extractor.benchmark.evaluator import cer, wer, evaluate, load_truth
from ktp_extractor.benchmark.runner import run_scenario
from ktp_extractor.benchmark.reporter import report
from ktp_extractor.config import OCRConfig

@pytest.fixture
def image(tmp_path):
    path = tmp_path/"fictional.png"
    Image.new("RGB", (200, 100), "white").save(path)
    return path


def result(text="NIK: 0000000000000000"):
    return OCRResult("mock", "fictional", "image_0001", success=True,
                     lines=[OCRLine(text, .9, [[0,0],[100,0],[100,20],[0,20]])])

@pytest.mark.parametrize("value,expected", [(1.3,1),(-.1,0),(None,None),(float("nan"),None)])
def test_confidence(value, expected):
    assert OCRLine("fictional", value, []).confidence == expected
    assert result().to_dict()["lines"][0]["text"].startswith("NIK")


def test_boxes():
    assert vision_box((.1,.2,.3,.4),100,100)[0] == pytest.approx([10,40])
    assert pixel_box([[-10,500]],100,100) == [[0,100]]

@pytest.mark.parametrize("name,code", [("no.png","image_not_found"),("bad.txt","unsupported_image_format"),("bad.png","corrupt_image")])
def test_errors(tmp_path,name,code):
    p=tmp_path/name
    if name != "no.png": p.write_bytes(b"bad")
    with pytest.raises(ImageInputError, match=code): load_image(p)


def test_preprocess(image):
    before=image.read_bytes()
    im, ori, _ = load_image(image)
    base,_=preprocess(im,ori,PreprocessConfig())
    modified,_=preprocess(im,ori,PreprocessConfig(resize=100,grayscale=True,contrast=1.2,denoise=True,sharpen=True))
    assert base.shape == (100,200,3)
    assert modified.shape == (50,100,3)
    assert image.read_bytes()==before


def test_exif(tmp_path):
    path=tmp_path/"rotated.jpg"
    exif=Image.Exif(); exif[274]=6
    Image.new("RGB", (200,100)).save(path,exif=exif)
    im,ori,_=load_image(path)
    array,_=preprocess(im,ori,PreprocessConfig())
    assert array.shape == (200,100,3)


def test_metrics():
    rows=[dict(image_id="image_1",total_ms=v,success=True) for v in [100,200,300]]
    s=summarize(rows,10,{})
    assert s["total_images"]==1
    assert s["attempts"]==3
    assert s["median_time_ms"]==200
    assert s["p95_time_ms"]==290
    assert s["images_per_second"]==5
    assert s["estimated_50000_seconds"]==10000
    rows[0]["success"]=False
    assert summarize(rows,10,{})["estimated_50000_seconds"] is None


def test_accuracy():
    truth={"fields":{"nik":"0000000000000000","nama":"NAMA FIKTIF"}}
    assert evaluate(result(),truth)["nik_exact"]==1
    assert evaluate(result("NIK: O000000000000000"),truth)["nik_exact"]==0
    assert evaluate(result(),truth)["missing_field_rate"]==.5
    assert evaluate(result(),None)=={}
    assert "cer" not in evaluate(result(),truth)
    assert evaluate(result(),{"transcription":"NIK: 0000000000000000"})["cer"]==0


def test_fields():
    r=result()
    r.lines += [OCRLine(t,None,[]) for t in ["Nama: NAMA FIKTIF", "Tempat/Tgl Lahir: BANDUNG, 01-01-1995", "Alamat: ALAMAT FIKTIF", "Pekerjaan: WIRASWASTA"]]
    evaluated=evaluate(r,{"fields":{"nama":"NAMA FIKTIF","tempat_lahir":"BANDUNG","tanggal_lahir":"1995-01-01","alamat":"ALAMAT FIKTIF","pekerjaan":"WIRASWASTA"}})
    assert all(v==1 for k,v in evaluated.items() if k!="missing_field_rate")


def test_edit_rates():
    assert cer("ABC","AXC")==pytest.approx(1/3)
    assert wer("SATU DUA","SATU TIGA")==.5
    assert cer("","") is None
    assert wer("", "A") is None

class MockEngine:
    def __init__(self, config): self.initializations=0
    def initialize(self): self.initializations+=1
    def infer(self, image, image_id): return result()
    def get_engine_info(self): return {"engine":"mock"}


def test_runner_and_reports(image,tmp_path):
    engine=MockEngine(None)
    corrupt=tmp_path/"corrupt.png";corrupt.write_bytes(b"bad")
    s,perf,acc=run_scenario("mock",OCRConfig(),[image,corrupt],PreprocessConfig(),{},3,1,lambda *_:engine)
    assert engine.initializations==1
    assert s["successful_images"]==3
    assert s["failed_images"]==3
    assert all("fictional.png" not in str(row) for row in perf)
    report(tmp_path/"report",[s],perf,acc,{"test":True})
    assert len(list((tmp_path/"report").iterdir()))==6
    assert "N/A" in (tmp_path/"report/benchmark_report.md").read_text()
    assert "0000000000000000" not in str([p.read_text() for p in (tmp_path/"report").iterdir()])


def test_truth(tmp_path):
    p=tmp_path/"truth.json";p.write_text(json.dumps([{"filename":"a.png","fields":{}}]))
    assert "a.png" in load_truth(p)
    p.write_text(json.dumps([{"filename":"a"},{"filename":"a"}]))
    with pytest.raises(ValueError): load_truth(p)


def test_missing_models(tmp_path):
    from ktp_extractor.engines.paddle_engine import PaddleEngine
    with pytest.raises(RuntimeError,match="models_unavailable"):
        PaddleEngine(OCRConfig(model_root=tmp_path)).initialize()


def test_initialization_failure(image, tmp_path):
    class FailedEngine(MockEngine):
        def initialize(self):
            raise MemoryError("fictional sensitive text must not appear")
    summary, rows, accuracy = run_scenario("mock", OCRConfig(), [image], PreprocessConfig(), {},
                                          1, 1, lambda *_: FailedEngine(None))
    assert summary["initialization_error"] == "memory_error"
    assert summary["average_time_ms"] is None
    assert rows[0]["error"] == "memory_error"
    assert "fictional sensitive" not in str(rows)


def test_cli_scan_privacy(image, monkeypatch, tmp_path):
    from typer.testing import CliRunner
    from ktp_extractor import legacy_cli as cli
    class Engine(MockEngine):
        def recognize(self, *args): return result()
    monkeypatch.setattr(cli, "create_engine", lambda *_: Engine(None))
    response = CliRunner().invoke(cli.app, ["scan", "--engine", "paddleocr", "--image", str(image)])
    assert response.exit_code == 0
    assert "0000000000000000" not in response.stdout
    assert "line_count" in response.stdout
    response = CliRunner().invoke(cli.app, ["scan", "--engine", "paddleocr", "--image", str(image), "--include-text"])
    assert response.exit_code != 0


def test_no_orientation(image, tmp_path):
    path = tmp_path/"rotated.jpg"
    exif = Image.Exif(); exif[274] = 6
    Image.new("RGB", (200,100)).save(path, exif=exif)
    im, ori, _ = load_image(path)
    array, _ = preprocess(im, ori, PreprocessConfig(orientation=False))
    assert array.shape == (100,200,3)


def test_null_ground_truth():
    assert evaluate(result(), {"fields": {"nik": None}}) == {}


def test_offline_guard_subprocess():
    import subprocess
    import sys
    script = "from ktp_extractor.utils.offline import install_offline_guard; import socket; install_offline_guard(); socket.getaddrinfo('example.com', 443)"
    completed = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert completed.returncode != 0
    assert "network_disabled_during_ocr" in completed.stderr
