import csv
from datetime import datetime
import json
from pathlib import Path
import stat

import pytest
from typer.testing import CliRunner

from ktp_extractor.batch.run_directory import create_run_directory
from ktp_extractor.cli import app
from ktp_extractor.exporters.failure_images import copy_failure_images
from ktp_extractor.exporters.failure_images import compress_failure_images
from PIL import Image


def fixture(tmp_path):
    root = tmp_path / 'input';root.mkdir()
    run = tmp_path / 'run';run.mkdir()
    rows = [
        ('a/same.jpg', 'failed.json'), ('b/same.jpg', 'failed.json'),
        ('invoice.png', 'failed.json'), ('ready.jpg', 'results.json'),
        ('review.jpg', 'results.json'), ('cancelled.jpg', ''),
    ]
    for relative, _ in rows:
        path = root / relative;path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('FICTIONAL ' + relative).encode())
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream);writer.writerow(['relative_path', 'output_file']);writer.writerows(rows)
    return root, run


def test_copy_preserves_originals_nested_duplicates_and_permissions(tmp_path):
    root, run = fixture(tmp_path)
    original = {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in root.rglob('*') if p.is_file()}
    assert copy_failure_images(run, root) == 3
    assert copy_failure_images(run, root) == 3  # safe to repeat without overwriting
    destination = run / 'failure-images'
    files = [p for p in destination.rglob('*') if p.is_file()]
    assert len(files) == 3
    for copied in files:
        source = root / copied.relative_to(destination / 'batch-001')
        assert copied.read_bytes() == source.read_bytes() and not copied.samefile(source)
        assert stat.S_IMODE(copied.stat().st_mode) == 0o600
    for folder in [destination, *[p for p in destination.rglob('*') if p.is_dir()]]:
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert original == {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in original}


def test_never_overwrites_different_copy(tmp_path):
    root, run = fixture(tmp_path);copy_failure_images(run, root)
    copied = run / 'failure-images/batch-001/a/same.jpg';copied.write_bytes(b'EXISTING')
    with pytest.raises(FileExistsError):copy_failure_images(run, root)
    assert copied.read_bytes() == b'EXISTING'


def test_compresses_existing_original_copies_and_is_repeatable(tmp_path):
    root, run = fixture(tmp_path)
    image = Image.effect_noise((2200, 1800), 60).convert('RGB')
    source = root/'a/same.jpg';image.save(source, quality=98);image.close()
    before = source.read_bytes();mtime = source.stat().st_mtime_ns
    target = run/'failure-images/batch-001/a/same.jpg'
    target.parent.mkdir(parents=True);target.write_bytes(before)
    stats = compress_failure_images(run, root)
    assert stats['images_copied'] == 3 and stats['compressed'] == 1 and stats['unreadable'] == 2
    assert len(target.read_bytes()) < len(before)
    with Image.open(target) as compressed:
        compressed.load();assert max(compressed.size) == 1600
    assert source.read_bytes() == before and source.stat().st_mtime_ns == mtime
    assert stats == compress_failure_images(run, root)
    assert (run/'failure_images.csv').is_file()


def test_rejects_destination_linked_to_original(tmp_path):
    import os
    root, run = fixture(tmp_path)
    target = run/'failure-images/batch-001/a/same.jpg';target.parent.mkdir(parents=True)
    os.link(root/'a/same.jpg', target)
    with pytest.raises(ValueError, match='FAILURE_COPY_IS_SOURCE'):
        compress_failure_images(run, root)


@pytest.mark.parametrize('relative', ['../outside.jpg', '/outside.jpg', 'link.jpg'])
def test_rejects_unsafe_paths(tmp_path, relative):
    root, run = fixture(tmp_path)
    outside = tmp_path / 'outside.jpg';outside.write_bytes(b'FICTIONAL')
    (root / 'link.jpg').symlink_to(outside)
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream);writer.writerow(['relative_path', 'output_file'])
        writer.writerow([relative, 'failed.json'])
    with pytest.raises(ValueError):copy_failure_images(run, root)
    assert not [p for p in (run / 'failure-images').rglob('*') if p.is_file()]


def test_copy_cli_with_renamed_input_folder(tmp_path):
    root, run = fixture(tmp_path)
    (run / 'summary.json').write_text(json.dumps({'input_path': str(tmp_path / 'old-input')}))
    result = CliRunner().invoke(app, ['copy-failure-images', '--run', str(run), '--input', str(root)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)['images_copied'] == 3


def test_run_directory_naming_and_collision(tmp_path):
    source = tmp_path / 'KTP 2018';source.mkdir()
    timestamp = datetime(2026, 12, 16, 10, 5)
    first = create_run_directory(tmp_path, source, timestamp)
    second = create_run_directory(tmp_path, source, timestamp)
    assert first.name == 'run_20261216_1005_KTP_2018'
    assert second.name == 'run_20261216_1005_KTP_2018_2'
    assert first.is_dir() and second.is_dir()
    assert stat.S_IMODE(first.stat().st_mode) == 0o700
