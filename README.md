# ktp-batch-extractor — Tahap 1

Ekstraksi KTP lokal dengan Apple Vision **Accurate**, bahasa **id-ID**, Python 3.11 dan macOS ARM64 native. Language correction default aktif. Parser menerima OCRResult dan tidak melakukan OCR ulang. Tidak ada database, dashboard, worker paralel, fallback OCR, API eksternal atau batch produksi.

```sh
make setup
source .venv/bin/activate
make doctor
make test
```

Python 3.11 native harus tersedia; gunakan `make setup PYTHON=/path/to/python3.11` bila perlu. Setup memeriksa arsitektur/Rosetta, memasang versi dalam requirements.lock, kemudian package editable dan pip check. Versi PyObjC 11.1 dan dependency preprocessing Tahap 0 dipertahankan. **Tidak diperlukan PaddlePaddle, PaddleOCR, atau download model.** Instalasi memerlukan internet; ekstraksi menggunakan framework/aset Vision lokal sesudahnya.

Untuk memverifikasi migrasi tanpa paket legacy dari environment lama:

```sh
make setup VENV=.venv-vision
source .venv-vision/bin/activate
make test VENV=.venv-vision
```

```sh
python -m ktp_extractor.cli extract --image data/samples/sample_001.jpg
python -m ktp_extractor.cli extract --image data/samples/sample_001.jpg --output output/extraction/image_0001.json
python -m ktp_extractor.cli parse --input tests/fixtures/complete_ktp.json
python -m ktp_extractor.cli evaluate-parser --input data/samples --ground-truth data/ground_truth/labels.json --limit 100
```

Terminal hanya menampilkan ID anonim, document/OCR/extraction status, jumlah field/missing, warning codes dan waktu. Nilai identitas tidak dicetak. JSON terstruktur hanya disimpan bila `--output` diberikan. Existing output tidak ditimpa; gunakan `--overwrite` secara eksplisit. Gunakan nama file anonim, bukan NIK/nama. Nama berisi 16 digit atau nilai NIK/nama yang cocok akan ditolak.

Default extraction fields: nik, nama_lengkap, tempat_lahir, tanggal_lahir, jenis_kelamin, alamat, rt, rw, kelurahan_desa, kecamatan, kabupaten_kota, provinsi, pekerjaan, kewarganegaraan. Field opsional: golongan_darah, agama, status_perkawinan, berlaku_hingga. Field nonaktif tidak disertakan dalam data, confidence dan provenance JSON. NIK/RT/RW berupa string; tanggal berupa ISO. Field tidak terbaca bernilai null. NIK tidak digunakan untuk menurunkan tanggal, gender atau wilayah.

```sh
python -m ktp_extractor.cli extract --image data/samples/sample_001.jpg --config config.example.json
python -m ktp_extractor.cli extract --image data/samples/sample_001.jpg --fields nik,nama_lengkap
python -m ktp_extractor.cli extract --image data/samples/sample_001.jpg --no-language-correction
```

[config.example.json](config.example.json) adalah konfigurasi JSON eksplisit; `.env` tidak dimuat otomatis. Preprocessing memakai format Tahap 0: orientation=true, grayscale=false, contrast=1, denoise=false, sharpen=false. Engine/profile/language/offline extraction dikunci ke apple-vision/accurate/id-ID/true. Jika id-ID tidak tersedia pada OS, aplikasi memberi OCR_ERROR; tidak memilih bahasa atau engine lain. `doctor` memeriksa dukungan tersebut tanpa mewajibkan Paddle.

Evaluasi dibatasi 100 gambar, satu proses, satu OCR per gambar per kondisi correction off/on, urutan nama file identik. Ground truth opsional; accuracy tanpa anotasi menjadi N/A. Format labels.json tetap array Tahap 0; alias `nama` dipetakan ke `nama_lengkap`. Tambahkan document_type bila terverifikasi (`ktp`/`non_ktp`), transkripsi manual berbaris pada `transcription`, atau `manual_ocr_result` untuk audit parser dengan layout manual. Field yang tidak dianotasi tidak dinilai; null eksplisit berarti field diketahui tidak ada. Missing value dengan anotasi positif dihitung salah.

Report agregat di output/evaluation: parser_summary.json, field_accuracy.csv, error_summary.csv, evaluation_report.md. Tidak menyimpan nilai prediksi/ground truth, raw OCR atau nama file input. `--output` pada evaluate-parser memilih direktori report; `--overwrite` diperlukan untuk mengganti report yang sudah ada. Report ini berbeda dari structured JSON identitas yang hanya disimpan saat extract/parse memakai --output.

```sh
# Seluruh data generator berikut fiktif, bukan KTP nasabah.
python scripts/create_phase1_dataset.py
python -m ktp_extractor.cli evaluate-parser --input data/synthetic/phase1 --ground-truth data/synthetic/phase1/labels.json --limit 8
RUN_OCR_INTEGRATION=1 python -m pytest -m 'integration and not legacy' -q
# Verifikasi native dengan jaringan proses diblokir macOS:
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' python -m pytest -m 'integration and not legacy' -q
```

Simpan input/output pada volume lokal terenkripsi FileVault, di luar iCloud/Dropbox/Google Drive. Setup membatasi directory input/output ke 700; file output ke 600. Untuk input di luar directory standar, operator harus membatasi permission sendiri. Jangan memberikan data KTP asli kepada coding agent, menaruhnya di terminal/attachment, repository atau log. Offline guard Python dipertahankan; native integration dan evaluasi berhasil dengan network proses diblokir. Audit guard bukan pengganti firewall OS untuk seluruh framework/service native.

Prioritas NIK/nama adalah indikator kelengkapan OCR, bukan aturan master nasabah GMV. Status extracted tidak memverifikasi keaslian identitas atau mengizinkan import otomatis. Confidence berasal dari OCR, bukan accuracy. Validasi KTP nyata berizin tetap menjadi acceptance gate sebelum produksi; source parser Tahap 1 dapat selesai tanpa mengirim dataset tersebut ke agent.

Detail algoritma, status, schema dan batasan: [KTP_PARSER.md](docs/KTP_PARSER.md), [JSON schema](docs/extraction.schema.json). Hasil aktual dan checklist: [PHASE_1_REPORT.md](docs/PHASE_1_REPORT.md).

Tahap 0 dipertahankan di [PHASE_0_REPORT.md](docs/PHASE_0_REPORT.md), docs/BENCHMARK.md, source benchmark/Paddle dan CLI `python -m ktp_extractor.legacy_cli`. Untuk eksperimen historis terpisah: pasang requirements-legacy.lock pada environment terpisah (`pip install --no-deps -r requirements-legacy.lock`), install package editable, provision model dengan scripts/download_models.py. `RUN_LEGACY_INTEGRATION=1` mengaktifkan test legacy; tidak dijalankan dalam test native Tahap 1. Legacy bukan fallback extraction. Tidak ada implementasi Tahap 2.
