"""Run explicitly with RUN_OCR_INTEGRATION=1 after provisioning."""
import os
from pathlib import Path
import pytest
from PIL import Image, ImageDraw, ImageFont
from ktp_extractor.engines.base import create_engine
from ktp_extractor.config import OCRConfig
from ktp_extractor.utils.logger import quiet_native

@pytest.mark.integration
@pytest.mark.legacy
@pytest.mark.parametrize("engine,profile",[("paddleocr","mobile"),("paddleocr","server"),("apple-vision","fast"),("apple-vision","accurate")])
def test_native_ocr(tmp_path,engine,profile):
    if os.environ.get("RUN_LEGACY_INTEGRATION") != "1": pytest.skip("explicit native integration opt-in")
    image=Image.new("RGB",(1000,300),"white")
    draw=ImageDraw.Draw(image)
    font=ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc",36)
    draw.text((30,30),"NAMA: NAMA FIKTIF",font=font,fill="black")
    path=tmp_path/"synthetic.png";image.save(path)
    selected=create_engine(engine,OCRConfig(profile, language_correction=False, language=None, strict_language=False))
    with quiet_native(): result=selected.recognize(path)
    assert result.success
    assert any("FIKTIF" in line.text.upper() for line in result.lines)
    assert all(0<=line.confidence<=1 for line in result.lines if line.confidence is not None)
