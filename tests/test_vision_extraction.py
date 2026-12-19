import importlib.util
import os
from pathlib import Path
import pytest
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.pipeline import ExtractionPipeline

@pytest.mark.integration
@pytest.mark.parametrize("correction", [False,True])
def test_native_extraction(correction):
    if os.environ.get("RUN_OCR_INTEGRATION") != "1":
        pytest.skip("explicit native integration opt-in")
    path=Path("data/synthetic/phase1/document_001.png")
    if not path.exists():pytest.skip("run scripts/create_phase1_dataset.py first")
    pipeline=ExtractionPipeline(ExtractionConfig(language_correction=correction))
    result=pipeline.extract(path)
    assert result.status in {"extracted","partial","needs_review"},result.safe_summary()
    assert result.ocr_status == "success"
    assert result.document_type == "ktp"
    assert result.data.nik == "0000000000000000"
    assert "FIKTIF" in result.data.nama_lengkap.upper()
    assert result.language == "id-ID"
    request=pipeline.engine.request
    pipeline.engine.initialize()
    assert pipeline.engine.request is request
    assert pipeline.engine.config.profile == "accurate"


def test_default_lock_excludes_paddle():
    text=Path("requirements.lock").read_text().lower()
    assert "paddle" not in text
    assert "pyobjc-framework-vision==11.1" in text
    assert Path("requirements-legacy.lock").exists()



@pytest.mark.integration
def test_native_validation_after_single_extraction():
    from datetime import date
    if os.environ.get("RUN_OCR_INTEGRATION") != "1":pytest.skip("explicit native opt-in")
    path=Path("data/synthetic/phase1/document_001.png")
    if not path.exists():pytest.skip("generate fictional Phase 1 dataset first")
    pipeline=ExtractionPipeline()
    result=pipeline.extract_validated(path,reference_date=date(2026,12,15))
    assert result.extraction.language=="id-ID"
    assert result.validation_status in {"READY","NEEDS_REVIEW"}
    assert result.field_results["nik"].status=="valid"
    assert result.human_verification_status=="unreviewed"
    assert result.timing["validation_ms"]>=0


@pytest.mark.integration
@pytest.mark.parametrize('title,label,number,kind', [
    ('e-KITAP', 'No. KITAP', 'JBHAB42986', 'e_kitap'),
    ('PASSPORT', 'Passport No.', 'E94738954', 'paspor'),
    ('KITAS', 'NIORA', 'JBHAB42986', 'kitas'),
    ('NPWP', 'NPWP', '66.105.600.2-443.000', 'npwp'),
    ('PASPOR', 'NO.PASSPOR/PASSPORT NO', 'B 0445355', 'paspor'),
])
def test_native_alphanumeric_identity_number(tmp_path, title, label, number, kind):
    if os.environ.get('RUN_OCR_INTEGRATION') != '1':
        pytest.skip('explicit native integration opt-in')
    from PIL import Image, ImageDraw, ImageFont
    from ktp_extractor.exporters.mapper import GMVOutputMapper

    image = Image.new('RGB', (1400, 500), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 40)
    for index, text in enumerate((title, f'{label}: {number}',
                                  'Nama: NAMA FIKTIF', 'Alamat: JL. FIKTIF NO. 1')):
        draw.text((50, 40 + index * 100), text, fill='black', font=font)
    path = tmp_path / 'synthetic_identity.png'
    image.save(path)
    result = ExtractionPipeline().extract_validated(path)
    assert result.extraction.ocr_status == 'success'
    assert result.extraction.document_type == kind
    assert result.extraction.data.nik == number
    assert result.validation_status == 'READY'
    row, _ = GMVOutputMapper().map(result.to_dict(), path.name)
    assert row['nik'] == number


@pytest.mark.integration
def test_native_business_card_without_number(tmp_path):
    if os.environ.get('RUN_OCR_INTEGRATION') != '1':
        pytest.skip('explicit native integration opt-in')
    from PIL import Image, ImageDraw, ImageFont
    from ktp_extractor.exporters.mapper import GMVOutputMapper

    image = Image.new('RGB', (1000, 400), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 40)
    for index, text in enumerate(('KARTU NAMA', 'Nama: BUDI CONTOH', 'Pekerjaan: DIREKTUR')):
        draw.text((50, 40 + index * 100), text, fill='black', font=font)
    path = tmp_path / 'synthetic_business_card.png'
    image.save(path)
    result = ExtractionPipeline().extract_validated(path)
    assert result.extraction.document_type == 'kartu_nama'
    assert result.extraction.data.nama_lengkap == 'BUDI CONTOH'
    assert result.extraction.data.nik is None
    assert result.validation_status == 'READY'
    row, _ = GMVOutputMapper().map(result.to_dict(), path.name)
    assert row['document_type'] == 'KARTU NAMA'
    assert row['status'] == 'READY'
    assert row['nik'] is None


@pytest.mark.integration
def test_native_mixed_documents_prefer_ktp(tmp_path):
    if os.environ.get('RUN_OCR_INTEGRATION') != '1':
        pytest.skip('explicit native integration opt-in')
    from PIL import Image, ImageDraw, ImageFont
    from ktp_extractor.models.ktp_data import ALL_FIELDS

    image = Image.new('RGB', (1800, 650), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 30)
    documents = [
        (40, ('PROVINSI JAWA BARAT', 'KOTA BANDUNG', 'NIK: 0000000000000000',
              'Nama: NAMA KTP FIKTIF', 'Tempat/Tgl Lahir: BANDUNG, 01-01-1995',
              'Jenis Kelamin: LAKI-LAKI', 'Alamat: JL. KTP FIKTIF')),
        (970, ('SURAT IZIN MENGEMUDI', 'Nama: NAMA SIM FIKTIF',
               'No. SIM: 001234567890', 'Alamat: JL. SIM FIKTIF')),
    ]
    for x, texts in documents:
        for index, text in enumerate(texts):
            draw.text((x, 40 + index * 70), text, fill='black', font=font)
    path = tmp_path / 'synthetic_mixed_cards.png'
    image.save(path)
    result = ExtractionPipeline(ExtractionConfig(enabled_fields=ALL_FIELDS)).extract_validated(path)
    assert result.extraction.document_type == 'ktp'
    assert result.extraction.data.nik == '0000000000000000'
    assert result.extraction.data.nama_lengkap == 'NAMA KTP FIKTIF'
    assert result.extraction.data.no_sim is None
    assert result.validation_status == 'READY'
