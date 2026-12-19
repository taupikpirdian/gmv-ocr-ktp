# ktp-batch-extractor

Aplikasi Python untuk membaca gambar KTP dari folder secara lokal pada macOS Apple Silicon. Apple Vision **Accurate / id-ID** membaca teks, parser menyusun field KTP, validator menandai kebutuhan review, lalu exporter menghasilkan **satu JSON Array** yang dapat dibaca aplikasi lain.

Mendukung JPG/JPEG/PNG, subfolder, nama file dengan spasi/Unicode, dan worker paralel dengan antrean terbatas. Gambar asli tidak diubah. Tidak menggunakan PaddleOCR, external OCR API, database, dashboard, atau server. Ekstraksi berjalan offline setelah instalasi dependency dan aset Apple Vision tersedia pada perangkat.

KITAS/e-KITAS juga didukung, dengan `document_type` ekspor `KITAS`. Label `NIORA` atau `No. NIORA` pada KITAS maupun e-KITAP dibaca sebagai nomor identitas dan disimpan utuh pada kolom NIK (contoh `JBHAB42986`). Label dan nilai boleh berada pada baris terpisah. Nomor paspor yang tercetak sebagai referensi pada izin tinggal tidak menggantikan NIORA. Jenis KITAS/e-KITAP ditentukan dari judul dokumen; NIORA saja tidak dipakai untuk menebak jenis izin. Konflik beberapa nilai NIORA tetap membutuhkan review.

KARTU NAMA diterima tanpa nomor identitas: `document_type` ekspor `KARTU NAMA`, kolom NIK/No. SIM kosong (`null`), dan nama yang terbaca tanpa konflik cukup untuk READY pada kebijakan default. Nomor telepon tidak dipakai sebagai NIK. Pengenalan memakai judul KARTU NAMA/BUSINESS CARD/NAME CARD, atau label nama disertai email dan telepon pada kartu tanpa judul. Nama hilang/ambigu tetap NEEDS_REVIEW. Aturan nomor wajib untuk KTP, SIM, dan dokumen bernomor lainnya tetap berlaku.

## 1. Persiapan dan instalasi

Diperlukan macOS Apple Silicon, Python **3.11 ARM64 native**, dan ruang disk lokal untuk input/output. Jalankan terminal native, bukan Rosetta. Siapkan Python 3.11 ARM64 terlebih dahulu bila belum tersedia.

Dari root repository:

```sh
python3.11 --version
python3.11 -c 'import platform; print(platform.machine())'
# Architecture harus arm64.
make setup PYTHON=python3.11 VENV=.venv-vision
source .venv-vision/bin/activate
python -m ktp_extractor.cli doctor
```

Jika Python berada di lokasi khusus:

```sh
make setup PYTHON=/opt/homebrew/bin/python3.11 VENV=.venv-vision
```

Setup memeriksa Python/macOS/ARM64/Rosetta, membuat virtual environment, memasang dependency dari `requirements.lock`, memasang aplikasi editable, dan menjalankan `pip check`. Instalasi dependency memerlukan internet; proses OCR tidak melakukan download model tambahan. **PaddlePaddle/PaddleOCR tidak diperlukan.** Environment legacy `.venv` lama dapat dibiarkan sebagai referensi; gunakan `.venv-vision` untuk aplikasi aktif.

Doctor harus menunjukkan `native_arm64: true`, Apple Vision tersedia, serta `required_language_available: true` untuk `id-ID`. Jika bahasa tersebut tidak tersedia pada OS perangkat, aplikasi memberi error; tidak beralih ke engine/bahasa lain. Hardware/RAM/core dideteksi, bukan diasumsikan dari spesifikasi contoh.

Dependency tetap memakai lock yang teruji: PyObjC 11.1, OpenCV 4.10.0.84, Pillow 11.3.0, NumPy 2.2.6, psutil 7.0.0, RapidFuzz 3.14.1, Typer 0.19.2, Rich 14.1.0 dan Pytest 8.4.2.

## 2. Setup folder dan konfigurasi

Simpan input di folder lokal terenkripsi yang tidak tersinkronisasi ke cloud. Contoh folder:

```text
input/
  KTP contoh.jpeg
  dokumen_日本.png
  subfolder/
    gambar.jpg
```

Input di luar folder standar project perlu dibatasi permission oleh operator. Setup tidak mengubah gambar asli atau memindahkan dataset. Gunakan akses directory 700/file 600 sesuai kebijakan lokal. Dataset dan output jangan dimasukkan Git atau diberikan kepada coding agent.

Konfigurasi contoh: [config.example.json](config.example.json). Penggunaan `--config` eksplisit; `.env` tidak dimuat otomatis.

```sh
cp config.example.json config.local.json
# Edit config.local.json sesuai field dan resource perangkat.
```

Terapkan konfigurasi yang sudah diedit secara eksplisit:

```sh
python -m ktp_extractor.cli batch --input ./input --output ./output \
  --config config.local.json --workers 1 --save-results --limit 10
```

Engine dikunci ke `apple-vision`, profile `accurate`, language `id-ID`, offline true. Language correction tetap **true**, sesuai konfigurasi sebelumnya; belum dinyatakan optimal untuk produksi. Orientasi EXIF dan pelurusan kemiringan 3–25° aktif sebelum OCR bila sudut terdeteksi konsisten. Seluruh bingkai dipertahankan tanpa mengubah sumber. Koreksi perspektif tersedia lewat `preprocessing.perspective: true` tetapi default mati; grayscale/contrast enhancement/sharpening/noise reduction juga tidak diaktifkan secara otomatis. Lihat [batasan normalisasi](docs/BATCH_PROCESSING.md).

Default batch JSON extraction mengaktifkan seluruh 20 field internal yang didukung. Jika `extraction.enabled_fields` diberikan pada config, hanya field tersebut diproses; key output bisnis tetap lengkap dan field nonaktif bernilai null. Default single-image `extract` mempertahankan 14 field Tahap 1 untuk kompatibilitas; gunakan config contoh untuk seluruh field. Priority NIK/nama adalah indikator kualitas OCR, bukan aturan mandatory master nasabah.

## 3. Cara menjalankan batch

Aktifkan environment setiap membuka terminal baru:

```sh
source .venv-vision/bin/activate
```

**Scan folder tanpa OCR:**

```sh
python -m ktp_extractor.cli batch --input ./input --dry-run
```

Default recursive dan limit 100; unsupported extensions, hidden files, symlink dan output subtree dilewati. Dry run hanya membaca metadata. Untuk menghitung seluruh folder tanpa OCR, tambahkan `--all`. Gunakan `--no-recursive` untuk folder utama saja.

**Test 10 gambar, satu worker:**

```sh
python -m ktp_extractor.cli batch \
  --input ./input --output ./output --workers 1 --save-results --limit 10
```

**Test 100 gambar, empat worker:**

```sh
python -m ktp_extractor.cli batch \
  --input ./input --output ./output --workers 4 --save-results --limit 100
```

**Seluruh gambar, hanya setelah operator menyelesaikan acceptance lokal:**

```sh
python -m ktp_extractor.cli batch \
  --input ./input --output ./output --workers 4 --save-results --all
```

Tanpa `--all`, default limit 100 tetap berlaku. `--save-results` merupakan opsi eksplisit menyimpan data identitas lokal. Tanpa opsi ini, hanya report teknis/agregat yang dibuat. Folder dengan spasi harus diapit tanda kutip, misalnya `--input "./input KTP"`.

Default satu worker; maksimum 8 dan resource thresholds configurable. Empat worker adalah kandidat pengujian lanjutan berdasarkan benchmark sintetis, bukan ketetapan produksi. P pause, R resume, Q stop pada terminal interaktif; Ctrl+C menghentikan submission baru, menyelesaikan in-flight, dan menyimpan hasil parsial. Resume hanya dalam sesi yang masih berjalan; belum ada persistent crash recovery.

Progress menampilkan counts/status/kecepatan/ETA/resource tanpa nilai identitas atau filename sumber. Kegagalan gambar terisolasi; periksa failed count dan failed.json meskipun run COMPLETED. Exit0 run selesai,1 kegagalan coordinator/config/storage,130 pembatalan.

## 4. Hasil JSON, Excel, dan informasi review

Folder run memakai tanggal/jam lokal dan nama folder input: `run_YYYYMMDD_HHMM_namafolder`. Spasi diganti underscore; jika ada run dengan nama sama, ditambahkan suffix `_2`, `_3`, dan seterusnya sehingga hasil sebelumnya tidak ditimpa:

```text
output/run_YYYYMMDD_HHMM_namafolder/
  results.json             # JSON Array data bisnis KTP, sukses/parsial/needs review
  ready_result.xlsx        # hasil READY
  review_result.xlsx       # hasil NEEDS_REVIEW
  failed_result.xlsx       # hasil FAILED, UNSUPPORTED, dan CANCELLED
  failed.json              # JSON Array source_file + phone_number + status + error_code + type
  failure-images/          # salinan FAILED/UNSUPPORTED, batch-001/ dst. maksimal 20 gambar
  failure_images.csv       # status kompresi dan ukuran awal/akhir gambar gagal
  review-images/           # salinan NEEDS_REVIEW, batch-001/ dst. maksimal 20 gambar
  review_images.csv        # lokasi salinan, status kompresi, ukuran awal/akhir
  success-images/          # salinan terkompres untuk hasil READY
  success_images.csv       # lokasi salinan sukses, status kompresi, ukuran awal/akhir
  summary.json             # counts aktual dan durasi
  manifest.csv             # terlindungi: ID, relative path, index output, kebutuhan review
  technical_results.jsonl   # terlindungi: original extraction + validation; tanpa raw OCR
  batch_summary.json
  batch_report.md
  run_config.json
  processing_metrics.csv
  resource_metrics.csv
  error_summary.csv
```

`results.json` berisi object dengan urutan key tetap:

```text
source_file, phone_number, document_type, status, nik, no_sim, name, birthplace, birthdate, gender, blood_type,
address, rt, rw, village, district, city, province, religion,
marital_status, occupation, citizenship, citizenship_source, nationality_code,
valid_until, is_lifetime, issued_in, issued_at, type
```

Semua object hasil memiliki 29 key. Field tidak ditemukan/nonaktif/ambigu memakai null, dengan pengecualian fallback kewarganegaraan dan klasifikasi tipe berikut. Status ekspor adalah READY atau NEEDS_REVIEW; rincian confidence/warning ada pada technical result. `source_file` mempertahankan basename asli, termasuk Unicode dan spasi. File bernama sama di subfolder berbeda tetap menghasilkan dua record; `manifest.csv` menyimpan relative path dan document ID untuk membedakannya. Manifest/failed/source_file dapat mengandung informasi sensitif dari filename, sehingga seluruh output harus dilindungi.

Kolom terakhir Excel adalah **Tipe** (AG): nama yang diawali token `PT` atau `CV` menjadi `BUSINESS`, selainnya `INDIVIDUAL`. Pencocokan tidak membedakan huruf besar/kecil, mengabaikan spasi awal, dan menerima titik setelah prefix (`PT.`, `CV.`, termasuk `PT.CONTOH`). Prefix harus berupa token, sehingga `PTON` atau `CVANDRA` tetap INDIVIDUAL. Nama yang tidak tersedia memakai default INDIVIDUAL. Klasifikasi memakai nama hasil ekspor, berlaku untuk semua jenis dokumen dan semua workbook status. JSON memakai key terakhir `type`, termasuk failed.json. Tidak menambah OCR atau mengubah status validasi. Ekspor ulang Excel dari run lama menghitung Tipe dari technical result; JSON lama tidak diubah otomatis.

Jika satu gambar berisi beberapa dokumen yang dapat dipisahkan secara spasial, parser mengambil satu identitas utuh. **KTP selalu menjadi prioritas**, termasuk pada gambar KTP+SIM. Jika tidak ada KTP, sistem memilih dokumen dengan proporsi field wajib valid tertinggi, lalu confidence OCR field wajib dan kelengkapan field pendukung. Field tidak dicampur antar-kartu. Pemilihan dicatat sebagai `MULTIPLE_KTP_SELECTED` untuk gabungan KTP saja, atau `MULTIPLE_DOCUMENTS_SELECTED` untuk gabungan jenis dokumen; status tetap mengikuti validasi kartu terpilih. Jika area kartu tidak bisa dipisahkan, konflik tetap masuk NEEDS_REVIEW. Hasil lama perlu diproses ulang untuk menerapkan pembacaan ini.

e-KITAP, PASPOR/PASSPORT, dan NPWP juga diterima sebagai jenis identitas yang didukung. Nomor dokumen disimpan sebagai string pada kolom `nik` di JSON dan kolom No Identitas di Excel; huruf, nol di depan, titik, garis miring, dan tanda hubung yang terbaca dipertahankan. `document_type` masing-masing `e-KITAP`, `PASPOR`, atau `NPWP`. Aturan NIK 16 digit tetap berlaku untuk KTP; nomor dokumen lain memakai pemeriksaan sintaks sesuai jenisnya. Nomor dan nama harus terbaca tanpa konflik untuk READY. Jika nomor/nama hilang atau ambigu, dokumen tetap diekspor sebagai NEEDS_REVIEW, bukan UNSUPPORTED. Identifikasi nomor memakai label nomor dokumen atau pencocokan tepat nilai cetak dengan pasangan MRZ paspor sesuai dokumentasi parser. Kewarganegaraan dan masa berlaku dokumen lain tidak diisi memakai default KTP/SIM.

Sesuai permintaan pengguna, kewarganegaraan yang kosong/tidak terbaca pada KTP/SIM yang berhasil dibaca memakai fallback WNI, dengan `nationality_code=ID` dan `citizenship_source=USER_DEFAULT`. Nilai yang benar-benar terbaca memakai `citizenship_source=OCR`. Nilai atau kandidat WNA yang terbaca tetap dipertahankan; konflik WNI/WNA tetap perlu review. Field yang dinonaktifkan, dokumen gagal, dan tipe dokumen yang tidak dikenali tidak diberi fallback. Fallback menyelesaikan alasan review dari kewarganegaraan opsional saja; masalah NIK/nama/field lain dan aturan field prioritas eksplisit tetap berlaku.

Fallback tidak mengubah data OCR, kandidat, atau confidence asli. `technical_results.jsonl` mencatat `field_fallbacks`, normalized_data WNI dan issue informasi `CITIZENSHIP_DEFAULTED`. Excel menambahkan kolom **Sumber Kewarganegaraan** dan catatan **fallback WNI** pada Keterangan. `summary.json` mencatat jumlah `citizenship_defaults`. WNI default adalah nilai bawaan pengguna, bukan hasil pembacaan atau verifikasi kewarganegaraan.

Hasil menjadi `READY` ketika nilai nama dan nomor identitas lolos pemeriksaan: NIK 16 digit ASCII atau nomor SIM 10–16 digit. Label boleh rusak/hilang; parser memakai konteks dan posisi field pada layout yang dikenali. Confidence rendah/tidak tersedia dicatat sebagai informasi dan tidak menahan READY secara default. Nilai identitas yang kosong, tidak valid, atau memiliki kandidat bertentangan tetap perlu review. Semua kolom lainnya opsional, termasuk saat ekspor JSON/Excel. Spasi, tanda titik/pemisah cetak angka, dan noise tanda baca di batas nomor boleh dibersihkan tanpa mengubah digit. Nilai opsional yang jelas dipertahankan; pengosongan sesuai kebijakan dicatat dalam `field_omissions`. Raw data, kandidat, status field dan confidence tersedia di technical result. Untuk mengaktifkan kembali review confidence secara eksplisit, set `validation.review.low_priority_field_confidence: true`. Hasil lama perlu diproses ulang untuk memakai perbaikan parser.

Masa berlaku dokumen KTP selalu memakai **SEUMUR HIDUP** sesuai aturan pengguna, dicatat sebagai `field_fallbacks.berlaku_hingga` dengan sumber USER_DEFAULT. JSON memakai `valid_until=null` dan `is_lifetime=true`; Excel menampilkan SEUMUR HIDUP pada kolom Berlaku Hingga. Masa berlaku SIM yang jelas tetap dari hasil baca. Nilai default bukan bukti OCR atau verifikasi masa berlaku. Summary menambahkan `ktp_lifetime_defaults`, `documents_with_omissions`, dan jumlah per-field `optional_fields_omitted`.

Aturan berikutnya memperluas pengosongan jika tidak jelas ke pekerjaan, kecamatan, tempat lahir, golongan darah, tempat penerbitan, agama, kelurahan/desa, status perkawinan, provinsi, dan kabupaten/kota. Nilai yang jelas tetap dipertahankan, dan raw extraction/kandidat tetap tersimpan. Dengan demikian semua field non-prioritas selain kewarganegaraan/masa berlaku boleh kosong; NIK dan nama tetap harus lolos pemeriksaan.

Masa berlaku SIM yang kosong, tidak valid/ambigu atau confidence rendah/tidak tersedia memakai fallback **dua tahun kalender dari tanggal pemrosesan**. Tanggal SIM yang jelas dipertahankan, termasuk bila tanggal yang terbaca sudah lewat. `validation_policy.processing_date` mencatat tanggal dasar, terpisah dari reference_date untuk validasi tanggal lahir. Jika tanggal dasar29 Februari dan tahun tujuan bukan kabisat, digunakan28 Februari. Fallback disimpan di `field_fallbacks.berlaku_hingga` dengan sumber USER_DEFAULT, issue INFO `SIM_VALIDITY_DEFAULTED`, dan catatan Excel; JSON memakai tanggal ISO serta is_lifetime false. Summary mencatat `sim_validity_defaults`. Ini default pengguna, bukan verifikasi atau perpanjangan resmi masa berlaku.

Untuk SIM, nomor SIM menggantikan NIK sebagai field identitas prioritas; nama tetap wajib. Nomor yang kosong, ambigu, formatnya tidak valid, atau confidence-nya di bawah ambang prioritas menghasilkan NEEDS_REVIEW. Format nomor diperiksa secara heuristik: 10–16 digit ASCII dengan pemisah spasi/tanda hubung opsional, tanpa memperbaiki karakter OCR. Scan default otomatis mengaktifkan nomor SIM ketika dokumen terdeteksi sebagai SIM. Parser menerima label dengan/tanpa titik dua, nilai pada baris berikutnya, dan nomor utuh di blok data pribadi; tanggal berlaku dan nomor pada footer tidak dipakai sebagai nomor SIM. Ekspor ulang hasil lama juga menandai SIM tanpa nomor yang valid sebagai NEEDS_REVIEW. Field opsional yang kosong tetap mengikuti kebijakan di atas; READY tidak berarti semua kolom terisi.

Dengan `--save-results` dan format default JSON, tiga workbook otomatis dibuat dalam folder run yang sama: `ready_result.xlsx` untuk READY, `review_result.xlsx` untuk NEEDS_REVIEW, dan `failed_result.xlsx` untuk FAILED, UNSUPPORTED, serta CANCELLED. Pembagian mengikuti status akhir setelah pemeriksaan mapper. Setiap workbook memiliki sheet **Hasil Scan** dengan kolom **Status**, **Keterangan**, **Kode Error**, **No HP Nasabah**, lokasi file, serta hasil ekstraksi; kategori kosong tetap memiliki header. Kolom **NIK** dan **No. SIM** digabung menjadi **No Identitas**: berisi nomor SIM untuk kategori SIM, dan NIK/nomor dokumen untuk kategori lainnya. Nomor yang tidak tersedia tetap kosong. Header dibekukan dan filter tersedia. Keterangan memuat alasan review/kegagalan dan catatan bila nomor HP tidak ditemukan atau ambigu. No Identitas, nomor HP, RT/RW, dan teks lainnya disimpan sebagai teks Excel agar huruf serta nol di depan tetap ada. JSON dan technical result tetap menyimpan `nik` dan `no_sim` secara terpisah. `summary.json` mencatat ketiga nama file pada `excel_files` dan jumlah baris total pada `excel_records`.

`phone_number` diambil dari nama file: satu nomor HP Indonesia berawalan `08`, `628`, atau `+628` (misalnya `081234567890-1.jpg` menjadi `081234567890`). Angka pendek, nomor identitas 16 digit, dan nama dengan beberapa nomor HP berbeda menghasilkan null, bukan tebakan. Nomor asli dipertahankan tanpa perubahan prefix; hanya basename yang diperiksa. JSON hasil dan JSON gagal untuk scan berikutnya juga menyertakan `phone_number`.

Untuk membuat Excel dari run JSON lama tanpa OCR ulang:

```sh
python -m ktp_extractor.cli export-excel --run ./output/run_YYYYMMDD_HHMM_namafolder
```

Perintah membaca `manifest.csv`, `technical_results.jsonl`, dan `batch_summary.json`; jumlah record dan ID dokumen harus cocok. File Excel yang sudah ada tidak ditimpa. Ekspor ini memakai standard library Python dan tidak memerlukan paket tambahan. Format internal `--output-format jsonl` tetap tidak membuat Excel.

Format default JSON dengan `--save-results` juga menyalin dan mengompres setiap gambar dalam `failed.json` (FAILED dan UNSUPPORTED) ke `failure-images/`, memakai pengaturan kompresi yang sama dengan review-images di bawah. File asli tetap di input. Subfolder relatif dipertahankan untuk membedakan basename yang sama. Salinan memakai permission 600, folder 700. Salinan asli dari run lama dapat diganti versi terkompres; file tujuan lain dengan isi berbeda tidak ditimpa. Gambar yang rusak/tidak dapat didekode tetap disalin utuh dan dicatat UNREADABLE. `failure_images.csv` mencatat status dan ukuran setiap salinan; `summary.json` mencatat statistik `failure_images`. Kegagalan menyimpan salinan membuat run berstatus FAILED.

Untuk menyalin gambar gagal dari run lama tanpa scan ulang, gunakan:

```sh
python -m ktp_extractor.cli copy-failure-images --run ./output/run_YYYYMMDD_HHMM_namafolder
# Bila folder input telah dipindah/diganti nama:
python -m ktp_extractor.cli copy-failure-images --run ./output/run_YYYYMMDD_HHMM_namafolder --input ./input/2018
```

Gambar berstatus NEEDS_REVIEW (termasuk yang ditandai review tambahan oleh mapper) otomatis disalin ke `review-images/` pada finalisasi JSON dengan `--save-results`. Nama file dan struktur subfolder dipertahankan. Salinan JPEG dikompres dengan quality 75, progressive/optimized, dan sisi terpanjang maksimal 1600 piksel; PNG dioptimalkan dengan batas dimensi yang sama. Ukuran tidak diperbesar: bila hasil encoding lebih besar, salinan memakai file asli. Bila gambar tidak dapat didekode, file tetap disalin dan dicatat UNREADABLE. File sumber tetap utuh. `review_images.csv` mencatat setiap salinan beserta ukuran dan status COMPRESSED/ALREADY_SMALL/UNREADABLE; `summary.json` mencatat jumlah dan penghematan ukuran. Salinan ini untuk pemeriksaan manual; OCR tetap memakai sumber asli.

Untuk hasil scan lama tanpa OCR ulang:

```sh
python -m ktp_extractor.cli copy-review-images --run ./output/run_YYYYMMDD_HHMM_namafolder --input ./input/2018
```

Hasil berstatus READY otomatis disalin dan dikompres ke `success-images/` saat finalisasi JSON dengan `--save-results`. Field yang menyebabkan review tambahan dari mapper tetap masuk review-images. Pengaturan, format, nama file, struktur subfolder, dan aturan ukuran mengikuti review-images: JPEG quality75, sisi terpanjang maksimal1600, PNG optimize, simpan asli jika hasil encoding lebih besar/tidak terbaca. `success_images.csv` mencatat ukuran/status per file dan `summary.json` menyimpan statistik `success_images`. Untuk run lama tanpa scan ulang:

```sh
python -m ktp_extractor.cli copy-success-images --run ./output/run_YYYYMMDD_HHMM_namafolder --input ./input/2018
```

NIK/RT/RW string mempertahankan leading zero. NIK invalid/ambigu diekspor null, kandidat asli tetap di technical result. Gender MALE/FEMALE; blood type A/B/AB/O atau null. Tanggal kalender valid memakai ISO YYYY-MM-DD. WNI memberi nationality_code ID; WNA hanya mendapat country code bila negara eksplisit dikenali oleh local alias mapping, selainnya null. Tidak ada inference dari NIK/nama/wilayah.

SEUMUR HIDUP -> valid_until null/is_lifetime true; tanggal berlaku -> ISO/false; tidak terbaca -> null/null. Tempat/tanggal penerbitan berasal dari bukti footer kanan bawah relatif, tidak disalin dari header/city atau tanggal lahir/berlaku. Layout ambigu atau tanpa bounding box dapat menghasilkan issued_in/issued_at null.

Saat graceful cancellation, hasil parsial dipublikasikan sebagai `results.partial.json`, `failed.partial.json`, `ready_result.partial.xlsx`, `review_result.partial.xlsx`, dan `failed_result.partial.xlsx`; summary.json menyatakan CANCELLED. File yang dibatalkan tercantum pada workbook failed. Temporary output ditulis incremental dan dipublikasikan setelah ditutup valid. Tidak menampung seluruh hasil OCR di memory. Hard shutdown tetap dapat meninggalkan temporary file; belum ada crash recovery antar-sesi.

Contoh membaca hasil, tanpa mencetak nilai identitas:

```python
import json
from pathlib import Path

run = Path("output/run_YYYYMMDD_HHMM_namafolder")  # ganti dengan run ID aktual
with (run / "results.json").open(encoding="utf-8") as stream:
    records = json.load(stream)
print("Jumlah record:", len(records))
```

READY adalah pemeriksaan otomatis awal, bukan verifikasi kebenaran/keaslian identitas atau persetujuan import. `summary.json` mencerminkan disposition ekspor; manifest menandai review tambahan bila field disembunyikan oleh mapper. Internal validation asli tetap tersedia terpisah. Unknown document type masuk failed.json dengan DOCUMENT_TYPE_UNKNOWN; dokumen non-KTP memakai UNSUPPORTED_DOCUMENT.

JSONL historis tetap opsional:

```sh
python -m ktp_extractor.cli batch --input ./input --output ./output \
  --workers 1 --save-results --limit 10 --output-format jsonl
```

Format ini menghasilkan structured internal `results.jsonl` Tahap 3, bukan schema bisnis JSON Array. JSON adalah default structured format baru.

Driver Licence NSW, Heavy Vehicle Driver Licence NSW, dan Driver Licence Victoria Australia didukung dan diekspor sebagai **SIM**, dengan nomor dari **Licence No.**, bukan Card Number. Profil NSW menerima 8 digit atau empat digit diikuti dua huruf kapital, sedangkan Victoria 9 digit; nol di depan dan nama dua baris dipertahankan. Kartu identitas Singapura (`Identity Card No.`), layout kartu beraksara Mandarin dengan nomor kanan bawah, dan kartu identitas Hong Kong diekspor sebagai **LAINNYA**. **KTP khusus Indonesia** dengan NIK 16 digit; nomor SIM Indonesia tetap 10–16 digit. Setiap identitas asing memakai profil format sendiri. Nomor Hong Kong di kanan bawah mempertahankan karakter dalam kurung; deretan angka chip tidak dipakai sebagai nomor identitas. Default WNI/seumur hidup/expiry SIM domestik tidak diterapkan pada profil asing. Nama dan nomor yang terbaca tanpa konflik dapat menghasilkan READY. Detail batas layout tersedia di `docs/KTP_PARSER.md` dan `CLAUDE.md`.

## 5. Single image, validasi dan evaluasi

CLI lama tetap tersedia. Output single-image adalah model internal beserta metadata, bukan array bisnis batch.

```sh
python -m ktp_extractor.cli extract --image ./input/contoh.jpg --config config.example.json
python -m ktp_extractor.cli extract --image ./input/contoh.jpg --output output/extraction/image_0001.json
python -m ktp_extractor.cli validate --input output/extraction/image_0001.json
python -m ktp_extractor.cli parse --input tests/fixtures/issued_ktp.json --config config.example.json
python -m ktp_extractor.cli evaluate-parser --input data/samples --ground-truth data/ground_truth/labels.json --limit 100
python -m ktp_extractor.cli evaluate-validation --input data/samples --ground-truth data/ground_truth/labels.json --limit 100
python -m ktp_extractor.cli benchmark-batch --input data/samples --workers 1,2,4,8 --limit 100 --repeat 3
```

Single-image output existing hanya ditimpa dengan `--overwrite` eksplisit; jangan menggunakan nama/NIK sebagai nama file. `extract --extraction-only` mempertahankan model Tahap 1. Validator dan parser dapat digunakan tanpa memanggil OCR ulang. Accuracy tanpa ground truth adalah N/A. Confidence tinggi bukan jaminan benar; calibration serta acceptance data sah harus dilakukan operator lokal tanpa mengirim KTP ke agent.

## 6. Testing dan batasan keamanan

```sh
make test VENV=.venv-vision
# Membuat hanya gambar/data fiktif:
python scripts/create_phase3_1_dataset.py
# Native integration, parent dan children tanpa akses jaringan:
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python -m pytest -m 'integration and not legacy' -q
```

File output600 dan directory700. Gunakan FileVault/volume lokal terenkripsi, hindari iCloud/Dropbox/Google Drive, batasi akses input/output dan proses hanya data dengan dasar pemrosesan yang sah. Offline guard Python aktif pada parent/worker; OS sandbox integration memblokir network native. Python guard sendiri bukan sandbox semua API native. Tidak ada external identity lookup, enrichment, biometrik atau raw OCR dump default.

Tidak ada SQLite, persistent queue, dashboard, API server atau integrasi Laravel pada Tahap 3.1. Batch50K asli tidak dijalankan otomatis. Uji 50K object hanya menguji writer sintetis, bukan OCR/akurasi produksi. Review manusia dan representative acceptance tetap diperlukan.

Dokumentasi:

- [JSON output dan laporan Tahap 3.1](docs/PHASE_3_1_REPORT.md), [JSON schema bisnis](docs/gmv_output.schema.json).
- [Batch processing](docs/BATCH_PROCESSING.md), [KTP parser](docs/KTP_PARSER.md), [Data validation](docs/DATA_VALIDATION.md).
- Laporan historis [Tahap0](docs/PHASE_0_REPORT.md), [Tahap 1](docs/PHASE_1_REPORT.md), [Tahap2](docs/PHASE_2_REPORT.md), [Tahap 3](docs/PHASE_3_REPORT.md).

Legacy benchmark/Paddle source dipertahankan untuk referensi historis dalam `legacy_cli` dan lock terpisah, tidak dipakai sebagai fallback atau dependency runtime aktif.
