"""Local scan date/time and source folder name; retain separate repeated runs."""
from datetime import datetime
from pathlib import Path
import re


def create_run_directory(output: Path, input_path: Path, timestamp: datetime | None = None) -> Path:
    timestamp = timestamp or datetime.now().astimezone()
    folder = re.sub(r'[^\w.-]+', '_', input_path.resolve().name).strip('._')[:80] or 'input'
    name = 'run_' + timestamp.strftime('%Y%m%d_%H%M') + '_' + folder
    suffix = 1
    while True:
        directory = output / (name if suffix == 1 else f'{name}_{suffix}')
        try:
            directory.mkdir(mode=0o700)
            return directory
        except FileExistsError:
            suffix += 1
