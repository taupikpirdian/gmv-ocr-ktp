"""One bounded OCR retry for a SIM number obscured by the expiry observation."""
from dataclasses import replace
from math import ceil, floor
import re

import cv2

from ktp_extractor.models.ocr_result import OCRLine
from ktp_extractor.parsers.normalizer import normalize_nik, normalize_text, valid_sim_number
from ktp_extractor.parsers.sim_fragments import NUMBER_LABEL
from ktp_extractor.parsers.spatial_parser import valid_box


def _recover_missing_label(image, ocr, engine):
    """A merged block below occupation must reveal its own number label on retry."""
    jobs = [line for line in ocr.lines if re.match(r'^PEKERJAAN\b', normalize_text(line.text), re.I)]
    if len(jobs) != 1 or valid_box(jobs[0]) is None:
        return None
    job = valid_box(jobs[0]); height = job[3] - job[1]
    merged = [line for line in ocr.lines if (box := valid_box(line))
              and re.search(r'[0-9]{6}', line.text)
              and box[3] - box[1] >= 1.25 * height
              and job[0] - height <= box[0] <= job[0] + height
              and -.75 * height <= box[1] - job[3] <= height]
    if not merged:
        return None
    left, top = max(0, floor(job[0] - .4 * height)), max(0, floor(job[1] - .1 * height))
    right, bottom = min(image.shape[1], ceil(job[2] + .8 * height)), min(image.shape[0], ceil(job[3] + height))
    if right-left < 4*height or bottom-top < 8:
        return None
    crop = cv2.resize(image[top:bottom,left:right], None, fx=3, fy=3, interpolation=cv2.INTER_LANCZOS4)
    recovered = engine.infer(crop, ocr.image_id)
    if not recovered.success:
        return None
    from ktp_extractor.parsers.spatial_parser import reconstruct
    from ktp_extractor.parsers.sim_fragments import supplement_sim_number
    rows, _ = reconstruct(recovered.lines)
    candidates = {}
    supplement_sim_number(rows, candidates)
    numbers = candidates.get('no_sim', [])
    if len({normalize_nik(item.value) for item in numbers}) != 1:
        return None
    sources = sorted({source for item in numbers for source in item.sources})
    observations = []
    for source in sources:
        line = recovered.lines[source]
        if valid_box(line) is None:
            return None
        observations.append(OCRLine(line.text, line.confidence,
            [[x/3+left,y/3+top] for x,y in line.bounding_box]))
    return replace(ocr, lines=[*ocr.lines, *observations])


def recover_sim_number(image, ocr, engine):
    labels = [line for line in ocr.lines
              if NUMBER_LABEL.fullmatch(normalize_text(line.text).strip(' :|;'))]
    if not labels:
        return _recover_missing_label(image, ocr, engine)
    if len(labels) != 1:
        return None
    label = valid_box(labels[0])
    if label is None:
        return None
    height = label[3]-label[1]
    # Tall merged expiry boxes and ordinary expiry boxes overlapping the number
    # row can both hide a number. A distant expiry row is not enough evidence.
    merged = []
    for line in ocr.lines:
        box = valid_box(line)
        if (box and (re.match(r'^[BN]ER[IL1]AKU\b',normalize_text(line.text),re.I)
                     or (box[3]-box[1] >= 1.5*height and re.search(r'[0-9]{6}', line.text)))
                and .6*height <= box[3]-box[1] < 3.5*height
                and box[0] <= label[2] and box[2] > label[2]+2*height
                and min(box[3],label[3])-max(box[1],label[1]) >= .1*height):
            merged.append(box)
    if not merged:
        return None
    left = max(0, floor(label[2]))
    right = min(image.shape[1], ceil(max(min(box[2] for box in merged)+.4*height,
                                      label[2]+10*height)))
    top = max(0, floor(label[1]-.25*height))
    bottom = min(image.shape[0], ceil(label[3]+.1*height))
    if right-left < 2*height or bottom-top < 8:
        return None
    crop = image[top:bottom,left:right]
    scale = 3 if bottom-top < 48 else 1
    if scale != 1:
        crop = cv2.resize(crop,None,fx=scale,fy=scale,interpolation=cv2.INTER_LANCZOS4)
    recovered = engine.infer(crop,ocr.image_id)
    if not recovered.success:
        return None
    numeric = [line for line in recovered.lines if valid_sim_number(line.text.strip(' :|;'))]
    if not numeric or len({normalize_nik(line.text.strip(' :|;')) for line in numeric}) != 1:
        return None
    observations = []
    for line in numeric:
        if valid_box(line) is None:
            return None
        box = [[x/scale+left,y/scale+top] for x,y in line.bounding_box]
        observations.append(OCRLine(line.text,line.confidence,box))
    # Retain the first pass and append the actual new OCR observations. Never
    # repair digits, fabricate labels, or reuse the expiry value as an ID.
    return replace(ocr,lines=[*ocr.lines,*observations])
