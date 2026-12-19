"""Read the upper name line when a tall OCR observation merges name/address."""
from dataclasses import replace
from math import floor, ceil
import re
from statistics import median
import cv2

from ktp_extractor.models.ocr_result import OCRLine
from ktp_extractor.parsers.spatial_parser import valid_box


def recover_sim_name(image, ocr, engine, number_sources):
    boxes = [(line, valid_box(line)) for line in ocr.lines]
    heights = [box[3]-box[1] for _, box in boxes if box]
    if not heights:
        return None
    height = median(heights)
    number_boxes = [valid_box(ocr.lines[source]) for source in number_sources]
    merged = [(line, box) for line, box in boxes if box and re.match(r'^N?AMA', line.text, re.I)
              and 1.5*height <= box[3]-box[1] <= 3.2*height
              and any(number and box[0] <= number[0] < box[2]
                      and box[3] < number[1] < box[1]+14*height for number in number_boxes)]
    if len(merged) != 1:
        return None
    _, box = merged[0]
    # A lost initial N can also mean the detected box starts inside the label.
    left, right = max(0, floor(box[0]-.6*height)), min(image.shape[1], ceil(box[2]))
    top = max(0, floor(box[1]))
    bottom = min(image.shape[0], ceil(box[1]+.5*(box[3]-box[1])))
    if bottom-top < 8 or right-left < 3*height:
        return None
    crop = cv2.resize(image[top:bottom,left:right], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    observed = engine.infer(crop, ocr.image_id)
    if not observed.success:
        return None
    names = []
    for line in observed.lines:
        match = re.fullmatch(r'\s*NAMA\s*[:;]\s*(.+?)\s*', line.text, re.I)
        if not match or valid_box(line) is None:
            continue
        value = match[1]
        if (not any(char.isalpha() for char in value)
                or not all(char.isalpha() or char.isspace() or char in ".,'’()-" for char in value)
                or re.search(r'\b(?:ALAMAT|JALAN|JL|JLN|RT|RW|PRIA|WANITA)\b', value, re.I)):
            continue
        names.append((value, line))
    if len({value for value, _ in names}) != 1:
        return None
    observations = [OCRLine(line.text, line.confidence,
        [[x/3+left, y/3+top] for x, y in line.bounding_box]) for _, line in names]
    return replace(ocr, lines=[*ocr.lines, *observations])
