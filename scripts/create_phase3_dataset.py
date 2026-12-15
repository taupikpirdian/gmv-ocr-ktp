"""Copy only the project's fictional images; never searches operator samples."""
from pathlib import Path
import shutil


def create(count=1000):
    source=Path('data/synthetic/phase1')
    images=sorted(source.glob('document_*.png'))
    if len(images)!=8:raise ValueError('GENERATE_PHASE1_SYNTHETIC_DATA_FIRST')
    destination=Path('data/synthetic/phase3');destination.mkdir(parents=True,exist_ok=True,mode=0o700)
    destination.chmod(0o700)
    for index in range(count):
        target=destination/f'document_{index+1:05d}.png'
        if not target.exists():shutil.copyfile(images[index%len(images)],target);target.chmod(0o600)
    return destination

if __name__=='__main__':create()
