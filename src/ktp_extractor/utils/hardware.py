import importlib.util
import importlib.metadata
import platform
import shutil
import subprocess
from pathlib import Path
import psutil
from ktp_extractor.config import OCRConfig, model_available


def sysctl(name: str) -> str | None:
    try:
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", name], stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def detect(model_root: Path = Path("models"), legacy: bool = False) -> dict:
    translated = sysctl("sysctl.proc_translated") == "1" if platform.system() == "Darwin" else False
    native = platform.system() == "Darwin" and platform.machine() == "arm64" and not translated
    packages = {}
    for name in ["paddlepaddle", "paddleocr", "pyobjc-framework-Vision", "pyobjc-framework-Quartz", "numpy", "Pillow", "opencv-contrib-python", "psutil", "RapidFuzz", "typer", "rich", "pytest"]:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    languages, vision_error = {}, None
    try:
        from ktp_extractor.engines.apple_vision_engine import AppleVisionEngine
        for profile in (["fast", "accurate"] if legacy else ["accurate"]):
            engine = AppleVisionEngine(OCRConfig(profile=profile, language=None, strict_language=False, language_correction=False) if legacy else OCRConfig())
            engine.initialize()
            languages[profile] = engine.get_engine_info()
    except Exception:
        vision_error = "unavailable_or_incompatible"
    cpu_model = sysctl("machdep.cpu.brand_string") or platform.processor()
    logical_cores = psutil.cpu_count() or int(sysctl("hw.logicalcpu") or 0) or None
    warnings = [] if native else ["Python is not native macOS ARM64; do not use Rosetta"]
    if logical_cores is None or cpu_model in {"arm", "", "i386"}:
        warnings.append("Some hardware information is unavailable under current OS permissions")
    return {"os": platform.system(), "macos_version": platform.mac_ver()[0],
            "architecture": platform.machine(), "cpu_model": cpu_model,
            "physical_cores": psutil.cpu_count(logical=False), "logical_cores": logical_cores,
            "total_ram_bytes": psutil.virtual_memory().total, "available_ram_bytes": psutil.virtual_memory().available,
            "available_disk_bytes": shutil.disk_usage(Path.cwd()).free, "python": platform.python_version(),
            "native_arm64": native, "rosetta": translated,
            "warnings": warnings,
            "dependencies": packages,
            "paddlepaddle_available": importlib.util.find_spec("paddle") is not None,
            "paddleocr_available": importlib.util.find_spec("paddleocr") is not None,
            "apple_vision_available": bool(languages), "vision_languages": languages, "vision_error": vision_error,
            "required_language_available": "id-ID" in languages.get("accurate", {}).get("supported_languages", []),
            "runtime_engine": "apple-vision", "runtime_profile": "accurate", "runtime_language": "id-ID",
            "additional_models_required": False,
            "models": ({n: model_available(model_root/n)
                       for n in set(OCRConfig("mobile").required_models()+OCRConfig("server").required_models())} if legacy else {})}
