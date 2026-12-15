import json
import os
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from ktp_extractor.config import OCRConfig, PROFILES
from ktp_extractor.engines.base import create_engine
from ktp_extractor.processors.image_processor import PreprocessConfig
from ktp_extractor.utils.hardware import detect
from ktp_extractor.utils.logger import quiet_native, error_code
from ktp_extractor.benchmark.runner import isolated_scenario
from ktp_extractor.benchmark.evaluator import load_truth
from ktp_extractor.benchmark.reporter import report, private_directory, write_json

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
console = Console()

@app.command()
def doctor(models: Path = Path("models")):
    with quiet_native():
        environment = detect(models, legacy=True)
    console.print_json(json.dumps(environment))


def validate(engine, profile):
    if engine not in PROFILES or profile not in PROFILES[engine]:
        raise typer.BadParameter("Choose paddleocr/mobile|server or apple-vision/fast|accurate")


def config_for(profile, models, doc_orientation, unwarping, text_orientation, language_correction):
    return OCRConfig(profile, models, doc_orientation, unwarping, text_orientation, language_correction, language=None, strict_language=False)

@app.command()
def scan(engine: str = typer.Option(...), image: Path = typer.Option(...),
         profile: str = "mobile", models: Path = Path("models"),
         output: Optional[Path] = None, include_text: bool = False,
         doc_orientation: bool = False, unwarping: bool = False, text_orientation: bool = False,
         language_correction: bool = False):
    """Scan locally. Raw text is saved only with --include-text --output PATH."""
    validate(engine, profile)
    if include_text and output is None:
        raise typer.BadParameter("--include-text requires --output; raw text is never printed")
    try:
        selected = create_engine(engine, config_for(profile, models, doc_orientation, unwarping, text_orientation, language_correction))
        with quiet_native():
            result = selected.recognize(image)
        safe = {"engine": engine, "profile": profile, "success": result.success,
                "line_count": len(result.lines), "processing_time_ms": result.processing_time_ms,
                "error": result.error}
        if output:
            private_directory(output.parent)
            write_json(output, result.to_dict() if include_text else safe)
        console.print_json(json.dumps(safe))
        if not result.success:
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(f"Scan failed: {error_code(exc)}")
        raise typer.Exit(1)

@app.command()
def benchmark(engine: str = "all", input: Path = Path("data/samples"),
              ground_truth: Optional[Path] = None, limit: int = typer.Option(100, min=1, max=100),
              repeats: int = typer.Option(3, min=1), warmup: int = typer.Option(1, min=1),
              output: Path = Path("output/benchmark"), models: Path = Path("models"),
              resize: Optional[int] = typer.Option(None, min=16), grayscale: bool = False,
              contrast: float = typer.Option(1., min=.1, max=5.), orientation: bool = True,
              denoise: bool = False, sharpen: bool = False,
              doc_orientation: bool = False, unwarping: bool = False, text_orientation: bool = False,
              language_correction: bool = False):
    """One-worker benchmark, at most 100 authorized samples. No raw OCR is retained."""
    if engine != "all" and engine not in PROFILES:
        raise typer.BadParameter("Unknown engine")
    if not input.is_dir():
        raise typer.BadParameter("Input directory unavailable")
    paths = sorted((p for p in input.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}), key=lambda p:p.name)[:limit]
    if not paths:
        console.print("No supported images; benchmark was not run.")
        raise typer.Exit(1)
    try:
        truth = load_truth(ground_truth)
    except Exception:
        raise typer.BadParameter("Invalid ground truth; expected unique filename entries in a JSON array")
    preprocessing = PreprocessConfig(resize, grayscale, contrast, orientation, denoise, sharpen)
    summaries, performance, accuracy = [], [], []
    with quiet_native():
        environment = detect(models, legacy=True)
    for name in PROFILES if engine == "all" else [engine]:
        for profile in PROFILES[name]:
            config = config_for(profile, models, doc_orientation, unwarping, text_orientation, language_correction)
            summary, rows, evaluated = isolated_scenario(name, config, paths, preprocessing, truth, repeats, warmup)
            summaries.append(summary)
            performance.extend(rows)
            accuracy.extend(evaluated)
    environment["benchmark"] = {"dataset_images": len(paths), "annotated_images": sum(p.name in truth for p in paths),
                                "order": "filename ascending", "dataset_kind": "user supplied; verify provenance"}
    report(output, summaries, performance, accuracy, environment)
    console.print("Reports generated. See benchmark_report.md; no raw OCR text retained.")
    if any(s["failed_images"] or s["initialization_error"] for s in summaries):
        raise typer.Exit(1)

if __name__ == "__main__":
    os.umask(0o077)
    app()
