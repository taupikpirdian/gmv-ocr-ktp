"""Private, atomic output. Values and filenames are never included in errors."""
import json
import os
from pathlib import Path
import re
import tempfile


def validate_output_name(path: Path, data: dict | None = None) -> None:
    if path.suffix.lower() != ".json":
        raise ValueError("structured_output_requires_json_extension")
    if re.search(r"[0-9]{16}", path.name):
        raise ValueError("unsafe_output_name")
    if data:
        for key in ("nik", "nama_lengkap"):
            value = data.get(key)
            if value and len(str(value)) >= 4 and str(value).casefold() in path.stem.casefold():
                raise ValueError("unsafe_output_name")


def write_private(path: Path, text: str, overwrite: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    if path.is_symlink():
        raise FileExistsError("output_exists")
    if not overwrite:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
    else:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                os.fchmod(stream.fileno(), 0o600)
                stream.write(text)
            os.replace(temporary, path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()


def write_structured(path: Path, result, overwrite: bool = False) -> None:
    data = result.to_dict()
    validate_output_name(path, data["data"])
    write_private(path, json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+"\n", overwrite)
