import csv
import json
from pathlib import Path


def private_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n")
    path.chmod(0o600)


def write_csv(path: Path, rows: list[dict]) -> None:
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    path.chmod(0o600)


def recommendations(summaries: list[dict]) -> str:
    eligible = [s for s in summaries if s["success_rate"] == 1 and not s["initialization_error"]]
    if not eligible:
        return "No reliable performance recommendation: no fully successful scenario. Accuracy recommendation pending verified ground truth."
    fastest = min(eligible, key=lambda s:s["average_time_ms"])["scenario"]
    observable = [s for s in eligible if s.get("child_processes_observable") is True]
    smallest = (min(observable, key=lambda s:s["peak_memory_bytes"])["scenario"]
                if observable else "N/A (process tree unavailable)")
    text = f"Fastest measured: {fastest}. Lowest sampled peak RSS: {smallest}. "
    scored = [s for s in eligible if s.get("nik_name_coverage") == 1 and all(s["accuracy"].get(k) is not None for k in ("nik_exact", "nama_exact"))]
    if len(scored) != len(summaries):
        return text+"Accuracy, balanced choice, primary and fallback recommendations pending ground truth coverage and successful results for all scenarios."
    ranked = sorted(scored, key=lambda s:(-s["accuracy"]["nik_exact"], -s["accuracy"]["nama_exact"], s["average_time_ms"]))
    return text+f"Accuracy-first candidate / balance (NIK then name then time): {ranked[0]['scenario']}. Fallback candidate: {ranked[1]['scenario'] if len(ranked)>1 else 'N/A'}. Validate on representative authorized KTP data before selecting a primary engine."


def report(directory: Path, summaries: list[dict], performance: list[dict],
           accuracy: list[dict], environment: dict) -> None:
    directory = Path(directory)
    private_directory(directory)
    write_json(directory/"benchmark_summary.json", summaries)
    write_json(directory/"environment.json", environment)
    flat = [{**{k:v for k,v in s.items() if not isinstance(v, dict)}, **s["accuracy"]} for s in summaries]
    write_csv(directory/"benchmark_summary.csv", flat)
    write_csv(directory/"performance_details.csv", performance)
    write_csv(directory/"accuracy_details.csv", accuracy)
    columns = [s["scenario"] for s in summaries]
    lines = ["# Actual OCR benchmark", "", "| Metric | "+" | ".join(columns)+" |",
             "|---|"+"---|"*len(columns)]
    for label, key in [("Total images", "total_images"), ("Success rate", "success_rate"),
                       ("Avg time/image (ms)", "average_time_ms"), ("P95 (ms)", "p95_time_ms"),
                       ("Images/second", "images_per_second"), ("Peak RAM (bytes)", "peak_memory_bytes"),
                       ("NIK accuracy", "nik_exact"), ("Nama accuracy", "nama_exact"), ("CER", "cer"),
                       ("Estimated 50K duration (seconds)", "estimated_50000_seconds")]:
        values = [s.get(key, s["accuracy"].get(key)) for s in summaries]
        lines.append("| "+label+" | "+" | ".join("N/A" if v is None else f"{v:.4f}" for v in values)+" |")
    lines += ["", recommendations(summaries), "", "One worker; same ordered dataset. Times exclude download, initialization, warmup, resource sampling and report writing. Total per image includes loading, preprocessing and adapter inference. Vision adapter inference includes PNG encoding. RAM is sampled process-tree RSS; shared pages may be double-counted, OS services outside the tree excluded, and brief peaks missed. CPU uses one logical core = 100%. Confidence is not accuracy. Accuracy is macro-averaged over annotated images and repetitions; missing annotations are excluded. Estimates suppressed for incomplete success. Bounding boxes refer to EXIF-corrected/preprocessed pixels."]
    (directory/"benchmark_report.md").write_text("\n".join(lines)+"\n")
    (directory/"benchmark_report.md").chmod(0o600)
