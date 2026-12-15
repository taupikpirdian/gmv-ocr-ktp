# Laporan Implementasi Tahap 0 — ktp-batch-extractor

Verifikasi: 15 Desember 2026. Implementasi fungsional Tahap 0 tersedia dan teruji native di MacBook ini. Validasi representatif 100 KTP nasabah berizin dan pemilihan engine produksi masih pending. Tahap 1 tidak diimplementasikan.

## 1. Summary implementasi

Aplikasi Python modular dengan doctor, scan, benchmark empat profil, preprocessing, evaluasi field dan transkripsi, laporan JSON/CSV/Markdown, model provisioning terpisah, serta pengujian mock dan native. Model Paddle dimuat satu kali per proses/profil; profil benchmark berjalan berurutan di proses terpisah. Tidak ada dashboard, database, Laravel, training, atau batch produksi.

Privacy default: terminal hanya status/timing; raw OCR tidak disimpan kecuali scan memakai --include-text --output. Report memakai ID anonim. Download model hanya pada script provisioning. Guard audit memblokir socket/DNS Python saat OCR. Uji native juga berhasil dengan jaringan diblokir sandbox macOS.

## 2. Project structure final

Root repository tetap menggunakan direktori existing gmv-ocr-ktp; nama distribusi aplikasi adalah ktp-batch-extractor.

```text
ktp-batch-extractor/
├── src/ktp_extractor/
│   ├── __init__.py, cli.py, config.py
│   ├── engines/{__init__,base,paddle_engine,apple_vision_engine}.py
│   ├── models/{__init__,ocr_result}.py
│   ├── processors/{__init__,image_processor}.py
│   ├── benchmark/{__init__,runner,metrics,evaluator,reporter}.py
│   └── utils/{__init__,hardware,logger,offline}.py
├── data/{samples,ground_truth,synthetic}/  (lokal, ignored)
├── models/  (cache lokal, ignored)
├── output/benchmark/{baseline,preprocessed,no-ground-truth}/  (ignored)
├── scripts/{setup.sh,download_models.sh,download_models.py,create_synthetic_dataset.py}
├── tests/{test_core.py,test_integration.py}
├── docs/{BENCHMARK.md,PHASE_0_REPORT.md,ground_truth.template.json}
└── .env.example, .gitignore, pyproject.toml, requirements.txt, requirements.lock, Makefile, README.md
```

## 3. File yang dibuat

Repository awal kosong selain metadata Git. Semua file berikut baru dibuat; tidak ada file existing yang ditimpa.

- `.env.example`
- `.gitignore`
- `Makefile`
- `README.md`
- `pyproject.toml`
- `requirements.txt`
- `requirements.lock`
- `docs/BENCHMARK.md`
- `docs/ground_truth.template.json`
- `scripts/create_synthetic_dataset.py`
- `scripts/download_models.py`
- `scripts/download_models.sh`
- `scripts/setup.sh`
- `src/ktp_extractor/__init__.py`
- `src/ktp_extractor/benchmark/__init__.py`
- `src/ktp_extractor/benchmark/evaluator.py`
- `src/ktp_extractor/benchmark/metrics.py`
- `src/ktp_extractor/benchmark/reporter.py`
- `src/ktp_extractor/benchmark/runner.py`
- `src/ktp_extractor/cli.py`
- `src/ktp_extractor/config.py`
- `src/ktp_extractor/engines/__init__.py`
- `src/ktp_extractor/engines/apple_vision_engine.py`
- `src/ktp_extractor/engines/base.py`
- `src/ktp_extractor/engines/paddle_engine.py`
- `src/ktp_extractor/models/__init__.py`
- `src/ktp_extractor/models/ocr_result.py`
- `src/ktp_extractor/processors/__init__.py`
- `src/ktp_extractor/processors/image_processor.py`
- `src/ktp_extractor/utils/__init__.py`
- `src/ktp_extractor/utils/hardware.py`
- `src/ktp_extractor/utils/logger.py`
- `src/ktp_extractor/utils/offline.py`
- `tests/test_core.py`
- `tests/test_integration.py`
- `docs/PHASE_0_REPORT.md`

Dataset sintetis, model, .venv, dan 18 file report aktual berada lokal dan dikecualikan dari Git. Masing-masing dari tiga direktori output berisi benchmark_summary.json, benchmark_summary.csv, benchmark_report.md, performance_details.csv, accuracy_details.csv dan environment.json.

## 4. Dependency dan kompatibilitas

| Dependency | Versi teruji |
|---|---|
| paddlepaddle | 3.2.2 |
| paddleocr | 3.3.2 |
| pyobjc-framework-Vision | 11.1 |
| pyobjc-framework-Quartz | 11.1 |
| numpy | 2.2.6 |
| Pillow | 11.3.0 |
| opencv-contrib-python | 4.10.0.84 |
| psutil | 7.0.0 |
| RapidFuzz | 3.14.1 |
| typer | 0.19.2 |
| rich | 14.1.0 |
| pytest | 8.4.2 |
| PaddleX (transitif) | 3.3.13 |
| PyObjC core/Cocoa/CoreML | 11.1 |

Versi langsung dipin di requirements.txt; seluruh versi transitif hasil instalasi disimpan di requirements.lock. Setup memasang lock dengan --no-deps, kemudian package editable dan pip check. Build dependency setuptools>=75 disediakan oleh mekanisme build pip; karena itu provisioning setup memerlukan internet. Lock memasukkan setuptools 84.2.1.

Wheel terverifikasi dari metadata distribusi: paddlepaddle cp311-cp311-macosx_11_0_arm64; OpenCV contrib cp37-abi3-macosx_11_0_arm64; PyObjC core dan Vision cp311-cp311-macosx_10_9_universal2. Python runtime 3.11.15 / arm64. Tidak memakai Rosetta atau Docker. OpenCV contrib dipilih karena PaddleX memerlukannya, agar namespace cv2 tidak dikelola dua distribusi.

API PaddleOCR 3.3.2 diverifikasi melalui source terpasang dan integration test. Model eksplisit PP-OCRv5: Mobile memakai mobile_det + latin_mobile_rec; Server memakai server_det + latin_mobile_rec. Tidak ada recognizer server Latin PP-OCRv5 yang dipilih dari daftar model resmi; recognizer server Mandarin/Inggris tidak digunakan untuk profil Indonesia ini.

Apple Vision memakai VNRecognizeTextRequest. Pada OS ini Fast mendukung enam bahasa dan memilih en-US; Accurate mendukung id-ID dan memilihnya. Semua bahasa terdeteksi tersimpan dalam environment.json. NSDictionary native diperlukan untuk options VNImageRequestHandler pada kombinasi OS/PyObjC ini; dictionary Python kosong menyebabkan NSInvalidArgumentException. Tidak ada klaim GPU/Neural Engine.

Sumber resmi: [PaddleOCR 3.3 documentation](https://github.com/PaddlePaddle/PaddleOCR/blob/release/3.3/docs/version3.x/pipeline_usage/OCR.en.md), [PaddlePaddle PyPI](https://pypi.org/project/paddlepaddle/3.2.2/), [Apple Vision request](https://developer.apple.com/documentation/vision/vnrecognizetextrequest), [Apple Vision handler](https://developer.apple.com/documentation/vision/vnimagerequesthandler). Kompatibilitas aktual dibuktikan oleh instalasi dan pengujian native, bukan hanya classifier package.

## 5. Setup environment

```sh
make setup PYTHON=/path/to/native/python3.11
source .venv/bin/activate
make doctor
make download-models
make test
```

Pada sesi ini Python 3.11 native dipasang dengan uv; make setup kemudian berhasil menggunakan executable Python tersebut. Deteksi aktual di luar sandbox agent: Apple M1 Pro, 10 physical cores, 10 logical cores, RAM 32 GiB, macOS 27.2.1, ARM64 native. RAM tersedia dan disk tersedia tercatat pada environment.json dan berubah sesuai kondisi perangkat.

Sandbox coding agent membatasi sysctl/process tree dan pemanggilan inferensi Vision; hasil doctor dan pengujian native yang dipercaya dijalankan dengan izin OS yang sesuai. Jika informasi hardware tidak dapat dibaca, doctor menulis null/peringatan; resource report menandai child_processes_observable=false bila enumerasi child dibatasi. Aplikasi native biasa tidak memerlukan sandbox coding agent ini.

## 6. Menjalankan OCR

```sh
python -m ktp_extractor.cli scan --engine paddleocr --profile mobile --image data/samples/sample_001.jpg
python -m ktp_extractor.cli scan --engine apple-vision --profile accurate --image data/samples/sample_001.jpg
```

Command scan benar-benar diuji dengan gambar sintetis: kedua engine sukses dan masing-masing menghasilkan lima baris. Output terminal hanya engine, profile, status, jumlah baris, waktu, dan error code. Untuk raw result lokal secara eksplisit tambahkan --include-text --output output/scan.json. Jangan memberikan gambar nasabah kepada coding agent.

## 7. Menjalankan benchmark

```sh
python -m ktp_extractor.cli benchmark --engine all --input data/samples --limit 100
python -m ktp_extractor.cli benchmark --engine all --input data/samples --ground-truth data/ground_truth/labels.json --limit 100

# Reproduksi smoke benchmark fiktif:
python scripts/create_synthetic_dataset.py
python -m ktp_extractor.cli benchmark --input data/synthetic --ground-truth data/synthetic/labels.json --limit 8 --output output/benchmark/baseline
python -m ktp_extractor.cli benchmark --input data/synthetic --ground-truth data/synthetic/labels.json --limit 8 --contrast 1.2 --sharpen --output output/benchmark/preprocessed
```

Urutan sama, satu worker, satu warmup dan tiga pengulangan per profil; total 24 percobaan per profil dan 96 per run. Baseline dan preprocessing selesai berurutan, tidak bersamaan dengan integration test. EXIF dinormalisasi untuk kedua engine; baseline tidak memakai enhancement. Gunakan output berbeda agar tidak menimpa run sebelumnya.

## 8. Hasil automated testing aktual

- make setup: exit 0; pip check: No broken requirements found.
- make test: 22 passed, 4 integration deselected, 0.53 s pada verifikasi terbaru sebelum laporan.
- Integration native: 4 passed, 22 deselected, 5.09 s, dengan sandbox macOS deny network*.
- Scan CLI Paddle Mobile dan Vision Accurate: exit 0; lima baris sintetis masing-masing.
- Benchmark tanpa ground truth: dua profil Vision pada satu gambar, exit 0; NIK/nama/CER di Markdown N/A, JSON null, CSV kosong.
- Unit test memakai mock engine dan gambar fiktif: normalisasi result/confidence, bounding box, input hilang/corrupt/format, preprocessing, EXIF on/off, metrik percentile/throughput/estimasi, matcher field, CER/WER, NIK tanpa character repair, error memori/init, report, validasi ground truth, privacy CLI, dan offline guard.

Command verifikasi offline aktual:

```sh
RUN_OCR_INTEGRATION=1 /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python -m pytest -m integration -q
```

Peringatan nonfatal: Typer 0.19.2 memakai API Click yang deprecated; Paddle memperingatkan tidak ada ccache dan bahwa lang/ocr_version diabaikan ketika model eksplisit diberikan. Model yang dipakai ditentukan oleh nama/direktori v5 yang eksplisit. Tidak ada test yang membutuhkan KTP nyata.

## 9. Hasil benchmark aktual

Ini smoke benchmark delapan gambar sintetis dengan teks fiktif yang sama: original, blur, gelap, glare, miring, resolusi rendah, pudar, dan background non-KTP. Ground truth berasal dari source text generator, bukan output engine. Ini tidak mewakili layout, font, kepadatan teks, kerusakan dan distribusi KTP nyata.

### Baseline

| Profil | Avg ms | P95 ms | Images/s | Peak RSS GiB | NIK exact | Nama exact | CER | Estimasi 50K jam |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| paddleocr-mobile | 1578.24 | 1862.77 | 0.634 | 0.952 | 100.0% | 87.5% | 0.0202 | 21.92 |
| paddleocr-server | 3884.53 | 6173.05 | 0.257 | 7.155 | 100.0% | 100.0% | 0.0183 | 53.95 |
| apple-vision-fast | 27.49 | 39.50 | 36.378 | 0.162 | 62.5% | 75.0% | 0.0712 | 0.38 |
| apple-vision-accurate | 120.18 | 149.53 | 8.321 | 0.170 | 100.0% | 100.0% | 0.0173 | 1.67 |

Seluruh profil: 8 gambar unik, 24/24 percobaan sukses. Estimasi 50K hanya ekstrapolasi matematis atas sampel sintetis; tidak pernah memproses 50.000 gambar.

| Profil | Init ms | CPU rata-rata % | CPU peak % | Child process observable |
|---|---:|---:|---:|---|
| paddleocr-mobile | 1579.58 | 110.49 | 140.90 | True |
| paddleocr-server | 1503.17 | 120.34 | 237.10 | True |
| apple-vision-fast | 357.39 | 99.08 | 107.80 | True |
| apple-vision-accurate | 215.67 | 52.42 | 71.20 | True |

### Contrast 1.2 + sharpening

| Profil | Avg ms | NIK exact | Nama exact | CER |
|---|---:|---:|---:|---:|
| paddleocr-mobile | 1559.12 | 100.0% | 100.0% | 0.0192 |
| paddleocr-server | 3937.02 | 100.0% | 87.5% | 0.0173 |
| apple-vision-fast | 32.65 | 62.5% | 75.0% | 0.0712 |
| apple-vision-accurate | 112.79 | 100.0% | 100.0% | 0.0173 |

Preprocessing menaikkan nama exact Paddle Mobile dari 87,5% menjadi 100%, tetapi menurunkan Paddle Server dari 100% menjadi 87,5% pada sampel ini. Jangan menerapkan enhancement global berdasarkan delapan sampel. Median/P99, WER, seluruh skor field, confidence, loading, preprocessing dan inference per percobaan tersedia dalam report JSON/CSV lokal.

## 10. Known issues dan limitations

- Dataset 100 KTP berizin dan ground truth manual nyata belum disediakan. Accuracy produksi dan rekomendasi primary/fallback final belum dapat ditetapkan.
- Optional doc orientation/unwarping/text orientation tersedia sebagai konfigurasi dan memerlukan download_models.sh --optional; integrasi kombinasi opsional ini belum diuji. Default baseline sudah teruji.
- Bounding box memakai pixel origin kiri atas pada gambar EXIF/preprocessed. Transformasi dokumen internal Paddle mengubah coordinate_space dan image_size; remapping unwarping ke file asli di luar scope.
- Matcher evaluasi sengaja minimal: label dan nilai terpisah atau alamat multiline dapat menjadi missing meskipun sebagian teks terdeteksi; audit manual error engine vs matcher diperlukan.
- CER/WER macro average atas transkripsi uppercase/spasi terstandar, bukan corpus-weighted. Confidence antar-engine bukan ukuran accuracy yang setara.
- RSS sampled setiap 50 ms selama pengukuran, tidak mencakup puncak singkat atau layanan OS di luar tree; shared pages dapat dihitung ganda. CPU 100% = satu logical core. Inisialisasi dan warmup dikecualikan dari resource sampling.
- Timing adapter Vision mencakup encoding PNG; timing Paddle mencakup konversi BGR dan normalisasi result. Estimasi belum menguji thermal throttling, long-run memory, variasi 50K, atau concurrency.
- Dependency lock khusus environment macOS ARM64/Python 3.11 ini; bukan bukti kompatibilitas seluruh versi macOS. Jangan meng-upgrade dependency tanpa menjalankan ulang integration test.
- Source code dan report lokal tidak mengaktifkan FileVault secara otomatis. Operator wajib memastikan FileVault/volume terenkripsi, directory non-cloud-sync, permission 700 untuk dataset/output dan dasar pemrosesan yang sah.

## 11. Checklist Definition of Done

- [x] Struktur project modular tersedia
- [x] Virtual environment Python 3.11 native macOS ARM64 berhasil dibuat
- [x] Dependency berhasil dipasang dan pip check bersih
- [x] Environment doctor berhasil dijalankan dan hardware dideteksi
- [x] PaddleOCR membaca satu gambar sintetis
- [x] Apple Vision membaca satu gambar sintetis
- [x] Standardized OCRResult untuk kedua engine tersedia
- [x] Benchmark CLI empat profil berjalan
- [x] Enam format/file report dihasilkan per run
- [x] Accuracy evaluation mendukung ground truth dan N/A tanpa anotasi
- [x] Estimasi waktu 50.000 gambar dihitung dari pengukuran aktual
- [x] 22 unit test dan 4 native integration test lulus
- [x] README berisi instalasi, OCR, benchmark dan privacy
- [x] Tidak ada data pribadi nasabah pada repository/log; hanya fixture fiktif
- [x] OCR berjalan setelah provisioning dengan network proses diblokir
- [ ] Benchmark representatif 100 KTP sah dengan anotasi manual nyata (data belum tersedia).
- [ ] Pemilihan engine utama/fallback final berdasarkan dataset representatif.

## 12. Rekomendasi engine berdasarkan bukti saat ini

Pada baseline sintetis ini, Vision Accurate dan Paddle Server sama-sama mendapat NIK/nama exact 100%; Vision Accurate memiliki CER terendah (0,0173) dan lebih cepat. Vision Fast paling cepat dan RSS process tree paling rendah, tetapi NIK exact 62,5% membuatnya tidak layak dipilih hanya berdasarkan kecepatan. Kandidat eksplorasi accuracy/performance adalah Vision Accurate; Paddle Server menjadi kandidat fallback baseline. Pada preprocessing, kandidat fallback berubah menjadi Paddle Mobile karena skor nama. Ini menunjukkan keputusan sensitif terhadap sampel dan konfigurasi.

Engine utama belum ditentukan. Prioritaskan pengujian NIK dan nama pada 100 KTP berizin, audit hasil matcher, lalu nilai primary/fallback. Perbandingan resource hanya berlaku untuk process tree yang terukur; bukan keseluruhan resource native OS.

## 13. Readiness Tahap 1

Fondasi kode dan alat benchmark siap dipakai untuk validasi dataset representatif secara lokal. Keputusan engine dan kebutuhan Tahap 1 harus menunggu evaluasi berizin tersebut serta persetujuan eksplisit pengguna. Pekerjaan berhenti pada Tahap 0; tidak ada implementasi Tahap 1.
