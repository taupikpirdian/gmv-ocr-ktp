# Laporan Tahap 2 — Data Validation & Confidence Scoring

Verifikasi 15 Desember 2026. Source Tahap 2 selesai dan teruji lokal. Calibration dan production acceptance menggunakan KTP sah masih pending. Tidak ada implementasi Tahap 3 atau pemrosesan 50.000 gambar.

## 1. Existing project analysis

Existing OCR engine, normalization, KTPParser, KTPData, ExtractionResult, field confidence, warnings/status, CLI, evaluation, tests, dependency lock serta laporan Tahap 0–1 dianalisis. Tahap 1 DoD source terpenuhi: baseline aktual sebelum perubahan 68 unit/regression test lulus; Vision Accurate/id-ID dan integration sebelumnya tersedia tanpa Paddle. File input nasabah tidak dibaca; pengujian memakai fixture/generator fiktif.

Komponen yang dipakai ulang: OCRResult/ExtractionResult, AppleVisionEngine, image load/EXIF/preprocessing, parser/central labels, minimum field confidence, offline guard, ground truth loader/comparison, private output writer dan CLI. Tidak ada upgrade dependency. requirements.txt, requirements.lock dan pyproject.toml tetap unchanged; fresh .venv-vision tetap tidak memiliki PaddlePaddle/PaddleOCR.

Gap kecil yang menghambat audit validation diperbaiki tanpa refactor besar: ExtractionResult membutuhkan JSON reader; parser sebelumnya menghilangkan nilai candidate konflik dan tanggal kalender invalid dari scalar output. Ditambahkan optional field_candidates untuk mempertahankan candidate teramati (termasuk tanggal numerik invalid) tanpa raw OCR dump atau pemilihan candidate. Scalar/warning Tahap 1 tetap sesuai semantics lama. Tanggal invalid dari JSON boleh tetap string untuk diagnosis non-destruktif.

## 2. Summary implementasi

Added BaseValidator, FieldValidator, central ValidationRules/ConfidenceRules/ReviewRules, ConfidenceScorer, QualityAssessor, ReviewClassifier dan ValidationResult. Validator murni menerima ExtractionResult, tidak memanggil OCR, network, image loader, external lookup atau database. Original extraction tetap tersedia dan tidak dimutasi; safe normalization hanya pada normalized_data.

Default CLI extract kini menjalankan Apple Vision -> parser -> validation -> review classification; extract --extraction-only memulihkan format Tahap 1. CLI validate membaca extraction JSON tanpa OCR. CLI evaluate-validation melakukan satu OCR per gambar, lalu replay extraction yang sama pada tiga threshold. CLI parse/evaluate-parser dan API ExtractionPipeline.extract() dipertahankan; API baru extract_validated() tersedia.

## 3. Final project structure

```text
src/ktp_extractor/
├── cli.py, config.py, pipeline.py
├── engines/, parsers/, processors/  (existing, dipakai ulang)
├── models/{ocr_result,ktp_data,extraction_result,validation_result}.py
├── validators/
│   ├── __init__.py, base.py, ktp_validator.py, field_validator.py
│   ├── validation_rules.py, confidence_scorer.py, quality_assessor.py
│   └── review_classifier.py
├── evaluation/{runner,validation_evaluator}.py
└── utils/{storage,offline,hardware,logger}.py
scripts/create_phase2_dataset.py
 tests/ (conftest + field/validator/confidence/quality/review/CLI/evaluation + regressions)
docs/{DATA_VALIDATION.md,validation.schema.json,PHASE_2_REPORT.md,...reports historis}
output/validation/{validation_summary.json,validation_summary.csv,field_validation.csv,
                   threshold_comparison.csv,review_reason_summary.csv,validation_report.md}
```

Root output/validation berisi evaluasi stress fixtures; subdirectory native berisi evaluasi image Vision aktual; no-ground-truth membuktikan N/A tanpa anotasi. Semua dataset dan output lokal ignored Git.

## 4. Daftar file baru dan perubahan

Diubah:

- `README.md`
- `config.example.json`
- `docs/extraction.schema.json`
- `scripts/setup.sh`
- `src/ktp_extractor/cli.py`
- `src/ktp_extractor/config.py`
- `src/ktp_extractor/models/extraction_result.py`
- `src/ktp_extractor/models/ktp_data.py`
- `src/ktp_extractor/parsers/ktp_parser.py`
- `src/ktp_extractor/pipeline.py`
- `src/ktp_extractor/utils/storage.py`
- `tests/test_vision_extraction.py`

Baru:

- `docs/DATA_VALIDATION.md`
- `docs/PHASE_2_REPORT.md`
- `docs/validation.schema.json`
- `scripts/create_phase2_dataset.py`
- `src/ktp_extractor/evaluation/validation_evaluator.py`
- `src/ktp_extractor/models/validation_result.py`
- `src/ktp_extractor/validators/__init__.py`
- `src/ktp_extractor/validators/base.py`
- `src/ktp_extractor/validators/confidence_scorer.py`
- `src/ktp_extractor/validators/field_validator.py`
- `src/ktp_extractor/validators/ktp_validator.py`
- `src/ktp_extractor/validators/quality_assessor.py`
- `src/ktp_extractor/validators/review_classifier.py`
- `src/ktp_extractor/validators/validation_rules.py`
- `tests/conftest.py`
- `tests/test_confidence_scorer.py`
- `tests/test_field_validator.py`
- `tests/test_ktp_validator.py`
- `tests/test_quality_assessor.py`
- `tests/test_review_classifier.py`
- `tests/test_validation_cli.py`
- `tests/test_validation_evaluation.py`

Artifacts lokal: 16 extraction stress fixtures fiktif beserta label independen; tiga set enam report; augmented extraction/validation JSON fiktif. Dokumen Tahap 0–1 tidak diubah.

## 5. Validation architecture

KTPValidator mengoordinasikan field rules, metadata source/warnings, confidence, completeness/quality, dan deterministic review. ValidationResult mereferensikan original ExtractionResult. Serializer mempertahankan data/status/warnings/candidates/confidence serta menambah validation metadata. Original timing tersimpan extraction_timing; validasi ulang tidak menambahkan validation lama berulang kali.

CLI default terminal hanya ID anonim, type/OCR/extraction/validation/human status, counts, reason codes dan duration. Structured values hanya disimpan via --output eksplisit, permission 600 dalam directory 700, overwrite hanya --overwrite. Input image/extraction/ground truth tidak boleh diganti sebagai output. Serialization menolak NaN.

Blueprint, status, issues dan denominator lengkap: docs/DATA_VALIDATION.md. Schema extraction lama diperluas hanya untuk optional candidates; augmented payload mempunyai validation_schema_version=1.0 dan schema tersendiri pada docs/validation.schema.json.

## 6. Supported validation rules

| Field | Pemeriksaan/normalisasi |
|---|---|
| NIK | String, 16 ASCII digit, length/non-numeric/missing/conflict; leading zero utuh; tidak repair/decode/lookup |
| Nama | Ada huruf Unicode, tidak numerik/simbol saja, tidak control/label contamination; nama pendek, gelar, apostrof, hyphen dan meaningful spaces dipertahankan |
| Tempat lahir | Non-empty string/control check; tidak wajib master wilayah dan lokasi asing diterima |
| Tanggal lahir | Date/ISO lengkap, kalender/leap year, future terhadap injected reference date, invalid/incomplete/ambiguous; tidak infer umur atau tanggal dari NIK |
| Gender | Canonical LAKI-LAKI/PEREMPUAN yang jelas; unknown tetap candidate/ambiguous |
| Alamat | Bukan label saja, tidak control/label contamination, multiline dipertahankan; tanpa geocoding |
| RT/RW | String digit diperiksa terpisah, tanpa padding/fixed length; sisi missing tetap null |
| Wilayah/pekerjaan | Struktur text dasar, nilai teramati utuh tanpa external mapping/master/enrichment |
| Nationality | Canonical WNI/WNA bila jelas; unknown tidak ditebak |
| Optional lain | Unchecked saat tidak ada rule relevan; tidak dianggap berhasil diperiksa |

Field status mutually exclusive: valid, invalid, missing, ambiguous, unchecked. Tidak menghapus candidate invalid, mengganti O/I/S dengan digit, menambah digit atau memilih candidate dengan confidence tertinggi. Parser-retained invalid calendar date dapat didiagnosis INVALID_CALENDAR_DATE walaupun scalar date null.

## 7. Confidence scoring methodology

OCR confidence berasal dari ExtractionResult/Tahap 1. Native profile memakai confidence Vision aktual; score pada stress corpus dinyatakan simulated fixture input, bukan hasil engine. Kategori awal high>=0.95, medium>=0.80, low<0.80, unknown bila tidak tersedia/unusable. Priority review minimum default 0.90 adalah threshold terpisah dan belum terkalibrasi.

Indikator tidak dicampur sebagai probabilitas: mean available OCR confidence, minimum priority confidence (null bila satu prioritas tidak tersedia), matching quality dari parser, priority/overall completeness, dan valid/(valid+invalid+ambiguous). Quality juga menyertakan invalid/ambiguous/low/unknown fields dan warning/error information. Tidak ada heuristic aggregate score yang diklaim probabilitas.

Format invalid tetap invalid walaupun score 1.0. Low/unknown NIK confidence meminta review meskipun average field lain tinggi. Missing/ambiguous-null tidak diberi 0 atau 1 buatan. Counts, completeness dan status dihitung ulang dari source yang nyata, tidak mengandalkan stale missing_fields pada input.

## 8. Review classification rules

Precedence: FAILED (image/OCR/empty/parser/validation process failure) -> UNSUPPORTED (explicit non-KTP) -> NEEDS_REVIEW (unknown document/OCR, priority missing/invalid/ambiguous/unchecked/low/unknown confidence, critical/unresolved warnings, configured optional issues) -> READY.

Optional missing tidak FAILED dan default tidak meminta review. Optional invalid/ambiguous default meminta review; waiver optional configurable. Lima syarat inti READY tidak boleh dinonaktifkan melalui flag false; mengubah scope dilakukan lewat priority_fields dan threshold. Priority fields disabled pada extraction tetap dianggap unavailable untuk keputusan review, tanpa menambah field nonaktif ke JSON data/field_results.

READY adalah automated disposition sesuai pemeriksaan dasar, bukan validasi Dukcapil/kebenaran identitas/approval import GMV. Human verification selalu unreviewed. Priority field bukan aturan mandatory master nasabah. Tidak ada UI, queue atau workflow human verification pada tahap ini.

## 9. Contoh JSON fiktif

Cuplikan hasil aktual validasi ulang output native dari document fiktif Tahap 1. Data, warnings, candidate maps, full field_results dan policy tidak ditampilkan agar ringkas; semuanya tersedia pada augmented JSON opt-in. Angka berikut berasal source asli dan pengukuran aktual, bukan contoh confidence/timing yang dikarang. Revalidation memakai recorded extraction time + validation baru, bukan OCR ulang.

```json
{
  "schema_version": "1.0",
  "validation_schema_version": "1.0",
  "image_id": "image_892132d4db92",
  "document_type": "ktp",
  "engine": "apple-vision",
  "profile": "accurate",
  "extraction_status": "extracted",
  "validation_status": "READY",
  "human_verification_status": "unreviewed",
  "quality": {
    "document_type": "ktp",
    "ocr_success": true,
    "priority_field_completeness": 1.0,
    "overall_field_completeness": 1.0,
    "present_fields": 14,
    "missing_value_fields": 0,
    "priority_fields": [
      "nik",
      "nama_lengkap"
    ],
    "average_ocr_confidence": 1.0,
    "known_confidence_fields": 14,
    "minimum_priority_field_confidence": 1.0,
    "validation_quality": 1.0,
    "checkable_fields": 14,
    "invalid_fields": [],
    "ambiguous_fields": [],
    "low_confidence_fields": [],
    "unknown_confidence_fields": [],
    "priority_fields_below_review_minimum": [],
    "field_matching_quality_counts": {
      "exact": 14,
      "normalized": 0,
      "regex": 0,
      "spatial": 0,
      "fuzzy": 0,
      "ambiguous": 0,
      "unknown": 0
    },
    "parser_error": false,
    "critical_warning_codes": []
  },
  "summary": {
    "enabled_fields": 14,
    "valid_fields": 14,
    "invalid_fields": 0,
    "missing_fields": 0,
    "ambiguous_fields": 0,
    "unchecked_fields": 0
  },
  "review_reasons": [],
  "timing": {
    "image_loading_ms": 11.264083004789427,
    "preprocessing_ms": 1.6389590018661693,
    "initialization_ms": 250.25337499391753,
    "ocr_ms": 328.3019999944372,
    "parser_ms": 1.3252499920781702,
    "total_ms": 593.0904590059072,
    "validation_ms": 0.2883749984903261
  },
  "field_results": {
    "nik": {
      "status": "valid",
      "ocr_confidence": 1.0,
      "confidence_category": "high",
      "field_matching_quality": {
        "category": "exact",
        "strategies": [
          "exact"
        ],
        "label_similarity": null
      },
      "issues": []
    },
    "nama_lengkap": {
      "status": "valid",
      "ocr_confidence": 1.0,
      "confidence_category": "high",
      "field_matching_quality": {
        "category": "exact",
        "strategies": [
          "exact"
        ],
        "label_similarity": null
      },
      "issues": []
    }
  }
}
```

## 10. Hasil automated testing aktual

Command: make test VENV=.venv-vision. Hasil terakhir: **159 passed, 7 integration/legacy deselected, 0.72 s**. Dua warning deprecated Click dari Typer lama, nonfatal; dependency tidak di-upgrade.

Mencakup seluruh kategori yang diminta: NIK valid/short/long/ambiguous/missing/non-string/non-ASCII, nama valid/missing/gelar/punctuation/label/control/pendek, date/leap/calendar/future/incomplete/ambiguous, RT/RW leading zero/separate missing, optional missing, unknown/low confidence, high-confidence invalid data, retained conflicting candidates, empat review states/precedence, configurable threshold, completeness/counts, FA/FR denominator, missing-positive errors, partial/no GT, serialization, non-destructive state, safe errors/masking, CLI validate tanpa OCR, default extract integration serta legacy-format opt-out.

Unit evaluation membuktikan bahwa unknown/partial GT tidak dipromosikan sebagai benar. Stress fixture helper memakai authored fictional data; tidak memakai data nasabah. Candidate date retention, unresolved source warning dan assessor exception handling mempunyai regression tests.

## 11. Hasil regression testing aktual

Baseline sebelum perubahan: 68 unit/regression test Tahap 0–1 lulus. Semua tetap lulus bersama test Tahap 2 dalam total 159. Native dengan network proses diblokir: **3 passed, 163 deselected, 0.98 s**; mencakup dua mode language correction Tahap 1 dan ekstraksi+validasi Tahap 2.

```sh
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv-vision/bin/python -m pytest -m 'integration and not legacy' -q
```

CLI extract default menghasilkan status READY, 14 valid fields, human unreviewed dan augmented JSON fiktif. CLI validate berhasil tanpa OCR, image_id tetap dapat dikaitkan ke extraction. Existing parse/evaluate-parser dan ExtractionPipeline.extract() tetap tersedia. pip check: No broken requirements found; Python compilation/git diff --check bersih.

## 12. Validation performance benchmark

Microbenchmark source final: satu authored fictional ExtractionResult diulang 1000 kali, bukan 1000 dokumen KTP berbeda. External perf_counter mengukur seluruh call validate(): mean **0.1186 ms**, P95 **0.1288 ms**, maximum **0.4900 ms**. Source state tetap identik; tambahan OCR 0.

Target overhead <20 ms terpenuhi pada pengukuran sintetis ini, bukan jaminan seluruh workload produksi. Tidak ada additional model, database, worker atau network request pada validator. Native end-to-end berikut memakai delapan gambar fiktif (tujuh KTP, satu invoice), satu OCR/gambar dan reuse extraction di tiga policy:

| Metric native | Relaxed | Balanced | Strict |
|---|---:|---:|---:|
| Mean validation ms | 0.1726 | 0.1300 | 0.1249 |
| P95 validation ms | 0.2981 | 0.1518 | 0.1394 |
| Mean end-to-end ms | 215.6386 | 215.5960 | 215.5910 |

End-to-end = measured extraction (termasuk first initialization) + current validation. Startup CLI, serialization/report writing tidak dimasukkan. Seluruh profile menggunakan extraction timing yang sama; tidak ada tiga OCR untuk satu gambar. Timing difference antarprofile bukan bukti threshold tertentu mempercepat engine. CPU/cache/initialization memengaruhi perbandingan lintas run Tahap 1–2; jangan menisbatkan selisih OCR latency ke overhead validator.

## 13. Threshold comparison

### A. Authored stress corpus: 16 extraction fixtures

Confidence pada corpus ini adalah simulated test inputs (0.85/0.92/0.99/unknown), bukan confidence Vision aktual atau calibration data. Ground truth adalah independent authored values, termasuk known missing optional dan known non-KTP. Evaluasi menggunakan reference date 2026-12-15. Seluruh angka di bawah adalah perhitungan aktual atas fixture tersebut.

| Metric | Relaxed | Balanced | Strict |
|---|---:|---:|---:|---:|
| Priority minimum | 0.80 | 0.90 | 0.95 |
| READY rate | 37.50% | 25.00% | 18.75% |
| NEEDS_REVIEW rate | 50.00% | 62.50% | 68.75% |
| FAILED rate | 6.25% | 6.25% | 6.25% |
| UNSUPPORTED rate | 6.25% | 6.25% | 6.25% |
| False acceptance rate | 20.00% | 10.00% | 10.00% |
| False review rate | 16.67% | 33.33% | 50.00% |
| Error detection rate | 80.00% | 90.00% | 90.00% |
| Accuracy READY | 66.67% | 75.00% | 66.67% |
| NIK accuracy READY | 100.00% | 100.00% | 100.00% |
| Nama accuracy READY | 66.67% | 75.00% | 66.67% |

Pada corpus ini known-incorrect=10, known-correct=6 untuk semua profile. Relaxed membiarkan 2/10 known errors READY; Balanced/Strict membiarkan 1/10. False review masing-masing 1/6, 2/6, 3/6. Tidak memilih threshold produksi dari rasio ini.

### B. Native Vision: delapan image fiktif

| Metric | Relaxed | Balanced | Strict |
|---|---:|---:|---:|---:|
| READY rate | 87.50% | 87.50% | 87.50% |
| NEEDS_REVIEW rate | 0.00% | 0.00% | 0.00% |
| UNSUPPORTED rate | 12.50% | 12.50% | 12.50% |
| Accuracy READY | 71.43% | 71.43% | 71.43% |
| False acceptance rate | 100.00% | 100.00% | 100.00% |
| False review rate | 0.00% | 0.00% | 0.00% |
| Error detection rate | 0.00% | 0.00% | 0.00% |
| NIK accuracy READY | 100.00% | 100.00% | 100.00% |
| Nama accuracy READY | 100.00% | 100.00% | 100.00% |

**Batas penting:** dua alamat salah masih format-valid dan high-confidence, sehingga READY pada seluruh threshold. Known-incorrect=2 dan keduanya lolos: false acceptance=2/2=100%, bukan 100% dari seluruh READY. READY correctness=5/7=71,43%; NIK/nama READY 100%. Correct known documents=6 (lima KTP dan satu invoice ditolak benar); false review=0/6. Tidak ada threshold pada run ini yang membedakan dua kesalahan alamat tersebut. READY tidak boleh diperlakukan sebagai identity correctness atau izin import otomatis.

Denominator: FA=incorrect READY/known incorrect; FR=correct NEEDS_REVIEW/known correct; error detection=incorrect non-READY/known incorrect; READY accuracy=correct READY/READY with known correctness. Complete enabled+priority annotations dan known type diperlukan untuk menyebut dokumen correct. Partial all-matching/no GT tetap unknown; known mismatch termasuk missing GT-positive sudah cukup untuk incorrect. Priority accuracy adalah joint match atas dokumen dengan seluruh priority annotations. Field validation/missing/ambiguity rates memakai seluruh enabled-field occurrences. Detail counts/denominators disimpan JSON, tanpa nilai identitas.

Without-GT smoke evaluation berhasil pada dua extraction fixtures; accuracy/FA/FR/READY accuracy null/blank/N/A. Tidak pernah menganggap data tanpa anotasi benar. Konfigurasi terbaik tidak ditentukan berdasarkan jumlah READY atau confidence saja.

## 14. Estimated manual review volume

| Corpus / profile | NEEDS_REVIEW observed | Ekstrapolasi review 50K |
|---|---:|---:|
| Stress simulated scores / Relaxed | 8/16 | 25,000 |
| Stress simulated scores / Balanced | 10/16 | 31,250 |
| Stress simulated scores / Strict | 11/16 | 34,375 |
| Native synthetic images / Relaxed | 0/8 | 0 |
| Native synthetic images / Balanced | 0/8 | 0 |
| Native synthetic images / Strict | 0/8 | 0 |

Formula 50.000 × NEEDS_REVIEW count / total documents; FAILED/UNSUPPORTED terpisah. Ini ekstrapolasi, bukan hasil memproses 50.000, bukan prediksi kebutuhan operator produksi. Zero pada native corpus tidak berarti review manusia tidak diperlukan: dua alamat salah justru lolos READY. Stress corpus sengaja mengandung errors dan confidence simulasi, sehingga persentase tidak mewakili distribusi nasabah GMV.

## 15. Known issues dan limitations

- Real-data calibration dan production acceptance pending. Gunakan dataset berizin lokal, dan pisahkan selection/calibration dengan final holdout bila memungkinkan, sebelum batch 50.000.
- Format/control/label checks tidak mendeteksi semua typo atau identity errors yang tampak wajar; native high-confidence address errors membuktikan keterbatasan tersebut.
- Raw Vision confidence bukan probability calibrated. Threshold kategori maupun review minimum adalah initial configuration. Default Balanced 0.90 dipertahankan sebagai heuristic awal, bukan rekomendasi produksi.
- Optional missing dapat tetap READY sesuai konfigurasi; READY bukan completeness requirement master nasabah GMV. Jika optional issue harus di-review, aktifkan policy terkait.
- Field tanpa rule khusus ditandai unchecked. Jika field itu dijadikan priority, status meminta review, tidak mengklaim valid.
- Historical conflict files tanpa nilai candidate tidak dapat dipulihkan; hanya metadata ambiguity yang dapat dipertahankan. Tidak melakukan OCR ulang/guessing untuk recovery.
- Label-contamination heuristics, parser layout/box fallback dan format dasar dapat menimbulkan false review atau melewatkan contamination tertentu. Tidak memakai external dictionaries/master wilayah.
- Image blur/brightness metrics optional tidak ditambahkan. LOW_IMAGE_QUALITY hanya vocabulary, tidak dibuat nilainya atau dipakai menolak data tanpa evidence.
- Average end-to-end pada JSON stress corpus N/A karena tidak ada actual recorded OCR total; tidak membuat simulated OCR duration. Recorded timing JSON lain bukan pengukuran engine baru.
- Human verification, queue, persistent batch state, deduplication, database, dashboard, export massal dan Laravel integration belum diimplementasikan.

## 16. Security verification

- Offline guard dan native deny-network tests/evaluation berhasil. Validation-only CLI dan JSON evaluation tidak membuat engine atau menjalankan OCR; extra threshold OCR=0.
- Tidak ada external OCR/identity API, lookup Dukcapil, enrichment, facial recognition, model training, data download KTP asli atau dependency baru.
- Source extraction state tetap identik setelah validator/microbenchmark; invalid candidates/date asli dipertahankan, normalisasi terpisah. Input image/OCR/GT tidak ditimpa.
- Actual output/report file modes 600 dan directory modes 700 diverifikasi. Existing overwrite memerlukan --overwrite, symlink output ditolak, nama file anonim. Setup menambahkan output/validation dengan pembatasan yang sama.
- Enam report pada masing-masing root/native/no-ground-truth diperiksa tanpa nilai NIK/nama, raw OCR atau filename input. Hanya aggregate metrics/counts/reason codes; tidak ada data nasabah yang diproses.
- CLI/exception unit tests membuktikan raw values/path/traceback tidak muncul. Issue messages berasal static catalog dan field whitelist, bukan interpolasi data pribadi.
- .gitignore dan dependency lock tetap aman: data/output/cache/env ignored, default runtime no Paddle. FileVault/local encrypted non-cloud-sync storage tetap kewajiban operator; status FileVault tidak diubah atau diasumsikan verified.

## 17. Definition of Done checklist

- [x] Existing Apple Vision Accurate/id-ID pipeline tetap berjalan
- [x] Existing KTP Parser dan regression tests tetap berjalan
- [x] Validation modules dan BaseValidator tersedia
- [x] Priority dan optional field validation tersedia
- [x] Confidence classification dan configurable thresholds tersedia
- [x] Review classification READY/NEEDS_REVIEW/FAILED/UNSUPPORTED tersedia
- [x] Automated validation terpisah dari human verification unreviewed
- [x] ValidationResult dan JSON schema tersedia
- [x] Validation non-destruktif, normalized data terpisah, candidate evidence dipertahankan
- [x] CLI validate tanpa OCR berhasil
- [x] Default CLI extract terintegrasi validation; backward opt-out tersedia
- [x] Validation evaluation dan enam aggregate report tersedia
- [x] Threshold comparison memakai extraction yang sama tanpa OCR ulang
- [x] 159 unit/regression tests lulus
- [x] 3 native integration tests lulus dengan network proses diblokir
- [x] Validation overhead diukur aktual <20 ms pada fixture teruji
- [x] Tidak ada raw identity application logs, network API, DB, additional model atau dependency upgrade
- [x] README/DATA_VALIDATION/PHASE_2_REPORT tersedia
- [ ] Real-data calibration dan production threshold: pending.
- [ ] Production acceptance dataset berizin sebelum batch 50.000: pending.

## 18. Readiness untuk Tahap 3

API validation ringan, deterministic review result, safe serialization dan bounded evaluator siap dipakai sebagai fondasi Tahap 3. Ini readiness source/interface, bukan persetujuan produksi atau klaim threshold optimal. Data nyata, calibration/holdout dan acceptance tetap dilakukan operator secara lokal tanpa memberikan KTP kepada coding agent. Tidak ada batch processor/queue/database/worker production yang dibuat. Pekerjaan berhenti pada Tahap 2; Tahap 3 memerlukan persetujuan pengguna berikutnya.
