# ktp-batch-extractor — Tahap 0

Standalone OCR dan benchmark lokal pada macOS ARM64, Python 3.11. Tidak ada database, dashboard, parser KTP produksi, atau pemrosesan 50.000 gambar. Engine utama belum ditetapkan.

```sh
# Pastikan Python 3.11 native terpasang; tidak menggunakan Rosetta.
make setup PYTHON=/path/to/python3.11
source .venv/bin/activate
make doctor
make download-models
make test
RUN_OCR_INTEGRATION=1 python -m pytest -m integration -q
```

Setup memeriksa macOS, ARM64, versi Python dan Rosetta; membuat virtual environment; memasang `requirements.lock` dan package editable. Dependency dan model memerlukan internet hanya saat provisioning. Cache model berada di `models/`. Untuk komponen orientasi/unwarping opsional: `sh scripts/download_models.sh --optional`. Jangan menjalankan provisioning bersamaan dengan OCR atau benchmark. Versi dependency langsung berada di `requirements.txt`, versi transitif hasil instalasi di `requirements.lock`.

```sh
python -m ktp_extractor.cli scan --engine paddleocr --profile mobile --image data/samples/sample_001.jpg
python -m ktp_extractor.cli scan --engine apple-vision --profile accurate --image data/samples/sample_001.jpg
python -m ktp_extractor.cli benchmark --engine all --input data/samples --limit 100
python -m ktp_extractor.cli benchmark --engine all --input data/samples --ground-truth data/ground_truth/labels.json --limit 100
```

`scan` hanya menampilkan status, jumlah baris dan waktu. Penyimpanan raw result harus eksplisit: `--include-text --output output/scan.json`; tidak pernah ditampilkan ke terminal. Result berisi teks, confidence engine (atau null), dan bounding box empat titik dalam pixel dengan origin kiri atas. Koordinat merujuk gambar setelah normalisasi EXIF/preprocessing, bukan pixel file sebelum rotasi. Bila transformasi dokumen Paddle diaktifkan, koordinat merujuk gambar hasil transformasi internal; `coordinate_space` dan `image_size` menyatakan frame ini. Pemetaan balik hasil unwarping ke file sumber di luar scope. Scan gagal atau benchmark dengan kegagalan menghasilkan exit code 1; benchmark tetap menulis report dan melanjutkan gambar/profil lain.

Empat profil: Paddle Mobile = `PP-OCRv5_mobile_det` + `latin_PP-OCRv5_mobile_rec`; Paddle Server = `PP-OCRv5_server_det` + recognition Latin yang sama. Ini bukan server recognizer Mandarin/Inggris. Apple Vision memakai Fast/Accurate dan mendeteksi bahasa untuk masing-masing profil saat runtime: Indonesia jika tersedia, lalu Inggris, lalu bahasa pertama yang tersedia. `doctor` menampilkan bahasa yang dipilih. Tidak ada klaim penggunaan GPU/ANE.

Default benchmark: satu worker, profil dalam proses terpisah, urutan nama file yang sama, satu warmup dan tiga pengulangan. File JPG/JPEG/PNG di tingkat pertama input saja. Maksimal 100 gambar agar Tahap 0 tidak menjadi batch produksi. Tidak ada upscaling atau peningkatan gambar pada baseline; EXIF dinormalisasi untuk kedua engine. `--no-orientation` menonaktifkan normalisasi EXIF. Opsi tambahan: `--resize 1200 --grayscale --contrast 1.2 --denoise --sharpen`. Gunakan directory output terpisah untuk setiap skenario agar report tidak tertimpa. Model doc orientation, unwarping dan text orientation dapat diaktifkan dengan `--doc-orientation --unwarping --text-orientation`; default nonaktif. Vision language correction default nonaktif; aktifkan dengan `--language-correction`.

```sh
# Dataset sintetis fiktif, aman untuk tes. Tidak menyerupai dataset KTP representatif.
python scripts/create_synthetic_dataset.py
python -m ktp_extractor.cli benchmark --input data/synthetic --ground-truth data/synthetic/labels.json --output output/benchmark/baseline
# Setelah baseline selesai, gambar dan urutan yang sama:
python -m ktp_extractor.cli benchmark --input data/synthetic --ground-truth data/synthetic/labels.json --contrast 1.2 --sharpen --output output/benchmark/preprocessed
```

Enam report ditulis dengan permission 600 dalam directory 700: `benchmark_summary.json`, `benchmark_summary.csv`, `benchmark_report.md`, `performance_details.csv`, `accuracy_details.csv`, `environment.json`. Report tidak menyimpan teks OCR, field hasil ekstraksi, nama file input atau path nasabah. Identifier `image_0001` mengikuti posisi urutan file dan konsisten antarmesin dalam satu run. Simpan pemetaan ke file asli sendiri secara lokal bila dibutuhkan. Default output benchmark adalah `output/benchmark/`; rerun pada path sama mengganti report.

Salin format [ground truth](docs/ground_truth.template.json) ke `data/ground_truth/labels.json` dan isi melalui verifikasi manual. Format adalah array JSON dengan filename unik. Jangan memakai output engine sebagai ground truth. Field tanggal memakai ISO `YYYY-MM-DD`. Isi `transcription` hanya bila tersedia transkripsi lengkap sesuai teks yang diuji; hilangkan atau null bila tidak ada. CER/WER menjadi N/A bila tidak tersedia; field tanpa anotasi tidak dinilai. Matcher evaluasi hanya mengenali label NIK, NAMA, TEMPAT/TGL LAHIR, ALAMAT, PEKERJAAN; alamat multiline dan variasi label kompleks perlu anotasi/perbaikan matcher untuk studi berikutnya. NIK dibandingkan persis setelah trim/normalisasi spasi tanpa perbaikan O/0 atau I/1. Confidence bukan accuracy dan tidak dapat disamakan antarmesin.

Simpan data yang sah dan telah mendapat izin di penyimpanan lokal terenkripsi FileVault, di luar iCloud/Dropbox/Google Drive. Batasi permission dengan `chmod 700 data/samples data/ground_truth output models`. Jangan memberi KTP nyata kepada coding agent, memasukkannya ke terminal, attachment, log atau repository. `.gitignore` mengecualikan dataset, label lokal, model, output dan virtual environment. Aplikasi tidak mengirim gambar atau hasil OCR ke API. Guard audit Python memblokir koneksi socket/DNS selama engine dibuat; cache model eksplisit dan pemeriksaan host dinonaktifkan. Guard ini bukan firewall untuk framework native; putuskan jaringan atau gunakan firewall lokal untuk validasi offline independen pada perangkat target. Framework Vision menggunakan aset OS lokal yang harus sudah tersedia.

Dokumentasi metodologi dan batas metrik: [BENCHMARK.md](docs/BENCHMARK.md). Implementasi dan hasil verifikasi aktual: [PHASE_0_REPORT.md](docs/PHASE_0_REPORT.md). Jalankan benchmark representatif 100 gambar berizin beserta ground truth sebelum memilih primary/fallback atau melanjutkan Tahap 1.
