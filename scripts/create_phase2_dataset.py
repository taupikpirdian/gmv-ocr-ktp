"""Authored extraction stress fixtures. Scores are simulated test inputs, not Vision output."""
import argparse
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
import runpy
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ktp_data import DEFAULT_FIELDS, KTPData
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.utils.storage import write_private


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overwrite",action="store_true")
    args=parser.parse_args()
    os.umask(0o077)
    root=Path("data/synthetic/phase2")
    destination=root/"extractions"
    expected=runpy.run_path("scripts/create_phase1_dataset.py")["FIELDS"]
    fixture=json.loads(Path("tests/fixtures/complete_ktp.json").read_text())
    base=KTPParser().parse(OCRResult.from_dict(fixture))
    base.engine="synthetic-fixture"
    base.profile="authored-extraction"
    base.language=None
    base.timing={}  # No invented OCR/end-to-end durations.
    for name in base.enabled_fields:base.field_confidence[name]=.99
    records=[]
    labels=[]
    for index in range(1,17):
        source=deepcopy(base)
        source.image_id=f"image_{index:04d}"
        truth={k:expected[k] for k in DEFAULT_FIELDS}
        doc_type="ktp"
        if index in {2,3}:source.data.nama_lengkap="NAMA SALAH FIKTIF"
        if index in {3,4}:source.field_confidence["nama_lengkap"]=.85
        if index==5:source.field_confidence["nama_lengkap"]=.92
        if index==6:
            source.data.nik=None
            source.field_confidence["nik"]=None
            source.status="needs_review"
            source.add_warning("FIELD_NOT_FOUND","nik")
        if index==7:
            source.data.nik="0"*15
            source.status="needs_review"
            source.add_warning("INVALID_NIK_FORMAT","nik")
        if index==8:
            source.data.nik="0"*15+"O"
            source.status="needs_review"
            source.add_warning("AMBIGUOUS_NIK","nik")
        if index==9:
            source.data.nik=None
            source.field_confidence["nik"]=None
            source.field_candidates["nik"]=["0000000000000000","0000000000000001"]
            source.status="needs_review"
            source.add_warning("MULTIPLE_FIELD_CANDIDATES","nik")
        if index==10:source.data.tanggal_lahir=date(2027,1,1)
        if index==11:source.field_confidence["nik"]=None
        if index==12:
            source.data=KTPData()
            source.field_confidence={}
            source.status="failed"
            source.ocr_status="failed"
            source.add_warning("OCR_ERROR")
        if index==13:
            source.data=KTPData()
            source.field_confidence={}
            source.status="unsupported_document"
            source.document_type="non_ktp"
            source.add_warning("UNSUPPORTED_DOCUMENT")
            doc_type="non_ktp"
            truth={k:None for k in DEFAULT_FIELDS}
        if index==14:source.data.nama_lengkap="NAMA FIKTIF NIK: 0000000000000000"
        if index==15:source.data.rt="OO1"
        if index==16:
            source.data.rt=None
            source.field_confidence["rt"]=None
            truth["rt"]=None  # Known absent, not a missing positive annotation.
        source.missing_fields=[k for k in source.enabled_fields if getattr(source.data,k) is None]
        filename=f"image_{index:04d}.json"
        records.append((destination/filename,json.dumps(source.to_dict(),indent=2)+"\n"))
        labels.append({"filename":filename,"document_type":doc_type,"fields":truth,
                       "provenance":"Independent fictional authored truth. Extraction confidence is simulated for threshold tests."})
    label_path=root/"labels.json"
    if not args.overwrite and (label_path.exists() or any(path.exists() for path,_ in records)):
        raise SystemExit("Synthetic output exists; use --overwrite explicitly.")
    for path,text in records:write_private(path,text,args.overwrite)
    write_private(label_path,json.dumps(labels,indent=2)+"\n",args.overwrite)
    print("Created 16 fictional extraction fixtures. Confidence scores are simulated, not measured Apple Vision scores.")

if __name__=="__main__":main()
