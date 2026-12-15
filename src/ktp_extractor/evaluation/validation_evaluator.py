"""Bounded, local evaluation. OCR once; replay three policies on the same extractions."""
from collections import Counter
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
from statistics import mean
import unicodedata
from uuid import uuid4
import numpy as np
from rich.progress import track
from ktp_extractor.benchmark.evaluator import load_truth
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.evaluation.runner import comparable, csv_text, ALIASES
from ktp_extractor.models.extraction_result import ExtractionResult, ExtractionWarning
from ktp_extractor.models.validation_result import ValidationResult
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.storage import write_private
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules

REPORT_FILES = ("validation_summary.json", "validation_summary.csv", "field_validation.csv",
                "threshold_comparison.csv", "review_reason_summary.csv", "validation_report.md")


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator/denominator if denominator else None


def canonical(value) -> str | None:
    text = comparable(value)
    return unicodedata.normalize("NFC", text) if text is not None else None


def assess_truth(result: ValidationResult, label: dict | None, priorities: tuple[str, ...]) -> dict:
    """Unknown/partial labels are never silently promoted to correct documents."""
    assessment = {"correct": None, "priority_exact": None, "nik_exact": None, "nama_lengkap_exact": None}
    if label is None:
        return assessment
    source = result.extraction
    expected = {ALIASES.get(k, k): v for k, v in label.get("fields", {}).items()}
    for value in expected.values():
        if value is not None and not isinstance(value, str):
            raise ValueError("ground_truth_fields_require_strings_or_null")
    actual = source.data.to_dict(source.enabled_fields)
    actual.update(result.normalized_data)
    for key in ("nik", "nama_lengkap"):
        if key in expected and expected[key] is not None:
            assessment[key+"_exact"] = canonical(actual.get(key)) == canonical(expected[key])
    if all(k in expected and expected[k] is not None for k in priorities):
        assessment["priority_exact"] = all(canonical(actual.get(k)) == canonical(expected[k]) for k in priorities)
    scope = set(source.enabled_fields) | set(priorities)
    mismatch = any(canonical(actual.get(k)) != canonical(expected[k]) for k in scope if k in expected)
    expected_type = label.get("document_type")
    if expected_type is not None and expected_type not in {"ktp", "non_ktp", "unknown"}:
        raise ValueError("invalid_ground_truth_document_type")
    if expected_type in {"ktp", "non_ktp"} and source.document_type != expected_type:
        mismatch = True
    if expected_type == "non_ktp" and any(v is not None for v in actual.values()):
        mismatch = True
    if mismatch:
        assessment["correct"] = False
    elif expected_type == "non_ktp" and source.document_type == "non_ktp" and result.validation_status == "UNSUPPORTED":
        assessment["correct"] = True
    elif (expected_type == "ktp" and all(k in expected for k in scope)
          and source.ocr_status == "success" and source.status != "failed"):
        assessment["correct"] = True
    return assessment


def profile_metrics(name: str, results: list[ValidationResult], labels: list[dict | None],
                    priority_fields: tuple[str, ...]) -> tuple[dict, list[dict], list[dict]]:
    if not results or len(results) != len(labels):
        raise ValueError("invalid_evaluation_records")
    states = Counter(r.validation_status for r in results)
    counts = Counter()
    per_field = {}
    reasons = Counter()
    validation_times = []
    end_to_end = []
    for result, label in zip(results, labels):
        truth = assess_truth(result, label, priority_fields)
        correct = truth["correct"]
        ready = result.validation_status == "READY"
        if correct is not None:
            counts["known_correct" if correct else "known_incorrect"] += 1
            if ready:
                counts["ready_known"] += 1
                counts["ready_correct"] += bool(correct)
                counts["false_acceptance"] += not correct
            if correct and result.validation_status == "NEEDS_REVIEW":
                counts["false_review"] += 1
            if not correct and not ready:
                counts["error_detected"] += 1
        else:
            counts["unknown_correctness"] += 1
        for metric in ("priority_exact", "nik_exact", "nama_lengkap_exact"):
            value = truth[metric]
            if value is not None:
                counts[metric+"_n"] += 1
                counts[metric+"_correct"] += bool(value)
                if ready:
                    counts[metric+"_ready_n"] += 1
                    counts[metric+"_ready_correct"] += bool(value)
        for field_name, field in result.field_results.items():
            fc = per_field.setdefault(field_name, Counter())
            fc["enabled"] += 1
            fc[field.status] += 1
            fc["confidence_"+field.confidence_category] += 1
        reasons.update(set(result.review_reasons))
        validation_times.append(result.timing["validation_ms"])
        if "total_ms" in result.extraction.timing:
            end_to_end.append(result.timing["total_ms"])
    field_total = sum(fc["enabled"] for fc in per_field.values())
    total = len(results)
    summary = {"profile": name, "priority_confidence_minimum": results[0].policy["confidence"]["priority_minimum"],
               "total_documents": total, "status_counts": {s: states[s] for s in ("READY", "NEEDS_REVIEW", "FAILED", "UNSUPPORTED")},
               **{s.lower()+"_rate": states[s]/total for s in ("READY", "NEEDS_REVIEW", "FAILED", "UNSUPPORTED")},
               "field_validation_rate": ratio(sum(fc["valid"] for fc in per_field.values()), field_total),
               "field_missing_rate": ratio(sum(fc["missing"] for fc in per_field.values()), field_total),
               "field_ambiguity_rate": ratio(sum(fc["ambiguous"] for fc in per_field.values()), field_total),
               "priority_field_exact_match_accuracy": ratio(counts["priority_exact_correct"], counts["priority_exact_n"]),
               "nik_exact_match_accuracy": ratio(counts["nik_exact_correct"], counts["nik_exact_n"]),
               "nama_exact_match_accuracy": ratio(counts["nama_lengkap_exact_correct"], counts["nama_lengkap_exact_n"]),
               "accuracy_of_ready_documents": ratio(counts["ready_correct"], counts["ready_known"]),
               "false_acceptance_rate": ratio(counts["false_acceptance"], counts["known_incorrect"]),
               "false_review_rate": ratio(counts["false_review"], counts["known_correct"]),
               "error_detection_rate": ratio(counts["error_detected"], counts["known_incorrect"]),
               "nik_accuracy_ready": ratio(counts["nik_exact_ready_correct"], counts["nik_exact_ready_n"]),
               "nama_accuracy_ready": ratio(counts["nama_lengkap_exact_ready_correct"], counts["nama_lengkap_exact_ready_n"]),
               "average_validation_ms": mean(validation_times),
               "p95_validation_ms": float(np.percentile(validation_times,95)),
               "average_end_to_end_ms": mean(end_to_end) if end_to_end else None,
               "end_to_end_documents": len(end_to_end),
               "estimated_review_count_50000": 50000*states["NEEDS_REVIEW"]/total,
               "denominators": {**dict(counts), "field_occurrences": field_total},
               "false_acceptance_count": counts["false_acceptance"], "false_review_count": counts["false_review"]}
    field_rows = [{"profile": name, "field": field_name, "enabled_occurrences": fc["enabled"],
                   **{state: fc[state] for state in ("valid", "invalid", "missing", "ambiguous", "unchecked")},
                   **{level+"_confidence": fc["confidence_"+level] for level in ("high", "medium", "low", "unknown")}}
                  for field_name, fc in sorted(per_field.items())]
    reason_rows = [{"profile": name, "code": code, "document_count": count} for code, count in sorted(reasons.items())]
    return summary, field_rows, reason_rows


def evaluate_validation_directory(directory: Path, ground_truth: Path | None, output: Path,
        extraction_config: ExtractionConfig, rules: ValidationRules, limit: int = 100,
        overwrite: bool = False, input_format: str = "images", reference_date: date | None = None,
        thresholds: dict[str, float] | None = None, pipeline_factory=ExtractionPipeline) -> dict:
    if not directory.is_dir() or not 1 <= limit <= 100 or input_format not in {"images", "extractions"}:
        raise ValueError("invalid_validation_evaluation_input")
    extensions = {".png", ".jpg", ".jpeg"} if input_format == "images" else {".json"}
    paths = sorted((p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in extensions
                    and (ground_truth is None or p.resolve() != ground_truth.resolve())), key=lambda p:p.name)[:limit]
    if not paths:
        raise ValueError("no_evaluation_records")
    targets = [output/name for name in REPORT_FILES]
    if any(target.is_symlink() for target in targets) or (not overwrite and any(p.exists() for p in targets)):
        raise FileExistsError("validation_output_exists")
    if ground_truth is not None and any(p.resolve() == ground_truth.resolve() for p in targets):
        raise ValueError("report_cannot_replace_ground_truth")
    if any(t.resolve() == p.resolve() for t in targets for p in paths):
        raise ValueError("report_cannot_replace_input")
    profiles = rules.threshold_profiles(thresholds)
    truth = load_truth(ground_truth)
    pipeline = pipeline_factory(extraction_config) if input_format == "images" else None
    records = []
    ingestion_errors = 0
    for path in track(paths, description="Extract once" if pipeline else "Read extraction records (no OCR)"):
        if pipeline:
            source = pipeline.extract(path)
        else:
            try:
                source = ExtractionResult.from_dict(json.loads(path.read_text()))
            except Exception:
                source = ExtractionResult("image_"+uuid4().hex[:12], warnings=[ExtractionWarning("PARSER_ERROR")])
                ingestion_errors += 1
        records.append(source)
    labels = [truth.get(p.name) for p in paths]
    reference_date = reference_date if reference_date is not None else date.today()
    summaries, field_rows, reason_rows = [], [], []
    for name, policy in profiles.items():
        validator = KTPValidator(policy, reference_date)
        results = [validator.validate(record) for record in records]
        summary, fields, reasons = profile_metrics(name, results, labels, policy.priority_fields)
        summaries.append(summary)
        field_rows.extend(fields)
        reason_rows.extend(reasons)
    report = {"schema_version": "1.0", "total_documents": len(records), "input_format": input_format,
              "annotated_documents": sum(label is not None for label in labels), "ingestion_errors": ingestion_errors,
              "ocr_invocations": len(paths) if input_format == "images" else 0,
              "additional_ocr_for_threshold_comparison": 0,
              "reference_date": reference_date.isoformat(), "base_policy": asdict(rules),
              "profiles": summaries, "production_calibration": "pending",
              "timing_basis": "current extraction plus current validation" if pipeline else "current validation; end-to-end uses recorded extraction timing only when available",
              "methodology": "Same extraction for all policies. Values compared after only documented safe normalization. Incorrect means any known annotated mismatch (including missing positives/type errors). Correct requires complete enabled-plus-priority-field annotations and known KTP type, or a correctly rejected known non-KTP. Partial all-matching annotations remain unknown. False acceptance=incorrect READY/known incorrect. False review=correct NEEDS_REVIEW/known correct. Error detection=incorrect not READY/known incorrect. READY accuracy=correct READY/known-correctness READY. Unknown ground truth is excluded, never assumed correct. Priority accuracy=joint exact match over documents with all priority annotations. Field rates use all enabled field occurrences. Review volume is a linear extrapolation, not actual 50K processing."}
    flat = [{k:v for k,v in s.items() if not isinstance(v, dict)} for s in summaries]
    lines = ["# Validation threshold evaluation — actual measurements", "", "| Metric | Relaxed | Balanced | Strict |", "|---|---:|---:|---:|"]
    for key in ("ready_rate", "needs_review_rate", "failed_rate", "unsupported_rate", "field_validation_rate", "field_missing_rate", "field_ambiguity_rate",
                "priority_field_exact_match_accuracy", "nik_exact_match_accuracy", "nama_exact_match_accuracy",
                "accuracy_of_ready_documents", "false_acceptance_rate", "false_review_rate", "error_detection_rate",
                "nik_accuracy_ready", "nama_accuracy_ready", "average_validation_ms", "p95_validation_ms",
                "average_end_to_end_ms", "estimated_review_count_50000"):
        lines.append("| "+key+" | "+" | ".join("N/A" if s[key] is None else f"{s[key]:.4f}" for s in summaries)+" |")
    lines += ["", report["methodology"], "", "Thresholds are initial heuristics. No production threshold selected. Synthetic results do not establish identity validity. READY is automated disposition only; human verification remains unreviewed. Reports contain no identity values or input filenames."]
    payloads = [json.dumps(report,indent=2)+"\n", csv_text(flat,("profile",)), csv_text(field_rows,("profile","field")),
                csv_text(flat,("profile",)), csv_text(reason_rows,("profile","code","document_count")), "\n".join(lines)+"\n"]
    for target,text in zip(targets,payloads):
        write_private(target,text,overwrite)
    return report
