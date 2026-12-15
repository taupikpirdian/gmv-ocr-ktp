"""Apple Vision-only extraction CLI. Historical benchmark lives in legacy_cli."""
from dataclasses import replace
from datetime import date
import re
import json
import os
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.hardware import detect
from ktp_extractor.utils.logger import quiet_native
from ktp_extractor.utils.storage import write_structured, validate_output_name
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules
from ktp_extractor.models.validation_result import ValidationResult

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
console = Console()


def options(path: Path | None, language_correction: bool | None, fields: str | None) -> ExtractionConfig:
    config = ExtractionConfig.load(path)
    if language_correction is not None:
        config = replace(config, language_correction=language_correction)
    if fields is not None:
        config = replace(config, enabled_fields=tuple(k.strip() for k in fields.split(",")))
    return config


def output_preflight(output: Path | None, overwrite: bool, source: Path | None = None) -> None:
    if output:
        validate_output_name(output)
        if source is not None and (output.resolve() == source.resolve() or
                                   (output.exists() and source.exists() and output.samefile(source))):
            raise ValueError("output_cannot_replace_input")
        if (output.exists() or output.is_symlink()) and not overwrite:
            raise FileExistsError("output_exists")


def finish(result: ExtractionResult | ValidationResult, output: Path | None, overwrite: bool) -> None:
    if output:
        write_structured(output, result, overwrite)
    console.print_json(json.dumps(result.safe_summary()))
    if getattr(result, "status", None) == "failed" or getattr(result, "validation_status", None) == "FAILED":
        raise typer.Exit(1)


@app.command()
def doctor() -> None:
    try:
        with quiet_native():
            environment = detect()
        console.print_json(json.dumps(environment))
        if not environment["native_arm64"] or not environment["required_language_available"]:
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception:
        console.print("DOCTOR_ERROR")
        raise typer.Exit(1)


@app.command()
def extract(image: Path = typer.Option(...), output: Optional[Path] = None,
            config: Optional[Path] = None, language_correction: Optional[bool] = None,
            fields: Optional[str] = None, overwrite: bool = False,
            extraction_only: bool = False, reference_date: Optional[str] = None) -> None:
    """Extract once using offline Apple Vision Accurate / id-ID. No values printed."""
    try:
        output_preflight(output, overwrite, image)
        selected = options(config, language_correction, fields)
        pipeline = ExtractionPipeline(selected)
        result = (pipeline.extract(image) if extraction_only else
                  pipeline.extract_validated(image, ValidationRules.load(config), reference(reference_date)))
        finish(result, output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("EXTRACTION_COMMAND_ERROR")
        raise typer.Exit(1)


@app.command(name="parse")
def parse_command(input: Path = typer.Option(...), output: Optional[Path] = None,
                  config: Optional[Path] = None, fields: Optional[str] = None,
                  overwrite: bool = False) -> None:
    """Parse a local standardized OCRResult; does not invoke OCR."""
    try:
        output_preflight(output, overwrite, input)
        selected = options(config, None, fields)
        data = json.loads(input.read_text())
        ocr = OCRResult.from_dict(data)
        # User-supplied IDs may contain personal data; do not trust them in terminal/output.
        from uuid import uuid4
        ocr.image_id = "image_"+uuid4().hex[:12]
        finish(KTPParser(selected).parse(ocr), output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("PARSER_INPUT_ERROR")
        raise typer.Exit(1)


@app.command(name="evaluate-parser")
def evaluate_parser(input: Path = typer.Option(...), ground_truth: Optional[Path] = None,
                    output: Path = Path("output/evaluation"), config: Optional[Path] = None,
                    limit: int = typer.Option(100, min=1, max=100), overwrite: bool = False) -> None:
    """Evaluate correction off/on sequentially on at most 100 images. No raw data saved."""
    try:
        from ktp_extractor.evaluation.runner import evaluate_directory
        summary = evaluate_directory(input, ground_truth, output, ExtractionConfig.load(config), limit, overwrite)
        console.print_json(json.dumps({"reports_generated": True,
                                      "documents_per_condition": summary["runs"][0]["total_documents"],
                                      "language_correction_conditions": [False, True]}))
        if any(run["failed_documents"] for run in summary["runs"]):
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("EVALUATION_ERROR")
        raise typer.Exit(1)



def reference(value: str | None) -> date | None:
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid_reference_date")
    return date.fromisoformat(value)


@app.command(name="validate")
def validate_command(input: Path = typer.Option(...), output: Optional[Path] = None,
                     config: Optional[Path] = None, reference_date: Optional[str] = None,
                     overwrite: bool = False) -> None:
    """Validate existing extraction JSON; never instantiate or invoke OCR."""
    try:
        output_preflight(output, overwrite, input)
        extraction = ExtractionResult.from_dict(json.loads(input.read_text()))
        result = KTPValidator(ValidationRules.load(config), reference(reference_date)).validate(extraction)
        finish(result, output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("VALIDATION_INPUT_ERROR")
        raise typer.Exit(1)


@app.command(name="evaluate-validation")
def evaluate_validation(input: Path = typer.Option(...), ground_truth: Optional[Path] = None,
                        output: Path = Path("output/validation"), config: Optional[Path] = None,
                        input_format: str = "images", limit: int = typer.Option(100, min=1, max=100),
                        reference_date: Optional[str] = None, overwrite: bool = False,
                        relaxed_min: float = typer.Option(.80, min=0, max=1),
                        balanced_min: float = typer.Option(.90, min=0, max=1),
                        strict_min: float = typer.Option(.95, min=0, max=1)) -> None:
    """Bounded evaluation: one OCR/image, then replay the same extraction at three thresholds."""
    try:
        from ktp_extractor.evaluation.validation_evaluator import evaluate_validation_directory
        summary = evaluate_validation_directory(input, ground_truth, output,
                    ExtractionConfig.load(config) if input_format == "images" else ExtractionConfig(),
                    ValidationRules.load(config), limit, overwrite, input_format,
                    reference(reference_date), {"Relaxed": relaxed_min, "Balanced": balanced_min, "Strict": strict_min})
        console.print_json(json.dumps({"reports_generated": True, "documents": summary["total_documents"],
                                      "threshold_profiles": [r["profile"] for r in summary["profiles"]]}))
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("VALIDATION_EVALUATION_ERROR")
        raise typer.Exit(1)


if __name__ == "__main__":
    os.umask(0o077)
    app()
