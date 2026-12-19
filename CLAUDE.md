# Panduan agent: tracing dan perbaikan parser OCR

Dokumen ini memberi konteks kerja bagi AI agent yang memperbaiki hasil scan pada repositori ini. Targetnya adalah meningkatkan ketepatan dan kelengkapan nilai yang benar-benar terbaca, sekaligus mempertahankan review ketika buktinya tidak cukup. Meningkatkan jumlah `READY` saja bukan ukuran keberhasilan.

## 1. Mulai dari konteks proyek

- Baca `README.md`, `docs/KTP_PARSER.md`, dan `docs/DATA_VALIDATION.md` untuk perilaku yang berlaku. Untuk ekspor, baca `docs/PHASE_3_1_REPORT.md` dan `docs/gmv_output.schema.json`.
- Periksa `rtk git status --short` dan diff sebelum mengedit. Pertahankan perubahan pengguna atau agent sebelumnya; jangan reset perubahan yang tidak terkait.
- Semua perintah shell harus diawali `rtk`, mengikuti instruksi RTK pengguna. Gunakan `rtk proxy` jika perlu menjalankan tool tanpa penyaringan output.
- Lingkungan lokal yang digunakan adalah `.venv-vision`, Python 3.11, macOS, dan Apple Vision. Parser dan sebagian besar tes dapat berjalan tanpa OCR native.
- Runtime aktif memakai Apple Vision Accurate, bahasa `id-ID`, secara offline. Source Paddle/legacy bukan fallback runtime. Jangan mengganti engine atau menambahkan layanan OCR eksternal untuk menyelesaikan bug parser.
- Baca kode saat ini sebelum mengandalkan catatan historis di dokumen ini. Jumlah tes dan detail implementasi dapat berubah.

## 2. Peta alur dan lokasi kode

Semua path modul di bawah relatif terhadap `src/ktp_extractor/`.

| Tahap | Lokasi | Yang perlu diperiksa |
| --- | --- | --- |
| Konfigurasi | `config.py`, `validators/validation_rules.py` | Field aktif/prioritas, koreksi bahasa, preprocessing, aturan review |
| Orkestrasi | `pipeline.py` | Load, preprocess, OCR, parse, recovery terbatas, validasi |
| Gambar | `processors/image_processor.py`, `processors/geometry_normalizer.py` | EXIF, rotasi, deskew, perspective, ukuran dan kontras |
| OCR native | `engines/apple_vision_engine.py` | Inisialisasi Vision, hasil teks, confidence, empat sudut box |
| Kontrak OCR | `models/ocr_result.py` | `OCRLine`, `OCRResult`, ruang koordinat |
| Rekonstruksi spasial | `parsers/spatial_parser.py` | `reconstruct`, `Fragment`, `TextRow`, batas kelanjutan baris |
| Pemilihan dokumen | `parsers/card_selection.py` | Pemisahan area dan pemilihan satu dokumen dari gambar berisi beberapa kartu |
| Parser utama | `parsers/ktp_parser.py` | Pemilihan parser, normalisasi, konflik kandidat, provenance |
| KTP | `parsers/field_labels.py`, `field_extractor.py`, `ktp_identity.py`, `issuance.py` | Label, nilai pecahan, recovery identitas, penerbitan |
| SIM | `parsers/sim_parser.py`, `sim_fragments.py` | Layout SIM dan penggabungan fragmen |
| Paspor | `parsers/passport_parser.py`, `passport_mrz.py`, `passport_dates.py` | Kolom, label multibahasa, MRZ, tanggal |
| Dokumen lain | `parsers/other_identity_parser.py`, `npwp_parser.py`, `business_card_parser.py` | KITAS/e-KITAP, NPWP, kartu nama |
| Recovery OCR | `processors/ktp_number_recovery.py`, `sim_number_recovery.py`, `sim_name_recovery.py` | Crop/observasi ulang yang dipanggil pipeline |
| Validasi | `validators/ktp_validator.py`, `field_validator.py`, `review_classifier.py` | Format, ambiguitas, field wajib, alasan review |
| Ekspor | `exporters/mapper.py`, `json_array.py`, `excel.py` | Field disembunyikan, status akhir dan schema bisnis |
| Batch | `batch/worker.py`, `processor.py`, `result_writer.py` | Config worker, status job, technical results dan ringkasan |

Urutan tracing: gambar asli → gambar preprocessing → `OCRResult.lines` → `TextRow.fragments` → `Candidate` → `ExtractionResult` → `ValidationResult` → output bisnis.

`KTPParser.parse(ocr)` tidak menjalankan OCR. Recovery gambar berada di pipeline; replay parser saja tidak mereproduksi seluruh perilaku recovery OCR.

## 3. Invarian yang harus dipertahankan

- `READY` berarti pemeriksaan otomatis atas field prioritas lolos. Ini bukan autentikasi identitas, verifikasi manusia, atau jaminan dokumen masih berlaku.
- Jenis dokumen menentukan identitas utama. KTP memakai NIK dan nama; SIM memakai `no_sim` dan nama. Paspor/KITAS/e-KITAP/NPWP menyimpan nomor dokumen pada field internal `nik`. Kartu nama memiliki aturan prioritas sendiri. Ikuti `document_priority_fields` dan konfigurasi aktif.
- Jangan memaksa nomor paspor atau NIORA menjadi NIK 16 digit. Gunakan `valid_identifier` sesuai jenis dokumen.
- Jangan membuat atau menebak digit dari tanggal lahir, wilayah, panjang nomor yang diharapkan, atau identitas yang dilihat agent pada gambar.
- Jangan mengganti karakter OCR secara global, misalnya semua `O` menjadi `0`. Jalur pemilihan nilai dari observasi independen harus memiliki bukti dan batas yang jelas.
- Kandidat yang bertentangan tetap memerlukan review. Jangan memilih kandidat pertama, paling panjang, atau confidence tertinggi tanpa aturan pembuktian yang sesuai.
- Jangan menaikkan confidence, menurunkan threshold, menghapus warning, atau memaksa status hanya agar contoh pengguna menjadi `READY`.
- Pertahankan raw evidence, kandidat, `field_sources`, `field_confidence`, dan `field_matching_quality`. Default pengguna dicatat terpisah dalam `field_fallbacks`, bukan diklaim sebagai OCR.
- Jangan mencampur field dari dua kartu, kolom berbeda, teks foto, watermark, atau footer.
- Gunakan data fiktif atau specimen publik untuk fixture. Jangan commit gambar, raw OCR, nama, nomor identitas, atau filename pribadi dari contoh pengguna.

## 4. Alur investigasi satu kasus gagal

### A. Pastikan kegagalan dapat direproduksi

1. Identifikasi gambar input dan config yang benar-benar dipakai, bukan gambar hasil kompresi ekspor jika sumber aslinya tersedia.
2. Catat commit/diff, `enabled_fields`, `priority_fields`, preprocessing, dan tanggal referensi/pemrosesan yang relevan.
3. Jalankan satu gambar sebelum batch. Jangan langsung memproses ulang seluruh dataset.
4. Bandingkan hasil kode saat ini dengan laporan pengguna. Output lama mungkin dibuat sebelum perbaikan terakhir.

```sh
rtk proxy .venv-vision/bin/python -m ktp_extractor.cli doctor
rtk proxy .venv-vision/bin/python -m ktp_extractor.cli extract --image /path/to/sample.jpg
```

CLI `extract` menampilkan ringkasan aman. Untuk meniru konfigurasi pengguna, tambahkan `--config /path/to/config.json`. Penyimpanan hasil terstruktur memakai `--output` dan nama anonim yang diterima validator nama file; data terstruktur dapat memuat identitas. Jangan menimpa hasil lama tanpa kebutuhan yang jelas.

Jika Vision gagal di sandbox, periksa `doctor` dan tahap gagal sebelum menyimpulkan parser rusak. Bila lingkungan mensyaratkan izin menjalankan OCR native di luar sandbox, gunakan mekanisme approval lingkungan; jangan mengakalinya atau menonaktifkan offline guard.

### B. Temukan batas pertama yang salah

| Temuan | Arah investigasi |
| --- | --- |
| `IMAGE_READ_ERROR` | Path, format JPEG/PNG, file rusak, pembacaan sementara |
| `OCR_ERROR` / `EMPTY_OCR_RESULT` | Native Vision, bahasa, sandbox, gambar preprocessing |
| OCR tidak memuat teks yang terlihat | Kualitas gambar atau observasi OCR; regex parser tidak dapat menciptakan teks |
| OCR memuat nilai tetapi baris/kolom salah | Rekonstruksi spasial, sudut box, association label/nilai |
| OCR dan posisi benar tetapi kandidat kosong | Alias label, separator, boundary, aturan layout khusus |
| `field_candidates` memuat beberapa nilai | Kandidat salah kolom, duplikasi format, atau konflik asli |
| Nilai parser ada tetapi validator menahan | Format, field aktif/prioritas, confidence policy, ambiguitas |
| Validasi lolos tetapi ekspor kosong/review | Mapper, `field_omissions`, metadata invalid/ambiguous, suppression field prioritas |
| Single image lolos tetapi batch gagal | Config/field aktif worker, input berbeda, hasil lama, pemetaan ekspor |

Periksa `review_reasons` dan issue per field; jangan hanya melihat `extraction.status`. Status parser `partial` dapat menghasilkan `READY` jika field opsional kosong dan field prioritas sudah valid.

### C. Inspeksi bukti secara lokal

`ExtractionResult` bukan raw `OCRResult`. Untuk menangkap observasi pada input yang sama, gunakan wrapper sementara di luar source produksi. Contoh isi `/private/tmp/trace_parser.py`:

```python
from pathlib import Path
import sys

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.parsers.spatial_parser import reconstruct
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules


class CaptureEngine:
    def __init__(self, engine):
        self.engine = engine
        self.observations = []

    def initialize(self):
        return self.engine.initialize()

    def infer(self, image, image_id):
        result = self.engine.infer(image, image_id)
        self.observations.append(result)
        return result


config_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
pipeline = ExtractionPipeline(ExtractionConfig.load(config_path))
capture = CaptureEngine(pipeline.engine)
pipeline.engine = capture
extraction = pipeline.extract(Path(sys.argv[1]))
validation = KTPValidator(ValidationRules.load(config_path)).validate(extraction)

print(validation.safe_summary())
print("warnings", [(w.code, w.field) for w in extraction.warnings])
print("sources", extraction.field_sources)
print("confidence", extraction.field_confidence)
print("matching", extraction.field_matching_quality)
print("candidate_counts", {k: len(v) for k, v in extraction.field_candidates.items()})
print("timing", extraction.timing)

for pass_index, ocr in enumerate(capture.observations):
    rows, fallback = reconstruct(ocr.lines)
    print("pass", pass_index, "lines", len(ocr.lines), "box_fallback", fallback)
    for row_index, row in enumerate(rows):
        print("row", row_index, "box", row.box,
              "sources", [f.source for f in row.fragments])
```

```sh
rtk proxy .venv-vision/bin/python /private/tmp/trace_parser.py /path/to/sample.jpg
```

Tambahkan path config sebagai argumen kedua bila diperlukan. Script ini tidak menyimpan gambar/raw OCR dan tidak mencetak nilai identitas. Untuk investigasi isi teks, inspeksi `ocr.lines[i].text`, `row.text`, dan `fragment.text` hanya di lingkungan lokal yang memang memerlukan data tersebut; jangan menambahkan raw dump ke log produksi atau laporan agent.

`observations[0]` adalah observasi awal; pemanggilan berikutnya dapat berupa crop recovery. Jangan mencocokkan indeks baris crop langsung dengan `field_sources` hasil akhir. Recovery dapat menambahkan observasi ke OCR awal dan mentransformasikan box kembali; periksa implementasi recovery yang berjalan.

### D. Replay tanpa OCR bila observasi sudah tersedia

```sh
rtk proxy .venv-vision/bin/python -m ktp_extractor.cli parse --input /path/to/anonymous_ocr.json
rtk proxy .venv-vision/bin/python -m ktp_extractor.cli validate --input /path/to/anonymous_extraction.json
```

`parse` menerima schema `OCRResult` dengan `lines`, bukan `results.json` bisnis atau `ExtractionResult`. `validate` menerima extraction terstruktur. Hasil batch bisnis kehilangan sebagian bukti; periksa `technical_results.jsonl` dan writer terkait jika run menyimpan technical results. Jangan menganggap semua run menyimpan raw OCR.

## 5. Cara membaca geometri dan provenance

- `OCRLine.bounding_box` berisi empat titik dalam piksel gambar setelah preprocessing. Sudut Vision dikonversi ke sistem koordinat gambar; jangan membalik sumbu Y lagi.
- `reconstruct` memakai sudut teks untuk association baris. Box `Fragment` dapat berada pada koordinat yang diputar untuk rekonstruksi, sehingga tidak identik dengan box axis-aligned input asli.
- Indeks `Fragment.source` menunjuk observasi pada `ocr.lines` yang diberikan ke parser. Pertahankan indeks ini ketika memisahkan area dokumen; kode pemilihan area mengosongkan observasi lain untuk menjaga indeks.
- `TextRow.text` adalah gabungan fragmen. Jangan menganggap satu row selalu satu field: paspor sering memiliki beberapa kolom pada tinggi yang sama.
- Jika box tidak tersedia, rekonstruksi memakai fallback. Recovery yang membutuhkan geometri harus berhenti dengan aman; jangan membuat koordinat fiktif pada runtime.
- Periksa gap horizontal, keselarasan kiri, tinggi teks relatif, label berikutnya, dan batas gutter sebelum menyambung fragmen.
- `Candidate.sources` menyimpan seluruh bukti, termasuk label; `value_sources` membedakan observasi nilai dari label. Label yang confidence-nya rendah tidak semestinya menurunkan confidence nilai yang terbaca jelas di observasi terpisah.
- Jangan memberi confidence buatan pada strategi regex/spatial. Parser menghitung confidence dari observasi nilai yang benar-benar dipakai.

## 6. Pola perbaikan yang sesuai

### Label hilang, rusak, atau multibahasa

Cari pola dari output OCR aktual. Tambahkan alias terbatas pada parser jenis dokumen terkait. Dukung label dan nilai terpisah serta separator bahasa yang terbukti ada. Hindari pencarian label bebas di dalam nama orang, alamat, atau identifier.

Untuk nilai pada baris berikutnya, batasi jarak relatif terhadap tinggi teks dan berhenti pada label/kolom berikutnya. Uji juga label yang kebetulan merupakan kata awal nama.

### Paspor: pelajaran dari tiga layout yang pernah gagal

- Layout Tiongkok: label nama dapat diikuti noise aksara yang dibaca sebagai angka/simbol sebelum nama Latin. Cari nilai yang plausible dalam batas kolom/jarak; jangan mengambil noise sebagai nama. Contoh pengguna yang diuji sudah `READY` sebelum perbaikan terbaru.
- Layout Sri Lanka: OCR pernah membaca `Surname` sebagai `Sumame`, memakai label `Other Names`, dan membaca nomor paspor tanpa label. Alias nama tersebut sekarang didukung.
- Layout Australia: label nama dapat hilang sementara surname/given names masih terbaca pada dua baris. MRZ dapat terpecah menjadi fragmen nama dan filler pada row yang sama.

Ada dua jalur MRZ yang perlu dibedakan:

1. `recover_unlabelled_passport`: mengisi kandidat yang belum tersedia melalui kecocokan teks cetak independen dengan pasangan MRZ tunggal. Baris nomor lengkap 44 karakter, bentuk field sesuai, kode negara pasangan sama, dan baris nomor muncul setelah header nama. Header nama boleh kehilangan sebagian filler akhir. Nomor harus cocok dengan observasi cetak terpisah setelah compact spasi/case; nama harus cocok lengkap dalam satu observasi atau dua observasi dekat pada kolom sama. Nama gabungan memakai given names lalu surname. Kandidat yang sudah ada tidak ditimpa. Ini pencocokan OCR, bukan pemeriksaan check digit.
2. `corroborate_passport`: memeriksa check digit nomor, lahir, dan expiry pada baris TD3 lengkap. Koreksi pemilihan nomor visual yang berbeda satu/dua karakter confusable membutuhkan kecocokan tanggal cetak dengan tahun empat digit. Nomor pengganti harus benar-benar teramati utuh dalam MRZ. Data opsional/composite digit tidak diverifikasi; abad tidak ditebak.

Jangan menyatukan kedua jalur dengan mengendurkan syarat koreksi karakter. MRZ yang cocok secara struktur saja tidak membuktikan check digit valid atau dokumen autentik. Jangan menambah padding atau mengganti karakter MRZ yang hilang/rusak.

Tanggal paspor diparse oleh `passport_dates.py`; jangan memakai asumsi format tanggal KTP untuk semua paspor. Tanggal kedaluwarsa yang sudah lewat tetap dapat terbaca valid; `READY` tidak menilai izin perjalanan.

### KTP dan SIM: observasi ulang terbatas

- KTP menerima salah baca label `Nama` menjadi `Narna`. Bila label NIK/nama hilang, parser dapat mengambil urutan nilai nomor 16 digit, nama, dan tempat/tanggal lahir yang berdekatan di bawah header provinsi yang terbaca. Label lahir terpotong yang bergabung dengan nilai dipisahkan hanya bila separator dan konteksnya jelas. Tanggal menjadi bukti posisi untuk recovery ini; bukan syarat wajib jika nama/NIK sudah ditemukan melalui label.
- Nomor pada recovery tersebut tetap harus teramati lengkap; beberapa nomor/nama berbeda dipertahankan sebagai konflik. Box yang tidak tersedia, kolom berbeda, atau label `Nama` tanpa nilai tidak boleh menghasilkan identitas hasil tebakan. Recovery ini tidak menambah OCR pass.
- Periksa guard pemanggilan recovery di `pipeline.py` sebelum menambah OCR pass baru.
- Recovery KTP memakai tanggal lahir untuk menguatkan nomor yang benar-benar terbaca ulang. Tanggal tidak menyuplai digit baru.
- Recovery SIM untuk nomor dan nama memiliki kondisi aktivasi tersendiri. Jangan menjalankan crop berulang tanpa batas pada semua gambar.
- Recovery nomor SIM juga menangani kandidat yang formatnya invalid dan observasi tinggi bertumpuk meski label expiry salah terbaca. Kandidat yang sudah valid atau berkonflik tidak dibaca ulang. Jika label `No. SIM` ikut hilang, satu crop blok di bawah pekerjaan boleh dicoba bila ada observasi angka yang bertumpuk; hasil crop wajib memperlihatkan label nomor sendiri dan satu nomor lengkap yang cocok secara spasial. Angka polos pada crop tanpa label baru tidak cukup. Bukti awal tetap disimpan dan confidence nomor berasal dari observasi nilai baru.
- Jika hasil observasi ulang bertentangan dan tidak memenuhi pembuktian yang ada, simpan konflik untuk review.
- Crop/resize memerlukan transformasi box kembali ke koordinat gambar preprocessing sebelum menambahkan provenance.
- Kegagalan recovery opsional harus mempertahankan hasil awal sesuai kontrak pipeline.

### Paspor Indonesia dengan label sangat pudar

Parser dapat memulihkan nama/nomor tanpa MRZ lengkap pada layout Indonesia yang mempunyai enam observasi cetak pendukung: tipe `P`, kode `IDN`, nomor satu huruf dan tujuh digit di kolom kanan, nama di kolom tengah, `INDONESIA` di bawah nama, lalu tanggal penuh pada kolom yang sama. Association dibatasi koordinat dan jarak. Format/spasi nomor yang teramati dipertahankan; catatan tangan, telepon, NIKIM dan nomor registrasi tidak dijadikan identitas. Kandidat berlabel yang berbeda tidak ditimpa atau dipasangkan dengan nama dari blok lain. Beberapa nomor tetap menjadi konflik. Tanggal menjadi bukti posisi untuk jalur recovery ini, bukan field wajib jika nama/nomor sudah terbaca melalui label. MRZ terpotong tetap disimpan sebagai observasi; karakter yang hilang tidak dilengkapi. Uji regresinya berada di `tests/test_passport_indonesian_layout.py`.

### Preprocessing

Ubah hanya bila bukti menunjukkan teks tidak terbaca oleh OCR. Bandingkan satu perubahan per percobaan dengan config default. `resize` saat ini menggunakan thumbnail: nilai yang terlalu kecil dapat membuang detail teks. Grayscale, sharpen, contrast, atau perspective tidak selalu memperbaiki semua layout.

Simpan gambar sumber tetap utuh. Ukur dampak pada layout lain, jumlah OCR pass, waktu `ocr_ms`, dan total waktu. Perbaikan parser deterministik biasanya tidak membutuhkan OCR tambahan bila nilai sudah ada pada observasi awal.

## 7. Kebijakan validasi dan ekspor

- **Kategori KTP khusus Indonesia**, sesuai koreksi terbaru pengguna. Kartu Singapura (`ktp_sg`), layout Mandarin (`ktp_zh`), dan Hong Kong (`identity_hk`) diekspor sebagai `LAINNYA`. Kode `ktp_sg`/`ktp_zh` tetap dipertahankan sebagai profil internal agar hasil teknis sebelumnya dapat direplay; kode itu bukan kategori ekspor KTP. Identitas asing tidak memperoleh prioritas pemilihan KTP Indonesia pada gambar berisi beberapa dokumen. Driver Licence NSW (`sim_au_nsw`) dan Victoria (`sim_au_vic`) diekspor sebagai `SIM`.
- Driver Licence NSW memakai **Licence No.**, bukan Card Number. Profil NSW dengan judul dan negara bagian yang terbaca menerima nomor 8 digit atau format alfanumerik empat digit diikuti dua huruf kapital, sesuai contoh pengguna. Kartu Singapura memakai `Identity Card No.` alfanumerik dan menyambung nama Latin yang satu kolom; baris transliterasi/noise atau field Race/Sex tidak ikut digabung. Layout Mandarin memakai nama Latin di atas, konteks angka tanggal di tengah, dan ID alfanumerik di kanan bawah. Hong Kong memakai header `Hong Kong Permanent Identity Card`, nama Latin di bawah header, dan nomor kanan bawah berbentuk huruf + enam digit + karakter dalam kurung. Simpan karakter dalam kurung; jangan memakai deretan angka chip atau tanggal sebagai nomor identitas.
- Pengenalan identitas asing memeriksa bukti OCR/layout dan format, bukan keaslian, kewarganegaraan, atau checksum. Default WNI, seumur hidup KTP Indonesia, dan expiry SIM Indonesia tidak diterapkan pada profil asing. Nilai opsional yang tidak terbaca tetap kosong. Validasi NIK kategori KTP Indonesia tetap 16 digit; format alfanumerik hanya diterima pada profil sumber `LAINNYA` yang sesuai.
- SIM Australia juga mencakup `Heavy Vehicle Driver Licence` NSW, termasuk judul yang bercampur noise watermark dan salah baca suffix `Australias`. Judul harus disertai header negara bagian yang dikenali. NSW memakai nomor 8 digit atau empat digit diikuti dua huruf kapital; Victoria memakai 9 digit, termasuk nol di depan. Nama Victoria dapat terdiri dari dua observasi berurutan di kolom yang sama di bawah header. Jangan mengambil alamat, Conditions, Licence Type/Class, Card Number atau angka tanggal pada foto sebagai nama/nomor. `Licence Expiry` dan `Expiry Date` didukung; tanggal kedaluwarsa yang sudah lewat tetap dipertahankan sebagai observasi.
- Periksa `enabled_fields` sebelum menyimpulkan parser gagal: field yang tidak aktif tidak diisi ke hasil akhir.
- Field prioritas yang hilang/invalid/ambigu tetap menahan hasil. Field opsional yang tidak jelas dapat dikosongkan sesuai kebijakan pengguna yang sudah diterapkan.
- WNI, masa berlaku KTP seumur hidup, dan fallback masa berlaku SIM dua tahun kalender adalah kebijakan default yang tercatat, bukan bukti OCR. Jangan menerapkan default KTP/SIM pada paspor atau izin tinggal.
- `reference_date` untuk validasi kelahiran berbeda dari tanggal pemrosesan yang mendasari fallback SIM. Gunakan tanggal deterministik saat menguji kebijakan tanggal.
- Confidence rendah dapat menjadi informasi atau alasan review tergantung jenis field dan konfigurasi; baca validator sebelum mengubah threshold.
- Mapper dapat menyembunyikan nilai invalid/ambigu meskipun `data` masih menyimpan observasi asli. Periksa `field_results`, `field_candidates`, `field_omissions`, dan issue suppression.
- Bandingkan `validation_status` internal dengan `status` bisnis. Verifikasi output JSON/Excel bila perubahan menyentuh format, normalisasi, prioritas, atau mapper.
- Excel menampilkan satu kolom **No Identitas**, menggantikan NIK dan No. SIM. Nilai diambil dari `no_sim` untuk kategori SIM (termasuk NSW/Victoria), dan dari `nik` untuk dokumen lainnya. SIM tanpa `no_sim` tidak boleh memakai NIK sebagai pengganti. Seluruh nomor tetap ditulis sebagai teks untuk menjaga huruf, separator dan nol di depan. JSON/technical result tetap mempunyai field `nik` dan `no_sim` terpisah. Perubahan ini berlaku pada workbook READY, REVIEW, FAILED, dan partial; jumlah kolom Excel menjadi 32 dan kolom Tipe terakhir berada di AF.

## 8. Uji regresi sebelum implementasi

1. Tulis hipotesis spesifik: nilai sudah terbaca, tetapi aturan mana yang membuang/menggabungkannya secara salah.
2. Buat tes gagal dengan teks fiktif dan geometri yang menyerupai layout aktual. Jangan menyalin identitas pengguna ke fixture.
3. Pastikan kegagalan disebabkan perilaku parser, bukan fixture salah atau import error.
4. Terapkan perubahan terkecil pada modul yang bertanggung jawab.
5. Jalankan tes target, kemudian suite proyek. Uji ulang gambar asli secara lokal untuk memastikan fixture tidak menyederhanakan masalah secara berlebihan.

Tes yang baik memeriksa nilai hasil, status validasi, konflik, provenance, dan confidence jika relevan. Ekspektasi harus literal/diturunkan manual, bukan dihitung memakai helper produksi yang sedang diuji.

| Perubahan | Tes yang relevan |
| --- | --- |
| Paspor | `test_passport_layouts.py`, `test_passport_mrz.py`, `test_passport_expiry.py` |
| KTP/spasial | `test_parser.py`, `test_identity_layouts.py`, `test_spatial_regressions.py`, `test_ktp_fragment_identity.py` |
| Recovery KTP | `test_ktp_number_recovery.py` |
| SIM | `test_sim_fragment_layouts.py`, `test_sim_regressions.py`, `test_sim_number_recovery.py`, `test_sim_name_recovery.py` |
| SIM Australia | `test_driver_licence_nsw.py`, `test_driver_licence_victoria.py` |
| Beberapa dokumen | `test_multiple_documents.py`, `test_multiple_ktp.py` |
| Confidence/provenance | `test_value_confidence.py`, `test_confidence_scorer.py` |
| Kebijakan/ekspor | `test_ktp_validator.py`, `test_optional_field_policy.py`, `test_json_export.py`, `test_excel_export.py` |

Seluruh nama tes pada tabel berada di `tests/`. Sertakan kasus negatif yang sesuai: dua nomor berbeda, salah kolom, tanpa box, label berdekatan, nomor referensi sekunder, teks MRZ tidak lengkap, nilai cetak tidak cocok, dan beberapa dokumen dalam satu gambar. Acak urutan input OCR bila parser mengklaim association berdasarkan posisi.

```sh
rtk proxy .venv-vision/bin/python -m pytest tests/test_passport_layouts.py tests/test_passport_mrz.py tests/test_passport_expiry.py -q
rtk proxy make test VENV=.venv-vision
rtk git diff --check
```

Untuk native integration, lihat `README.md` dan `Makefile`; jalankan pada macOS dengan pembatasan jaringan yang didokumentasikan. Suite nonintegrasi tidak membuktikan Apple Vision berjalan. Sebaliknya, tiga gambar yang berhasil tidak membuktikan semua layout aman dari regresi.

## 9. Pelaporan dan handoff ke agent berikutnya

Sebelum menyatakan selesai, catat:

- Penyebab dengan bukti pada batas tahap yang gagal, tanpa mengekspos identitas.
- Modul yang berubah dan syarat recovery/association yang ditambahkan.
- Hasil tes target, suite proyek, dan uji gambar lokal secara terpisah; sebutkan kegagalan atau keterbatasan yang belum selesai.
- Dampak terhadap provenance, confidence, konflik, jumlah OCR pass, dan output bisnis bila relevan.
- Kebutuhan memproses ulang hasil lama. Perubahan parser tidak otomatis memperbarui JSON/Excel batch terdahulu; ekspor ulang saja tidak menjalankan OCR/parser baru.

Jangan mencatat jumlah tes historis sebagai target wajib. Jalankan pemeriksaan aktual sebelum mengklaim lulus, dan jangan menandai `human_verification_status` sebagai sudah diverifikasi oleh manusia.
