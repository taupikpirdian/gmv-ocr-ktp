"""Create eight fictional OCR fixtures; no real ID cards or customer data."""
import json
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance


def main():
    os.umask(0o077)
    root = Path("data/synthetic")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 36)
    texts = ["NIK: 0000000000000000", "NAMA: NAMA FIKTIF", "TEMPAT/TGL LAHIR: BANDUNG, 01-01-1995",
             "ALAMAT: JALAN FIKTIF NOMOR NOL", "PEKERJAAN: WIRASWASTA"]
    original = Image.new("RGB", (1200, 420), (210, 235, 245))
    draw = ImageDraw.Draw(original)
    for i, text in enumerate(texts):
        draw.text((40, 35+i*70), text, fill="black", font=font)
    glare=original.copy()
    ImageDraw.Draw(glare).ellipse((550,20,1000,400),fill="white")
    background=Image.new("RGB",(1500,650),(70,80,90));background.paste(original,(150,115))
    variants = [original, original.filter(ImageFilter.GaussianBlur(1.5)),
                ImageEnhance.Brightness(original).enhance(.4), glare,
                original.rotate(6,expand=True,fillcolor="white"), original.resize((600,210)),
                ImageEnhance.Contrast(original).enhance(.3), background]
    labels=[]
    for i,image in enumerate(variants,1):
        filename=f"synthetic_{i:03d}.png"
        image.save(root/filename)
        labels.append({"image_id": f"synthetic_{i:03d}", "filename": filename,
                       "fields": {"nik":"0000000000000000", "nama":"NAMA FIKTIF", "tempat_lahir":"BANDUNG",
                                  "tanggal_lahir":"1995-01-01", "alamat":"JALAN FIKTIF NOMOR NOL", "pekerjaan":"WIRASWASTA"},
                       "transcription": " ".join(texts), "provenance": "fictional source text, not OCR output"})
    # Ground truth is the known source text, not a transcription derived from OCR.
    (root/"labels.json").write_text(json.dumps(labels,indent=2))
    print("Created 8 fictional fixtures. These do not represent real KTP accuracy.")

if __name__ == "__main__": main()
