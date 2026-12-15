# Laporan Tahap 1 — Apple Vision KTP Parser & Structured Extraction

Verifikasi aktual 15 Desember 2026 pada Apple M1 Pro, 10 physical/logical CPU cores, RAM 32 GiB, macOS 27.2.1 ARM64 native, Python 3.11.15. Source code Tahap 1 selesai. Validasi KTP nyata berizin sebelum produksi masih pending. Tahap 2 tidak diimplementasikan.

## 1. Existing project analysis

Source Tahap 0, PHASE_0_REPORT.md, kedua requirements, seluruh automated test dan tool provisioning dibaca sebelum perubahan. OCRResult, pixel/Apple bounding box normalization, EXIF/ImageProcessor, adapter Vision/PyObjC, offline guard, ground truth loader dan normalization evaluator dipakai ulang. Adapter sebelumnya dapat memilih bahasa fallback, language correction default false, dan CLI/installation masih menyertakan Paddle. Matcher benchmark lama hanya label sederhana dan tidak cukup untuk alamat multiline/spatial reconstruction. Benchmark, model source dan laporan lama dipertahankan.

Pola models/ pada .gitignore lama juga mengabaikan folder source src/ktp_extractor/models, yang ada lokal tetapi tidak tercatat Git. Pola diubah menjadi /models/ agar hanya cache root yang diabaikan; source model kini tersedia untuk version control dan clean clone.

## 2. Summary implementation

ExtractionPipeline satu gambar -> load/EXIF/preprocess existing -> Apple Vision Accurate/id-ID -> OCRResult -> KTPParser -> ExtractionResult. Satu OCR per gambar, inisialisasi sekali per instance, tanpa fallback atau re-OCR. Parser dapat menerima OCRResult secara independen, tidak membutuhkan PyObjC untuk parsing. Added typed KTPData, spatial rows/provenance, centralized labels, normalization, candidate conflict handling, multiline address, document classification, confidence aggregation dan sanitized warnings/status.

CLI aktif: doctor, extract, parse, evaluate-parser. Structured identity JSON hanya disimpan dengan --output; terminal tidak menampilkan nilai. Existing output dilindungi dan hanya diganti dengan --overwrite. Input image/OCR tidak boleh ditimpa, bahkan dengan flag tersebut. Evaluasi bounded/sequential menghasilkan empat report agregat tanpa nilai identitas.

## 3. Perubahan OCR engine dan dependency

Engine extraction dikunci ke apple-vision, Accurate, id-ID wajib, offline true. Language correction default true dan configurable. Jika id-ID tidak tersedia, tidak fallback ke bahasa atau engine lain. Doctor pada environment baru mendeteksi id-ID dan tidak membutuhkan Paddle.

Environment .venv-vision dibuat baru dengan make setup VENV=.venv-vision. Instalasi berhasil, pip check: No broken requirements found. find_spec(paddle) dan find_spec(paddleocr) sama-sama false. Environment lama .venv dan model cache historis tidak dihapus. Menginstal requirement baru pada environment lama tidak otomatis menghapus paket yang sudah ada; gunakan clean environment untuk migrasi tanpa legacy.

Versi runtime tidak di-upgrade. Default requirements.lock berisi 23 package pinned (termasuk test/build support), tanpa Paddle/cloud SDK transitif lama. requirements-legacy.txt dan requirements-legacy.lock menyimpan dependency Tahap 0; extra pyproject legacy-benchmark tersedia. CLI lama dipindahkan ke ktp_extractor.legacy_cli.

| Dependency langsung | Versi |
|---|---|
| pyobjc-framework-Vision | 11.1 |
| pyobjc-framework-Quartz | 11.1 |
| opencv-contrib-python | 4.10.0.84 |
| Pillow | 11.3.0 |
| numpy | 2.2.6 |
| psutil | 7.0.0 |
| RapidFuzz | 3.14.1 |
| typer | 0.19.2 |
| rich | 14.1.0 |
| pytest | 8.4.2 |
| pyobjc-core | 11.1 |
| pyobjc-framework-Cocoa | 11.1 |
| pyobjc-framework-CoreML | 11.1 |

Lock default juga mempertahankan Click 8.5.1, packaging 26.4, pytest support dan setuptools 84.2.1 yang sudah dipasang sebelumnya. Peringatan deprecated Click dari Typer masih ada, nonfatal; tidak melakukan upgrade tanpa alasan kompatibilitas. Tidak memerlukan download model OCR tambahan.

## 4. Final project structure

```text
gmv-ocr-ktp/
├── src/ktp_extractor/
│   ├── cli.py, legacy_cli.py, config.py, pipeline.py
│   ├── engines/{base,apple_vision_engine,paddle_engine}.py
│   ├── models/{ocr_result,ktp_data,extraction_result}.py
│   ├── parsers/{ktp_parser,field_labels,field_extractor,spatial_parser,normalizer}.py
│   ├── processors/image_processor.py
│   ├── evaluation/runner.py
│   ├── benchmark/  (historis, dipertahankan)
│   └── utils/{hardware,logger,offline,storage}.py
├── scripts/{setup.sh,create_phase1_dataset.py,...tools Tahap 0}
├── tests/{test_core,test_integration,test_parser,test_parser_evaluation,test_vision_extraction}.py
│   └── fixtures/complete_ktp.json  (semua fiktif)
├── docs/{PHASE_0_REPORT.md,PHASE_1_REPORT.md,KTP_PARSER.md,extraction.schema.json,...}
├── data/{samples,ground_truth,synthetic/phase1}/  (lokal/ignored)
├── output/{extraction,evaluation}/  (lokal/ignored)
└── config.example.json, requirements{,-legacy}.{txt,lock}, pyproject.toml, Makefile, README.md
```

## 5. Daftar file yang dibuat/diubah

Diubah:

- `.gitignore`
- `Makefile`
- `README.md`
- `pyproject.toml`
- `requirements.lock`
- `requirements.txt`
- `scripts/setup.sh`
- `src/ktp_extractor/__init__.py`
- `src/ktp_extractor/cli.py`
- `src/ktp_extractor/config.py`
- `src/ktp_extractor/engines/apple_vision_engine.py`
- `src/ktp_extractor/utils/hardware.py`
- `tests/test_core.py`
- `tests/test_integration.py`

Baru atau baru terlihat oleh Git (OCRResult/models __init__ sudah ada lokal pada Tahap 0):

- `config.example.json`
- `docs/KTP_PARSER.md`
- `docs/PHASE_1_REPORT.md`
- `docs/extraction.schema.json`
- `requirements-legacy.lock`
- `requirements-legacy.txt`
- `scripts/create_phase1_dataset.py`
- `src/ktp_extractor/evaluation/__init__.py`
- `src/ktp_extractor/evaluation/runner.py`
- `src/ktp_extractor/legacy_cli.py`
- `src/ktp_extractor/models/__init__.py`
- `src/ktp_extractor/models/extraction_result.py`
- `src/ktp_extractor/models/ktp_data.py`
- `src/ktp_extractor/models/ocr_result.py`
- `src/ktp_extractor/parsers/__init__.py`
- `src/ktp_extractor/parsers/field_extractor.py`
- `src/ktp_extractor/parsers/field_labels.py`
- `src/ktp_extractor/parsers/ktp_parser.py`
- `src/ktp_extractor/parsers/normalizer.py`
- `src/ktp_extractor/parsers/spatial_parser.py`
- `src/ktp_extractor/pipeline.py`
- `src/ktp_extractor/utils/storage.py`
- `tests/fixtures/complete_ktp.json`
- `tests/test_parser.py`
- `tests/test_parser_evaluation.py`
- `tests/test_vision_extraction.py`

File runtime dataset, label, virtual environment dan output tidak dimasukkan repository. PHASE_0_REPORT.md dan source benchmark/Paddle tidak dihapus.

## 6. Parser architecture

Normalizer NFKC/whitespace/control bekerja terpisah pada label dan value; tidak mengganti O/I/S menjadi digit. Spatial reconstruction menggunakan box pixel origin kiri atas, relative text height, vertical overlap dan horizontal sorting. Pemetaan OCR source indices dipertahankan. Bila box tidak tersedia, text fallback dengan warning; bukan engine OCR kedua.

Label exact/normalized/regex bekerja pada reconstructed rows; fuzzy terbatas prefix label dan threshold configurable (85 default). Label/value terpisah dan N/I/K token terpisah didukung. Multi-field satu baris didukung dengan delimiter dan pasangan Jenis Kelamin/Gol. Darah. Kata serupa label pada value nama tidak otomatis dipotong hanya karena gap antarfragment.

Candidate extraction berhenti pada label berikutnya, termasuk label field nonaktif. Address dapat mengambil empat continuation rows yang berdekatan/sejajar. Tanggal lahir hanya berasal label lahir dengan calendar validation. Konflik candidate menjadi null dan review, bukan memilih yang confidence-nya tertinggi. Header wilayah hanya diambil sebelum body, prefix KOTA/KABUPATEN dipertahankan.

Klasifikasi ktp memerlukan kombinasi header/judul/struktur beberapa label; NIK saja tidak cukup. Non-KTP eksplisit ditolak tanpa mengisi field. Status precedence: failed -> unsupported_document -> needs_review (priority hilang/ambigu/invalid/unknown) -> partial (field nonprioritas hilang) -> extracted. Ini bukan validasi identitas atau aturan mandatory master nasabah.

field_confidence adalah minimum skor OCR dari semua source lines label/value yang berkontribusi; satu source tanpa confidence membuat hasil null. field_matching_quality berisi strategi dan ratio fuzzy label bila benar-benar dipakai, terpisah dari confidence. Tidak ada confidence palsu, threshold review berbasis confidence, geocoding, enrichment, biometric extraction, atau decoding NIK. LOW_OCR_CONFIDENCE dicadangkan dalam vocabulary; aturan threshold lanjutan tetap untuk Tahap 2.

Rincian aturan, warning catalog, JSON schema dan status tersedia di KTP_PARSER.md dan extraction.schema.json.

## 7. Supported fields

| Field | Default aktif | Tipe |
|---|---|---|
| nik | Ya | string / null |
| nama_lengkap | Ya | string / null |
| tempat_lahir | Ya | string / null |
| tanggal_lahir | Ya | date / ISO string / null |
| jenis_kelamin | Ya | string / null |
| golongan_darah | Opsional | string / null |
| alamat | Ya | string / null |
| rt | Ya | string / null |
| rw | Ya | string / null |
| kelurahan_desa | Ya | string / null |
| kecamatan | Ya | string / null |
| kabupaten_kota | Ya | string / null |
| provinsi | Ya | string / null |
| agama | Opsional | string / null |
| status_perkawinan | Opsional | string / null |
| pekerjaan | Ya | string / null |
| kewarganegaraan | Ya | string / null |
| berlaku_hingga | Opsional | string / null |

Field nonaktif tidak disertakan dalam JSON data/confidence/matching quality/source maps. NIK, RT dan RW tetap string dengan leading zero. Priority default nik dan nama_lengkap adalah indikator kelengkapan OCR, bukan syarat wajib data master GMV.

## 8. Contoh structured JSON fiktif

Cuplikan output aktual CLI extract dari gambar sintetis document_001.png. field_matching_quality dan field_sources dihilangkan dari cuplikan agar ringkas; schema lengkap di docs/extraction.schema.json. Confidence/timing berikut berasal pengujian native tersebut, bukan nilai ilustratif yang dikarang.

```json
{
  "schema_version": "1.0",
  "image_id": "image_8da73494ad82",
  "document_type": "ktp",
  "engine": "apple-vision",
  "profile": "accurate",
  "language": "id-ID",
  "status": "extracted",
  "data": {
    "nik": "0000000000000000",
    "nama_lengkap": "Dr. NAMA FIKTIF, S.H.",
    "tempat_lahir": "BANDUNG",
    "tanggal_lahir": "1995-01-01",
    "jenis_kelamin": "LAKI-LAKI",
    "alamat": "JL. CONTOH NO. 10 BLOK A",
    "rt": "001",
    "rw": "005",
    "kelurahan_desa": "CONTOH",
    "kecamatan": "CONTOH",
    "kabupaten_kota": "KOTA BANDUNG",
    "provinsi": "JAWA BARAT",
    "pekerjaan": "WIRASWASTA",
    "kewarganegaraan": "WNI"
  },
  "field_confidence": {
    "nik": 1.0,
    "nama_lengkap": 1.0,
    "tempat_lahir": 1.0,
    "tanggal_lahir": 1.0,
    "jenis_kelamin": 1.0,
    "alamat": 1.0,
    "rt": 1.0,
    "rw": 1.0,
    "kelurahan_desa": 1.0,
    "kecamatan": 1.0,
    "kabupaten_kota": 1.0,
    "provinsi": 1.0,
    "pekerjaan": 1.0,
    "kewarganegaraan": 1.0
  },
  "warnings": [],
  "timing": {
    "image_loading_ms": 7.808249996742234,
    "preprocessing_ms": 1.311708998400718,
    "initialization_ms": 259.9357080034679,
    "ocr_ms": 293.02549999556504,
    "parser_ms": 1.256791001651436,
    "total_ms": 563.3506250014761
  }
}
```

## 9. Hasil unit testing aktual

Command: make test VENV=.venv-vision. Hasil terbaru: **68 passed, 6 native/legacy integration deselected, 0.66 s**, dua warning deprecated API Click dari Typer. Python compilation dan git diff --check juga bersih.

Mencakup regression Tahap 0 serta full KTP, NIK label/value/token terpisah, short/ambiguous NIK tanpa correction, nama tanpa colon/gelar/punctuation, label typo, shuffled/scaled boxes, alamat multiline, gender+blood satu baris, tiga format tanggal, invalid/ambiguous date, leading zero, conflicting candidates, priority/nonpriority missing, missing box, header, non-KTP, empty/failed OCR, confidence null, field configuration, serialization, private storage, overwrite/input preservation, CLI masking/errors, strict id-ID tanpa fallback, no Paddle import, evaluasi missing/GT N/A, dan default lock tanpa Paddle.

## 10. Hasil native integration testing aktual

```sh
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv-vision/bin/python -m pytest -m 'integration and not legacy' -q
```

Hasil: **2 passed, 72 deselected, 0.85 s**. Kedua test memakai Accurate/id-ID pada correction off/on, OCR image fiktif lengkap, memeriksa NIK/nama, document type, actual language dan reuse request instance. Dua warning nonfatal Typer/Click. Legacy integration tidak dijalankan dalam runtime tanpa Paddle dan tetap tersedia lewat opt-in RUN_LEGACY_INTEGRATION=1.

CLI doctor: exit 0, native ARM64 true, id-ID tersedia, additional_models_required=false, PaddlePaddle/PaddleOCR unavailable. CLI extract: exit 0, status extracted, 14 field, 0 missing. CLI parse: exit 0, status extracted, 14 field. Attempt overwrite tanpa flag: exit 1 OUTPUT_EXISTS sebelum OCR baru; tidak menampilkan identity data.

## 11. Parser accuracy evaluation

Parser-only verification terhadap complete_ktp OCRResult fiktif dan source values independen yang ditulis di generator: **18/18 field sesuai**. Ini satu layout, bukan generalisasi accuracy. Tidak memakai OCR output atau parser output untuk membuat ground truth.

End-to-end dataset baru: tujuh e-KTP fiktif + satu invoice fiktif, meliputi original, label/value terpisah, lowercase, miring 3°, blur, gelap dan resolusi lebih rendah. Ground truth dan transkripsi adalah authored source text, bukan hasil engine. Setiap kondisi menjalankan delapan OCR, berurutan dengan order dan preprocessing sama. Default 14 field aktif.

| Metric dataset baru | Correction off | Correction on |
|---|---:|---:|
| OCR success rate | 100.00% | 100.00% |
| Extraction success rate | 87.50% | 87.50% |
| Field extraction rate (configured/all docs) | 87.50% | 87.50% |
| Annotated field extraction rate | 100.00% | 100.00% |
| NIK exact | 100.00% | 100.00% |
| Nama exact | 100.00% | 100.00% |
| Tempat lahir exact | 100.00% | 100.00% |
| Tanggal lahir exact | 100.00% | 100.00% |
| Alamat exact | 71.43% | 71.43% |
| Alamat similarity | 95.12% | 95.12% |
| Pekerjaan exact | 100.00% | 100.00% |
| Missing configured fields | 12.50% | 12.50% |
| Annotated missing fields | 0.00% | 0.00% |
| Needs review rate | 0.00% | 0.00% |
| False extraction rate on known non-KTP | 0.00% | 0.00% |

Pada kedua kondisi: tujuh dokumen extracted dan satu unsupported_document, tanpa failed. Karena denominator extraction/field-fill rate mencakup invoice, angka 87,5% mencakup penolakan yang benar; bukan OCR crash. Seluruh GT-positif terisi, tetapi alamat hanya benar 5/7. Ini membuktikan field terisi/status extracted tidak sama dengan data benar atau identitas terverifikasi.

Counterfactual manual transcription audit mengelompokkan dua mismatch alamat per kondisi sebagai ocr_or_layout; tidak menyimpan nilai mismatched. Attribution bukan pembuktian kausal karena transkripsi linear dapat kehilangan layout.

Regression dataset sintetis Tahap 0 juga dievaluasi delapan gambar per kondisi menggunakan label source lama yang sama:

| Metric corpus Tahap 0 | Correction off | Correction on |
|---|---:|---:|
| NIK exact | 100.00% | 100.00% |
| Nama exact | 100.00% | 100.00% |
| Tempat lahir exact | 87.50% | 87.50% |
| Tanggal lahir exact | 87.50% | 87.50% |
| Alamat exact | 87.50% | 87.50% |
| Pekerjaan exact | 100.00% | 100.00% |

Corpus Tahap 0 tidak mencetak seluruh field default Tahap 1, sehingga configured missing rate bukan annotation error rate. Field tanpa anotasi tidak dinilai. Missing GT-positif tetap dihitung salah. Ground truth tidak tersedia -> accuracy null/blank/N/A. Unit evaluation memverifikasi perilaku ini. Validasi 100 KTP nyata berizin belum tersedia dan tidak diberikan kepada agent.

## 12. End-to-end performance benchmark

| Metric dataset baru | Correction off | Correction on |
|---|---:|---:|
| Average OCR ms | 154.7285 | 127.3828 |
| Average parser ms | 1.0308 | 0.8970 |
| P95 parser ms | 1.3861 | 1.0548 |
| Average end-to-end ms | 189.6620 | 132.8737 |
| Total first initialization ms | 227.8979 | 0.3860 |

Parser-only timing pada satu fixture lengkap berulang 100 kali: mean 0.8051 ms; P95 0.8298 ms. Ini pengukuran parser tanpa OCR pada satu layout. Target overhead <50 ms terpenuhi pada pengukuran sintetis ini.

Pipeline end-to-end diukur perf_counter dari loading hingga object terstruktur, mencakup first initialization; tidak mencakup startup CLI, report/structured file writing atau model download. Native Vision inference adapter mencakup PNG encoding sebagaimana Tahap 0. Run final dilakukan setelah seluruh test/scan OCR lain selesai; tidak ada worker paralel. Baseline historis 120,18 ms/gambar, 0,170 GiB RSS dan 8,321 images/s pada Tahap 0 tetap referensi historis, bukan hasil resource measurement baru atau jaminan produksi.

## 13. Perbandingan language correction

Pada kedua corpus sintetis yang diuji, NIK dan nama exact match tidak berubah antara correction off/on (100%). Tidak ada bukti dari sampel ini bahwa salah satu konfigurasi lebih akurat untuk nasabah nyata. Default **true** dipertahankan sesuai keputusan pengguna; tersedia --no-language-correction dan konfigurasi JSON. Tidak memilih berdasarkan confidence.

Selisih waktu tidak boleh dianggap pengaruh kausal language correction: urutan off lalu on tetap dan import/cache aset OS memengaruhi kondisi pertama. Tidak melakukan klaim konfigurasi tercepat/terbaik dari selisih tersebut.

## 14. Estimasi 50.000 gambar

| Kondisi dataset baru | Estimasi detik | Estimasi jam |
|---|---:|---:|
| Correction off | 9483.10 | 2.63 |
| Correction on | 6643.68 | 1.85 |

Rumus: 50.000 × average measured end-to-end ms /1000. Ini ekstrapolasi linear dari delapan dokumen campuran sintetis (termasuk satu invoice), termasuk amortisasi initialization dalam mean sampel. Bukan estimasi tervalidasi untuk 50.000 KTP produksi. Belum menguji thermal throttling, distribusi kualitas/layout, long-run memory atau I/O produksi. Tidak memproses 50.000 gambar.

## 15. Known issues dan limitations

- Source parser selesai; production acceptance pada 100 KTP sah dan anotasi manual nyata pending. Jangan menganggap angka sintetis sebagai accuracy produksi.
- Alamat end-to-end 71,43% pada corpus baru; dua mismatch tetap ada. Tidak melakukan correction berbasis tebakan untuk mengejar skor sintetis.
- Heuristik maksimal empat address continuation rows; perspective, kolom saling overlap, rotasi ekstrem dan label/value rusak berat belum mencakup seluruh variasi KTP.
- Mixed/missing boxes memakai fallback text untuk dokumen tersebut; urutan OCR dapat berpengaruh dan warning tersedia.
- Multi-field tanpa separator eksplisit selain pasangan gender/blood ditangani konservatif agar nama tidak salah terpotong. Fuzzy labels hanya prefix; typo internal pada row multi-field dapat menjadi missing.
- Calendar parsing hanya pola DD-MM-YYYY/DD/MM/YYYY/DD.MM.YYYY yang ditentukan. Tidak mengambil tanggal lain sebagai pengganti.
- Confidence threshold, validasi lanjutan, review UI, worker, database dan deduplication produksi belum ada, sesuai batas Tahap 1.
- Mac lain harus mendukung id-ID pada Accurate. Jika tidak didukung, extraction gagal aman; tidak memilih bahasa/engine fallback.
- Package/API PyObjC 11.1 kompatibel pada perangkat teruji; bukan janji seluruh macOS. Peringatan deprecated Click tetap ada tanpa upgrade dependency.
- FileVault/firewall seluruh OS dan dasar pemrosesan sah tetap harus dipastikan operator. Guard Python dan process deny-network bukan audit seluruh layanan OS.

## 16. Security dan privacy verification

- Native integration dan evaluasi dijalankan dengan sandbox deny network*. Tidak ada request/API OCR eksternal atau model tambahan.
- Fresh .venv-vision: PaddlePaddle/PaddleOCR tidak terpasang dan tidak diimpor pipeline. Offline guard Tahap 0 dipakai ulang.
- Unit/CLI tests memastikan NIK/nama/path privat/traceback tidak muncul di terminal, termasuk missing image dan parser exception.
- Structured output hanya opt-in --output; permission file 600 dan directory 700 diverifikasi pada file aktual. Existing output protected dan input tidak boleh diganti.
- Keempat report aktual root output/evaluation dan regression reports diverifikasi tanpa nilai NIK/nama fiktif, raw OCR atau filename input; hanya skor/count/warning/attribution.
- Permission aktual data/samples, data/ground_truth, data/synthetic, output/extraction dan output/evaluation: 700. Source models tidak di-ignore; root model cache tetap di-ignore.
- Semua fixture dalam tests/fixtures dan docs memakai identitas fiktif. Dataset/operator labels/output/cache tetap ignored; data nasabah tidak dibaca, diunggah atau diberikan kepada coding agent.
- FileVault/volume lokal terenkripsi dan directory non-cloud-sync didokumentasikan. Status FileVault perangkat tidak diubah atau diklaim telah diverifikasi aplikasi.

## 17. Definition of Done checklist

- [x] Default runtime hanya memakai Apple Vision sebagai OCR aktif
- [x] Native macOS ARM64 / Python 3.11 terverifikasi
- [x] Extraction tidak memerlukan PaddleOCR/PaddlePaddle/model Paddle
- [x] Accurate menggunakan id-ID wajib dan language correction configurable
- [x] OCRResult dan bounding box/EXIF Tahap 0 dipakai ulang
- [x] KTPParser independen menerima OCRResult tanpa OCR ulang
- [x] Spatial text reconstruction dan source provenance berfungsi
- [x] Alamat multiline berfungsi
- [x] Structured KTPData dan serialization ISO/null/leading zero tersedia
- [x] Missing fields, warning catalog dan deterministic status tersedia
- [x] Confidence engine tersedia/null, terpisah dari field matching quality
- [x] Document classification ktp/non_ktp/unknown tersedia
- [x] CLI extract berhasil pada native Vision
- [x] CLI parse berhasil tanpa OCR
- [x] CLI evaluate-parser dan empat report agregat tersedia
- [x] 68 unit/regression test lulus
- [x] 2 native integration test lulus dengan jaringan diblokir
- [x] Pemrosesan offline tanpa external API/model tambahan
- [x] Tidak ada data pribadi nasabah pada repository/application log; test fiktif
- [x] README, KTP_PARSER, JSON schema dan laporan Tahap 1 tersedia
- [ ] Production acceptance pada KTP nyata berizin: pending, dilakukan operator lokal sebelum batch produksi.

## 18. Readiness Tahap 2

Fondasi parser, runtime Apple-only, konfigurasi, CLI dan evaluasi sudah tersedia untuk pengembangan Tahap 2. Prioritas berikutnya harus diputuskan pengguna berdasarkan kebutuhan validasi lanjutan dan acceptance data sah; tidak mengasumsikan hasil sintetis cukup untuk import produksi. Tidak ada confidence threshold Tahap 2, database, worker paralel, dashboard atau produksi batch yang diimplementasikan. Pekerjaan berhenti setelah Tahap 1; menunggu persetujuan eksplisit sebelum Tahap 2.
