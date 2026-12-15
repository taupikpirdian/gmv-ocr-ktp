# ktp-batch-extractor

Aplikasi Python untuk membaca gambar KTP dari folder secara lokal pada macOS Apple Silicon. Apple Vision **Accurate / id-ID** membaca teks, parser menyusun field KTP, validator menandai kebutuhan review, lalu exporter menghasilkan **satu JSON Array** yang dapat dibaca aplikasi lain.

Mendukung JPG/JPEG/PNG, subfolder, nama file dengan spasi/Unicode, dan worker paralel dengan antrean terbatas. Gambar asli tidak diubah. Tidak menggunakan PaddleOCR, external OCR API, database, dashboard, atau server. Ekstraksi berjalan offline setelah instalasi dependency dan aset Apple Vision tersedia pada perangkat.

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

Engine dikunci ke `apple-vision`, profile `accurate`, language `id-ID`, offline true. Language correction tetap **true**, sesuai konfigurasi sebelumnya; belum dinyatakan optimal untuk produksi. Orientation correction aktif; grayscale/contrast enhancement/sharpening/noise reduction tidak diaktifkan secara otomatis.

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

## 4. Hasil JSON dan informasi review

Terminal menampilkan run ID anonim. Setiap eksekusi memakai directory unik di bawah `--output`, sehingga hasil sebelumnya tidak ditimpa:

```text
output/run_<UTC>_<random>/
  results.json             # JSON Array data bisnis KTP, sukses/parsial/needs review
  failed.json              # JSON Array source_file + error_code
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
source_file, nik, name, birthplace, birthdate, gender, blood_type,
address, rt, rw, village, district, city, province, religion,
marital_status, occupation, citizenship, nationality_code,
valid_until, is_lifetime, issued_in, issued_at
```

Semua object memiliki 23 key. Field tidak ditemukan/nonaktif/ambigu memakai null; tidak ada confidence, warning atau status teknis dalam object utama. `source_file` mempertahankan basename asli, termasuk Unicode dan spasi. File bernama sama di subfolder berbeda tetap menghasilkan dua record; `manifest.csv` menyimpan relative path dan document ID untuk membedakannya. Manifest/failed/source_file dapat mengandung informasi sensitif dari filename, sehingga seluruh output harus dilindungi.

NIK/RT/RW string mempertahankan leading zero. NIK invalid/ambigu diekspor null, kandidat asli tetap di technical result. Gender MALE/FEMALE; blood type A/B/AB/O atau null. Tanggal kalender valid memakai ISO YYYY-MM-DD. WNI memberi nationality_code ID; WNA hanya mendapat country code bila negara eksplisit dikenali oleh local alias mapping, selainnya null. Tidak ada inference dari NIK/nama/wilayah.

SEUMUR HIDUP -> valid_until null/is_lifetime true; tanggal berlaku -> ISO/false; tidak terbaca -> null/null. Tempat/tanggal penerbitan berasal dari bukti footer kanan bawah relatif, tidak disalin dari header/city atau tanggal lahir/berlaku. Layout ambigu atau tanpa bounding box dapat menghasilkan issued_in/issued_at null.

Saat graceful cancellation, hasil valid parsial dipublikasikan sebagai `results.partial.json` dan `failed.partial.json`; summary.json menyatakan CANCELLED. Temporary array ditulis incremental dan dipublikasikan secara atomic setelah ditutup valid, tanpa trailing comma. Tidak menampung seluruh hasil OCR di memory. Hard shutdown tetap dapat meninggalkan temporary file; belum ada crash recovery antar-sesi.

Contoh membaca hasil, tanpa mencetak nilai identitas:

```python
import json
from pathlib import Path

run = Path("output/run_<UTC>_<random>")  # ganti dengan run ID aktual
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
