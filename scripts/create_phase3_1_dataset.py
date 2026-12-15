"""Author synthetic footer layout and duplicate filenames; no operator dataset is read."""
import copy
import json
import os
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont


def fixture():
    source=json.loads(Path('tests/fixtures/complete_ktp.json').read_text())
    source['image_size']=[1600,900]
    for text,x,y,width in [('JAKARTA UTARA',1150,720,390),('02-10-2015',1150,765,300)]:
        source['lines'].append({'text':text,'confidence':.96,
            'bounding_box':[[x,y],[x+width,y],[x+width,y+25],[x,y+25]]})
    return source


def main():
    os.umask(0o077)
    root=Path('data/synthetic/phase3_1');root.mkdir(parents=True,exist_ok=True,mode=0o700)
    root.chmod(0o700)
    source=fixture()
    image=Image.new('RGB',(1600,900),(212,235,245));draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',25)
    for line in source['lines']:draw.text(tuple(line['bounding_box'][0]),line['text'],font=font,fill='black')
    invoice=Image.new('RGB',(1600,900),'white');writer=ImageDraw.Draw(invoice)
    writer.text((60,50),'INVOICE PENJUALAN FIKTIF',font=font,fill='black')
    writer.text((60,110),'Nama : NAMA FIKTIF',font=font,fill='black')
    for index in range(98):
        path=root/f'{index:03d} KTP fiktif é_日本.png'
        if index%10==9:path.write_bytes(b'SYNTHETIC CORRUPT IMAGE')
        else:(invoice if index%10==8 else image).save(path)
        path.chmod(0o600)
    for sub in ('folder_a','folder_b'):
        directory=root/sub;directory.mkdir(exist_ok=True,mode=0o700)
        image.save(directory/'nama sama 日本.png');(directory/'nama sama 日本.png').chmod(0o600)
    (root/'unsupported.txt').write_text('Synthetic unsupported extension')
    # Manual source layout fixture, never generated from OCR recognition.
    Path('tests/fixtures/issued_ktp.json').write_text(json.dumps(source,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Created 100 fictional files: 82 KTP, 9 invoice, 9 corrupt; no customer data used.')

if __name__=='__main__':main()
