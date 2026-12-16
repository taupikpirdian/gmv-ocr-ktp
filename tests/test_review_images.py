import csv
from io import BytesIO
import json
import stat

from PIL import Image
import pytest
from typer.testing import CliRunner

from ktp_extractor.cli import app
from ktp_extractor.exporters.review_images import compress_image, copy_review_images, copy_success_images


def photo(suffix='.jpg'):
    image = Image.effect_noise((2200, 1800), 60).convert('RGB')
    output = BytesIO()
    image.save(output, format='PNG' if suffix == '.png' else 'JPEG', quality=98)
    image.close()
    return output.getvalue()


def fixture(tmp_path):
    root = tmp_path / 'input';root.mkdir()
    run = tmp_path / 'run';run.mkdir()
    rows = [
        ('a/same.jpg', 'results.json', 'NEEDS_REVIEW', True),
        ('b/same.jpg', 'results.json', 'READY', True),  # mapper suppressed a field
        ('ready.jpg', 'results.json', 'READY', False),
        ('failed.jpg', 'failed.json', 'FAILED', True),
        ('cancelled.jpg', '', '', False),
    ]
    original = photo()
    for path, *_ in rows:
        target = root / path;target.parent.mkdir(parents=True, exist_ok=True);target.write_bytes(original)
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['relative_path', 'output_file', 'validation_status', 'requires_review'])
        writer.writerows(rows)
    return root, run


@pytest.mark.parametrize('suffix', ['.jpg', '.png'])
def test_compression_reduces_size_keeps_format_and_readable_dimensions(suffix):
    original = photo(suffix)
    compressed, status = compress_image(original, suffix)
    assert status == 'COMPRESSED' and len(compressed) < len(original)
    with Image.open(BytesIO(compressed)) as image:
        image.load()
        assert max(image.size) == 1600
        assert image.format == ('PNG' if suffix == '.png' else 'JPEG')


def test_already_small_does_not_get_larger():
    output = BytesIO();Image.new('RGB', (1, 1)).save(output, format='JPEG', optimize=True)
    original = output.getvalue()
    assert compress_image(original, '.jpg') == (original, 'ALREADY_SMALL')
    assert compress_image(b'fictional invalid image', '.jpg') == (b'fictional invalid image', 'UNREADABLE')


def test_copy_review_only_preserves_sources_paths_and_permissions(tmp_path):
    root, run = fixture(tmp_path)
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in root.rglob('*.jpg')}
    stats = copy_review_images(run, root)
    assert stats['images_copied'] == stats['compressed'] == 2
    assert stats['stored_bytes'] < stats['original_bytes'] and stats['bytes_saved'] > 0
    assert stats == copy_review_images(run, root)
    files = list((run / 'review-images').rglob('*.jpg'))
    assert len(files) == 2
    for path in files:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        with Image.open(path) as image:image.verify()
    assert stat.S_IMODE((run / 'review-images').stat().st_mode) == 0o700
    with (run / 'review_images.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert {r['relative_path'] for r in rows} == {'a/same.jpg', 'b/same.jpg'}
    assert all(r['compression_status'] == 'COMPRESSED' for r in rows)
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in before}


def test_existing_different_copy_is_not_overwritten(tmp_path):
    root, run = fixture(tmp_path);copy_review_images(run, root)
    target = run / 'review-images/batch-001/a/same.jpg';target.write_bytes(b'EXISTING')
    with pytest.raises(FileExistsError):copy_review_images(run, root)
    assert target.read_bytes() == b'EXISTING'


def test_success_only_excludes_mapper_review_and_preserves_source(tmp_path):
    root, run = fixture(tmp_path)
    source = root/'ready.jpg';original = source.read_bytes();mtime = source.stat().st_mtime_ns
    stats = copy_success_images(run, root)
    assert stats['images_copied'] == stats['compressed'] == 1
    assert stats == copy_success_images(run, root)
    target = run/'success-images/ready.jpg'
    assert len(target.read_bytes()) < len(original)
    assert source.read_bytes() == original and source.stat().st_mtime_ns == mtime
    assert list((run/'success-images').rglob('*.jpg')) == [target]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    with (run/'success_images.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1 and rows[0]['success_image'] == 'success-images/ready.jpg'
    with Image.open(target) as image:
        image.load();assert max(image.size) <= 1600


def test_success_cli_from_saved_run(tmp_path):
    root, run = fixture(tmp_path)
    (run/'summary.json').write_text(json.dumps({'input_path':str(root)}))
    result = CliRunner().invoke(app, ['copy-success-images', '--run', str(run)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)['images_copied'] == 1


@pytest.mark.parametrize('relative', ['../outside.jpg', '/outside.jpg', 'link.jpg'])
def test_rejects_unsafe_paths(tmp_path, relative):
    root, run = fixture(tmp_path)
    outside = tmp_path / 'outside.jpg';outside.write_bytes(photo())
    (root / 'link.jpg').symlink_to(outside)
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['relative_path', 'output_file', 'validation_status', 'requires_review'])
        writer.writerow([relative, 'results.json', 'NEEDS_REVIEW', True])
    with pytest.raises(ValueError):copy_review_images(run, root)


def test_cli_with_input_override_and_unreadable_copy(tmp_path):
    root, run = fixture(tmp_path)
    (root / 'a/same.jpg').write_bytes(b'fictional invalid image')
    result = CliRunner().invoke(app, ['copy-review-images', '--run', str(run), '--input', str(root)])
    assert result.exit_code == 0
    stats = json.loads(result.stdout)
    assert stats['images_copied'] == 2 and stats['unreadable'] == 1
    assert (run / 'review-images/batch-001/a/same.jpg').read_bytes() == b'fictional invalid image'
