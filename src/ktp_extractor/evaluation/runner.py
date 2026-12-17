"""Bounded, sequential parser evaluation. Reports contain counts/scores, never values."""
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from statistics import mean
import csv
from io import StringIO
import json
import numpy as np
from rapidfuzz.fuzz import ratio
from rich.progress import track
from ktp_extractor.benchmark.evaluator import load_truth, normalize
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ocr_result import OCRLine, OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.storage import write_private

REPORT_FILES = ("parser_summary.json", "field_accuracy.csv", "error_summary.csv", "evaluation_report.md")
ALIASES = {"nama": "nama_lengkap"}


def comparable(value) -> str | None:
    if value is None:
        return None
    return normalize(value.isoformat() if isinstance(value, date) else str(value))


def manual_parse(truth: dict, config: ExtractionConfig):
    if isinstance(truth.get("manual_ocr_result"), dict):
        return KTPParser(config).parse(OCRResult.from_dict(truth["manual_ocr_result"]))
    transcript = truth.get("transcription")
    if not transcript:
        return None
    ocr = OCRResult("manual-transcription", "none", "image_0000", success=True,
                    lines=[OCRLine(text, None, []) for text in transcript.splitlines() if text.strip()])
    return KTPParser(config).parse(ocr)


def evaluate_run(paths: list[Path], truth: dict, config: ExtractionConfig,
                 pipeline_factory=ExtractionPipeline) -> tuple[dict, list[dict], list[dict]]:
    pipeline = pipeline_factory(config)
    counts = Counter()
    errors = Counter()
    timings = []
    field_counts = {name: Counter() for name in config.enabled_fields}
    address_similarities = []
    for path in track(paths, description=f"Vision Accurate correction={config.language_correction}"):
        result = pipeline.extract(path)
        counts["ocr_success"] += result.ocr_status == "success"
        counts["extraction_success"] += result.status in {"extracted", "partial"}
        counts["structured_output"] += result.status in {"extracted", "partial", "needs_review"}
        counts["needs_review"] += result.status == "needs_review"
        counts["failed"] += result.status == "failed"
        counts["status_"+result.status] += 1
        counts["document_"+result.document_type] += 1
        counts["filled"] += sum(getattr(result.data, name) is not None for name in config.enabled_fields)
        timings.append(result.timing)
        for warning in result.warnings:
            errors[(warning.code, warning.field or "", "warning")] += 1
        label = truth.get(path.name)
        if label is None:
            continue
        expected = {ALIASES.get(k, k): v for k, v in label.get("fields", {}).items()}
        audit = manual_parse(label, config)
        if label.get("document_type") == "non_ktp":
            counts["known_non_ktp"] += 1
            counts["false_extraction"] += any(getattr(result.data, name) is not None for name in config.enabled_fields)
        for name in config.enabled_fields:
            if name not in expected:
                continue
            reference = comparable(expected[name])
            actual = comparable(getattr(result.data, name))
            fc = field_counts[name]
            if reference is None:
                fc["expected_absent"] += 1
                fc["false_positive"] += actual is not None
                continue
            fc["annotated"] += 1
            fc["extracted"] += actual is not None
            fc["correct"] += actual == reference
            fc["missing"] += actual is None
            if name == "alamat":
                address_similarities.append(ratio(reference, actual or "")/100)
            if actual != reference:
                attribution = ("unattributed" if audit is None else
                               "ocr_or_layout" if comparable(getattr(audit.data, name)) == reference
                               else "parser_or_annotation")
                errors[("EXACT_MISMATCH", name, attribution)] += 1
    total = len(paths)
    expected_total = sum(fc["annotated"] for fc in field_counts.values())
    annotated_missing = sum(fc["missing"] for fc in field_counts.values())
    rows = [{"language_correction": config.language_correction, "field": name,
             "annotated_count": fc["annotated"], "correct_count": fc["correct"],
             "exact_match_accuracy": fc["correct"]/fc["annotated"] if fc["annotated"] else None,
             "annotated_field_extraction_rate": fc["extracted"]/fc["annotated"] if fc["annotated"] else None,
             "missing_count": fc["missing"], "expected_absent_count": fc["expected_absent"],
             "false_positive_count": fc["false_positive"]} for name, fc in field_counts.items()]
    accuracy = {row["field"]+"_exact": row["exact_match_accuracy"] for row in rows}
    parser_times = [t.get("parser_ms", 0) for t in timings]
    summary = {"language_correction": config.language_correction, "total_documents": total,
               "annotated_documents": sum(p.name in truth for p in paths),
               "ocr_success_rate": counts["ocr_success"]/total,
               "extraction_success_rate": counts["extraction_success"]/total,
               "structured_output_rate": counts["structured_output"]/total,
               "field_extraction_rate": counts["filled"]/(total*len(config.enabled_fields)),
               "missing_field_rate": 1-counts["filled"]/(total*len(config.enabled_fields)),
               "annotated_missing_field_rate": annotated_missing/expected_total if expected_total else None,
               "annotated_field_extraction_rate": 1-annotated_missing/expected_total if expected_total else None,
               "document_type_counts": {k: counts["document_"+k] for k in ("ktp", "non_ktp", "unknown")},
               "extraction_status_counts": {k: counts["status_"+k] for k in ("extracted", "partial", "needs_review", "unsupported_document", "failed")},
               "needs_review_rate": counts["needs_review"]/total,
               "failed_documents": counts["failed"],
               "false_extraction_rate": counts["false_extraction"]/counts["known_non_ktp"] if counts["known_non_ktp"] else None,
               "average_ocr_ms": mean(t.get("ocr_ms", 0) for t in timings),
               "average_parser_ms": mean(parser_times),
               "p95_parser_ms": float(np.percentile(parser_times, 95)),
               "average_end_to_end_ms": mean(t["total_ms"] for t in timings),
               "total_initialization_ms": sum(t.get("initialization_ms", 0) for t in timings),
               "estimated_50000_seconds": mean(t["total_ms"] for t in timings)*50 if not counts["failed"] else None,
               "accuracy": {**accuracy, "alamat_similarity": mean(address_similarities) if address_similarities else None}}
    error_rows = [{"language_correction": config.language_correction, "code": code,
                   "field": name, "attribution": source, "count": count}
                  for (code, name, source), count in sorted(errors.items())]
    return summary, rows, error_rows


def csv_text(rows: list[dict], fallback: tuple[str, ...]) -> str:
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else fallback)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def evaluate_directory(directory: Path, ground_truth: Path | None, output: Path,
                       config: ExtractionConfig, limit: int = 100, overwrite: bool = False,
                       pipeline_factory=ExtractionPipeline) -> dict:
    if not directory.is_dir() or not 1 <= limit <= 100:
        raise ValueError("invalid_evaluation_input")
    paths = sorted((p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}), key=lambda p:p.name)[:limit]
    if not paths:
        raise ValueError("no_supported_images")
    if not overwrite and any((output/name).exists() for name in REPORT_FILES):
        raise FileExistsError("evaluation_output_exists")
    if ground_truth is not None and any((output/name).resolve() == ground_truth.resolve() for name in REPORT_FILES):
        raise ValueError("report_cannot_replace_ground_truth")
    truth = load_truth(ground_truth)
    summaries, fields, errors = [], [], []
    for correction in (False, True):
        summary, field_rows, error_rows = evaluate_run(paths, truth, replace(config, language_correction=correction), pipeline_factory)
        summaries.append(summary)
        fields.extend(field_rows)
        errors.extend(error_rows)
    off, on = summaries
    comparison = {name+"_delta_on_minus_off": (on["accuracy"][name]-off["accuracy"][name]
                  if on["accuracy"].get(name) is not None and off["accuracy"].get(name) is not None else None)
                  for name in ("nik_exact", "nama_lengkap_exact")}
    summary = {"schema_version": "1.0", "runs": summaries,
               "ocr": {"engine": "apple-vision", "profile": "accurate", "language": "id-ID", "offline": True},
               "configuration": {"enabled_fields": list(config.enabled_fields), "priority_fields": list(config.priority_fields),
                                 "fuzzy_threshold": config.fuzzy_threshold, "preprocessing": config.preprocessing.to_dict()},
               "language_correction_comparison": comparison,
               "methodology": "Same filename order, one sequential worker, one extraction per image per correction condition; a merged SIM number/expiry row may trigger one bounded regional OCR recovery. End-to-end includes first initialization and any recovery. Accuracy excludes unannotated fields; missing annotated values count as failures. Macro address similarity. False extraction is document rate on annotated non-KTP only. Manual transcription attribution is counterfactual and includes layout/annotation uncertainty. Estimates are linear extrapolation, not production guarantees."}
    lines = ["# Parser evaluation (actual measurements)", "", "| Metric | Correction off | Correction on |", "|---|---:|---:|"]
    keys = ["total_documents", "ocr_success_rate", "extraction_success_rate", "field_extraction_rate",
            "missing_field_rate", "annotated_missing_field_rate", "annotated_field_extraction_rate", "needs_review_rate", "false_extraction_rate",
            "average_ocr_ms", "average_parser_ms", "p95_parser_ms", "average_end_to_end_ms", "estimated_50000_seconds"]
    keys += ["nik_exact", "nama_lengkap_exact", "tempat_lahir_exact", "tanggal_lahir_exact", "alamat_exact", "alamat_similarity", "pekerjaan_exact"]
    for key in keys:
        values = [s.get(key, s["accuracy"].get(key)) for s in summaries]
        lines.append("| "+key+" | "+" | ".join("N/A" if v is None else f"{v:.4f}" for v in values)+" |")
    lines += ["", summary["methodology"], "", "No production accuracy claim. Language correction is configurable; compare NIK and name exact match, never select by confidence alone. Unavailable ground truth means N/A accuracy. No raw values or input filenames are retained."]
    payloads = [json.dumps(summary, indent=2)+"\n", csv_text(fields, ("field", "exact_match_accuracy")),
                csv_text(errors, ("language_correction", "code", "field", "attribution", "count")), "\n".join(lines)+"\n"]
    for name, text in zip(REPORT_FILES, payloads):
        write_private(output/name, text, overwrite)
    return summary
