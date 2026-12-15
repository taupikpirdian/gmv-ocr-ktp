"""Render fictional e-KTP layouts and known source labels, never OCR-derived labels."""
import copy
import json
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

# Source-of-truth values are authored independently of either OCR or parser output.
FIELDS = {"nik":"0000000000000000", "nama_lengkap":"Dr. NAMA FIKTIF, S.H.",
          "tempat_lahir":"BANDUNG", "tanggal_lahir":"1995-01-01", "jenis_kelamin":"LAKI-LAKI",
          "golongan_darah":"O", "alamat":"JL. CONTOH NO. 10 BLOK A", "rt":"001", "rw":"005",
          "kelurahan_desa":"CONTOH", "kecamatan":"CONTOH", "kabupaten_kota":"KOTA BANDUNG",
          "provinsi":"JAWA BARAT", "agama":"ISLAM", "status_perkawinan":"BELUM KAWIN",
          "pekerjaan":"WIRASWASTA", "kewarganegaraan":"WNI", "berlaku_hingga":"SEUMUR HIDUP"}


def render(fixture: dict, split: bool = False, lower: bool = False):
    image = Image.new("RGB", (1280,720), (212,235,245))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 25)
    for line in fixture["lines"]:
        x,y = line["bounding_box"][0]
        text = line["text"].lower() if lower else line["text"]
        if split and ":" in text and not text.startswith("Jenis"):
            label,value = text.split(":",1)
            draw.text((x,y),label+" :",fill="black",font=font)
            draw.text((360,y),value.strip(),fill="black",font=font)
        else:
            draw.text((x,y),text,fill="black",font=font)
    return image


def main():
    os.umask(0o077)
    root = Path("data/synthetic/phase1")
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    fixture = json.loads(Path("tests/fixtures/complete_ktp.json").read_text())
    original = render(fixture)
    invoice = Image.new("RGB",(1280,720),"white")
    draw=ImageDraw.Draw(invoice)
    font=ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc",32)
    invoice_text=["INVOICE PENJUALAN FIKTIF", "NIK: 0000000000000000", "Nama: NAMA FIKTIF", "Alamat: JALAN FIKTIF"]
    for i,text in enumerate(invoice_text):draw.text((40,40+i*65),text,font=font,fill="black")
    variants=[original,render(fixture,split=True),render(fixture,lower=True),
              original.rotate(3,expand=True,fillcolor="white"),original.filter(ImageFilter.GaussianBlur(.6)),
              ImageEnhance.Brightness(original).enhance(.55),original.resize((960,540)),invoice]
    labels=[]
    for index,image in enumerate(variants,1):
        filename=f"document_{index:03d}.png"
        image.save(root/filename)
        expected=copy.deepcopy(FIELDS)
        if index==3:
            expected={k: v.lower() if isinstance(v,str) and k not in {"jenis_kelamin"} else v for k,v in expected.items()}
        if index==8:expected={k:None for k in FIELDS}
        labels.append({"filename":filename,"image_id":f"synthetic_{index:03d}",
                       "document_type":"non_ktp" if index==8 else "ktp", "fields":expected,
                       "transcription":"\n".join(invoice_text if index==8 else [line["text"] for line in fixture["lines"]]),
                       "provenance":"Fictional authored source text, not OCR or parser output"})
    (root/"labels.json").write_text(json.dumps(labels,indent=2)+"\n")
    print("Created 8 fictional Phase 1 fixtures; no customer data used.")

if __name__ == "__main__":main()
