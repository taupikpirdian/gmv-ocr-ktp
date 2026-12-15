"""Explicit online provisioning only. Never reads sample images."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.request

BASE = "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0"
BASE_MODELS = ["PP-OCRv5_mobile_det", "PP-OCRv5_server_det", "latin_PP-OCRv5_mobile_rec"]
OPTIONAL_MODELS = ["PP-LCNet_x1_0_doc_ori", "UVDoc", "PP-LCNet_x1_0_textline_ori"]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--optional", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    args.models.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.models.chmod(0o700)
    for name in BASE_MODELS + (OPTIONAL_MODELS if args.optional else []):
        target = args.models/name
        if (target/"inference.yml").is_file():
            print(name+": already provisioned")
            continue
        url = f"{BASE}/{name}_infer.tar"
        with tempfile.TemporaryDirectory(dir=args.models) as temporary:
            temporary = Path(temporary)
            archive = temporary/"model.tar"
            print("Downloading "+name, flush=True)
            with urllib.request.urlopen(url, timeout=120) as response, archive.open("wb") as output:
                shutil.copyfileobj(response, output)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            extracted = temporary/"unpacked"
            with tarfile.open(archive) as bundle:
                # Python 3.11.15 data filter rejects traversal, devices and escaping links.
                bundle.extractall(extracted, filter="data")
            configs = list(extracted.rglob("inference.yml"))
            if len(configs) != 1:
                raise RuntimeError("Unexpected model archive layout")
            shutil.move(str(configs[0].parent), target)
            (target/"provisioning.json").write_text(json.dumps({"url": url, "sha256": digest}))
    print("Models ready; OCR commands use explicit local directories.")

if __name__ == "__main__":
    main()
