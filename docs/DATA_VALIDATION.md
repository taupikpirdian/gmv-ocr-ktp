# Data Validation & Confidence Scoring — Tahap 2

## Fallback kewarganegaraan sesuai permintaan pengguna

Untuk KTP/SIM dengan OCR sukses, field kewarganegaraan aktif yang missing/invalid/ambiguous memakai nilai default WNI. Raw extraction, kandidat, confidence dan observed field status tetap asli; nilai WNI ada di normalized_data dan `field_fallbacks.kewarganegaraan={value:WNI,source:USER_DEFAULT}`. Issue `CITIZENSHIP_DEFAULTED` bersifat INFO dan tidak meminta review. Issue dari kewarganegaraan opsional tidak lagi menjadi alasan review; issue field lain tetap berlaku. Jika kewarganegaraan dikonfigurasi sebagai field prioritas eksplisit, bukti hasil baca tetap wajib untuk READY.

Nilai/kandidat WNA yang terbaca tidak ditimpa WNI, termasuk konflik WNI/WNA. Dokumen gagal/tipe tidak dikenal dan field nonaktif tidak diberi default. Mapper mengekspor WNI/ID dengan `citizenship_source=USER_DEFAULT`; nilai kewarganegaraan yang terbaca memakai OCR. Excel menampilkan sumber dan catatan fallback. Ini nilai bawaan pengguna, bukan penambahan bukti OCR atau verifikasi kewarganegaraan. `summary.json` menghitung `citizenship_defaults`.

## Arsitektur dan compatibility

Perluasan aturan pengguna menambahkan pekerjaan, kecamatan, tempat lahir, golongan darah, tempat penerbitan, agama, kelurahan/desa, status perkawinan, provinsi, dan kabupaten/kota ke `field_omissions` bila tidak jelas. Masa berlaku SIM yang tidak jelas diberi fallback dua tahun kalender dari `processing_date` (default tanggal lokal saat validator dibuat), bukan reference_date historis. Tanggal29 Februari menjadi28 Februari bila tahun tujuan tidak kabisat. Tanggal SIM yang jelas tetap, KTP tetap lifetime. Metadata fallback berisi tanggal ISO/USER_DEFAULT; `SIM_VALIDITY_DEFAULTED` tidak meminta review. Confidence, kandidat dan data asli tidak dimutasi. Tidak ada perubahan pemeriksaan NIK/nama.

Aturan output pengguna juga mengizinkan `rw`, `alamat`, `rt`, `tanggal_penerbitan`, `jenis_kelamin`, dan `tanggal_lahir` dikosongkan jika missing/invalid/ambiguous atau confidence rendah/tidak tersedia. Pengamatan asli tetap, field dicatat di `field_omissions` dan normalized_data null; issue field tersebut tidak memicu review, dan mapper tidak menambahkan EXPORT_FIELD_SUPPRESSED untuk pengosongan yang disengaja. Nilai yang jelas dipertahankan. Issue NIK/nama dan field lain tetap berlaku. `OPTIONAL_FIELD_OMITTED` bersifat INFO.

Untuk KTP dengan OCR sukses, masa berlaku bisnis selalu SEUMUR HIDUP, termasuk jika OCR masa berlaku tidak diaktifkan. `field_fallbacks.berlaku_hingga` mencatat USER_DEFAULT dan `KTP_LIFETIME_DEFAULTED` bersifat INFO. JSON memakai valid_until null/is_lifetime true; Excel menampilkan SEUMUR HIDUP. Masa berlaku SIM yang jelas tetap mengikuti pengamatan asli. Observed quality/status field tidak diubah untuk menampilkan nilai default sebagai hasil OCR.

Alur CLI extract: existing image load/EXIF/preprocess -> Apple Vision Accurate/id-ID -> existing KTPParser -> ExtractionResult -> FieldValidator -> ConfidenceScorer -> QualityAssessor -> ReviewClassifier -> ValidationResult. Request Vision diinisialisasi sekali per engine instance. Biasanya satu OCR per gambar; pola nomor SIM yang tergabung dengan masa berlaku dapat memicu satu retry area terbatas sebelum validasi (lihat KTP_PARSER.md). Validation sendiri tidak mengimpor atau memanggil engine, image loader, external lookup, database atau AI model.

`ExtractionPipeline.extract()` tetap menghasilkan ExtractionResult Tahap 1; `extract_validated()` adalah entry point lengkap. Default CLI extract memakai entry point lengkap. `--extraction-only` memulihkan output/summary parser-only. CLI parse dan evaluate-parser dipertahankan tanpa mengganti semantics historis. `validate --input` membaca extraction JSON tanpa OCR. `ExtractionResult.from_dict` membaca output Phase 1/augmented Phase 2, termasuk data scalar invalid untuk diagnosis. Valid date dari parser tetap date; string date dari JSON dapat diperiksa tanpa coercion terhadap identitas.

Gap kecil Tahap 1 diperbaiki: parser kini menyimpan kandidat yang bertentangan pada optional `field_candidates`, sementara scalar tetap null dan warning tetap ada. Kandidat tidak digabung, diperbaiki atau dipilih validator. Record historis yang hanya menyimpan MULTIPLE_FIELD_CANDIDATES tetap dianggap ambiguous; nilai yang sudah hilang pada file lama tidak dapat direkonstruksi tanpa bukti, dan tidak di-OCR ulang.

## Konfigurasi

`validators/validation_rules.py` adalah sumber kebijakan terpusat. Gunakan --config dengan file gabungan OCR/preprocessing/extraction/validation atau file rule-only untuk CLI validate. Section validation menerima priority_fields, optional_fields, confidence, review dan critical_warning_codes. Unknown keys/field names, overlap/duplicate fields, empty priorities, threshold nonfinite/out-of-range dan tipe bool yang salah ditolak.

Default priority: nik, nama_lengkap. Optional mencakup field model lainnya, dengan format validation tersedia untuk 14 field default GMV. Golongan darah/agama/status perkawinan/berlaku hingga yang diaktifkan tetapi belum memiliki aturan khusus menjadi unchecked saat berisi nilai. Missing tetap missing. Field nonaktif tidak ditambahkan ke field_results. Priority yang dinonaktifkan dalam extraction tetap missing untuk completeness/review; tidak dapat membuat READY hanya dengan menghilangkan field prioritas dari daftar enabled.

Default confidence: high .95, medium .80, priority_minimum .90. Kategori confidence tetap dicatat, tetapi `review.low_priority_field_confidence` default false: skor rendah/unknown tidak menghalangi nilai identitas valid menjadi READY. Set true untuk kebijakan confidence ketat, termasuk evaluasi perbandingan threshold. Review optional default: invalid/ambiguous/missing/low-confidence/unknown-confidence false. Semua kolom selain nama dan nomor identitas bersifat opsional; penekanan nilai opsional saat ekspor tidak mengubah READY menjadi NEEDS_REVIEW. AMBIGUOUS_LABEL pada field dengan nilai valid juga tidak meminta review. Peringatan tetap dicatat, sedangkan pemeriksaan nilai prioritas menentukan kebutuhan review. Missing/invalid/ambiguous priority dan unknown document type tetap wajib diperiksa. Ini bukan aturan mandatory master nasabah GMV. Validasi ulang hasil lama menerapkan kebijakan status tanpa OCR ulang; pemulihan label/layout memerlukan parsing/OCR ulang.

Reference date disuntikkan ke KTPValidator; default date.today() ketika instance dibuat. CLI --reference-date menerima ISO lengkap. Evaluator memakai satu reference date untuk semua threshold. Tidak ada asumsi minimal/maksimal usia.

## Field rules dan normalisasi non-destruktif

Original ExtractionResult disimpan sebagai referensi dan tidak dimutasi, termasuk value, confidence, warning, kandidat, source indices dan timing. `ValidationResult.to_dict` mempertahankan root keys/values extraction, menambahkan validation metadata. Normalisasi hanya pada normalized_data; raw nilai invalid tetap dapat diperiksa. Treat source sebagai immutable selama hasil validation digunakan; jika dikoreksi, jalankan validation baru.

- NIK harus string 16 digit ASCII. Leading zero dipertahankan. Tidak trim/join/repair karakter di validator; formatting yang sudah dilakukan parser tetap historis. Panjang/karakter invalid diberi issue. Huruf ambigu atau conflicting candidates menjadi ambiguous. Tidak mengisi digit atau decoding NIK, gender, tanggal, wilayah maupun lookup Dukcapil. Format valid bukan bukti keaslian.
- Nama memerlukan setidaknya satu huruf Unicode; satu huruf/nama pendek sah untuk rule ini. Nama numerik/simbol saja invalid. Gelar, apostrof, titik, hyphen dan internal spaces tidak diubah. Control/non-printable ditandai invalid, tidak dihapus dari original. Label contamination memakai delimiter eksplisit, bukan kata label bebas; BUDI PEKERJAAN JAYA tidak ditolak hanya karena mengandung kata pekerjaan. Tidak ada dictionary/autocorrect.
- Tempat lahir/wilayah/pekerjaan diperiksa tipe string, non-empty dan control characters. Nilai asing/baru tidak dipaksa ke master wilayah/pekerjaan. Tidak ada fuzzy external mapping/enrichment.
- Birth date: Date atau ISO YYYY-MM-DD lengkap. Kalender/leap year memakai Python date; tahun 1900 bukan leap year, 2000 leap year. Incomplete/invalid format, invalid calendar, future dan ambiguity ditandai. Hanya menggunakan nilai field lahir, tidak tanggal berlaku/penerbitan. Invalid original tetap disimpan.
- Gender hanya normalisasi lexical jelas LAKI LAKI/LAKI - LAKI/LAKI-LAKI -> LAKI-LAKI dan PEREMPUAN; unknown dipertahankan/ambiguous. Tidak infer dari nama, foto atau NIK.
- Address: NFC dan trim luar disimpan terpisah; multiline/internal whitespace dipertahankan. Newline CR/LF diperbolehkan untuk multiline; control lain dan label contamination ditandai. ALAMAT saja bukan address. Tidak memaksa format/geocoding.
- RT/RW diperiksa terpisah sebagai string digit ASCII tanpa fixed length/padding. Null pada satu sisi tetap null. Angka tidak dibuat untuk sisi yang hilang.
- Nationality: lexical WNI/WNA case-insensitive dapat dinormalisasi; nilai lain tetap kandidat asli/ambiguous, tanpa infer dari nama/tempat/NIK.

Field status precedence: explicit conflict/ambiguity lebih dulu; parser invalid evidence dengan scalar null menjadi invalid; tidak ditemukan menjadi missing; rule tidak tersedia/scope tidak diperiksa menjadi unchecked; sisanya valid/invalid menurut format. Field present yang ambigu atau invalid tidak dianggap benar karena confidence tinggi. Warning tetap dicatat. Label ambigu dan marker parser needs_review tanpa masalah nilai identitas tidak meminta review.

## Confidence dan quality

OCR confidence berasal dari field_confidence Tahap 1: minimum contributing line confidence, atau null bila tidak tersedia. Validator tidak mengarang atau mengganti confidence. Score nonnumeric/bool/nonfinite/out-of-range tidak ditafsirkan sebagai confidence; hasil assessment unknown. Scalar missing/conflicting-null tidak diberi confidence buatan meski metadata lain ada.

Kategori: high >=high; medium >=medium dan <high; low <medium; unknown null. 0 yang benar-benar disediakan tetap score 0/low, bukan unknown. Minimum priority confidence null bila satu prioritas tidak tersedia. Skor rendah/unknown hanya meminta review bila `review.low_priority_field_confidence` diaktifkan; default memakai kelengkapan/validitas nilai dan konflik kandidat.

Indikator terpisah:

- OCR: mean hanya atas score tersedia dari populated enabled fields; minimum prioritas tersedia hanya bila semua prioritas punya scalar/score.
- Matching: exact/normalized/regex/spatial/fuzzy/ambiguous/unknown dan label similarity yang benar-benar tersedia dari parser. Tidak dikalikan ke confidence sebagai probabilitas.
- Priority completeness = populated active priority fields / seluruh configured priority fields, termasuk prioritas disabled sebagai tidak tersedia.
- Overall completeness = populated scalar enabled fields / enabled fields. Whitespace-only dianggap tidak ditemukan; invalid scalar tetap populated; ambiguous-null tidak populated.
- Validation quality = valid / (valid+invalid+ambiguous), null jika denominator 0. Missing/unchecked tidak dianggap berhasil divalidasi.

Summary status counts mutually exclusive dan jumlahnya sama dengan enabled_fields. Counts missing status berbeda dari missing scalar: ambiguous-null dihitung ambiguous, tetapi belum complete. Quality juga mencatat present/missing-value counts, invalid/ambiguous fields, low/unknown confidence, priority below policy minimum, matching-category counts, critical parser warnings dan parser_error. Jika quality assessment mengalami error, indikator unavailable menjadi null dan status FAILED/VALIDATION_ERROR. Tidak ada aggregate score atau probabilitas kebenaran identitas. Tidak menambahkan image-quality model/metrics; LOW_IMAGE_QUALITY dicadangkan, tidak dikarang atau dipakai untuk menolak data yang sudah terbaca.

## Review precedence dan human verification

1. FAILED: source extraction/OCR gagal, image/read/empty OCR/parser failure, atau validation exception. Mengalahkan status non-KTP/field review.
2. UNSUPPORTED: dokumen non-KTP atau explicit unsupported marker, bila tidak ada failure.
3. NEEDS_REVIEW: unknown document/OCR status, prioritas missing/invalid/ambiguous/unchecked, atau aturan review yang diaktifkan eksplisit (termasuk confidence prioritas dan kolom opsional). Label rusak/hilang tidak menghalangi nilai prioritas yang valid.
4. READY: document KTP, OCR success dan seluruh configured checks tersebut lulus.

Optional missing tidak menyebabkan FAILED dan default tidak meminta review. Optional unchecked tidak mengklaim valid. Field issues tetap tersedia pada FAILED/UNSUPPORTED untuk diagnosis, tetapi document precedence menentukan disposition; non-KTP tidak dipaksakan menjadi KTP. READY tidak berarti identitas terverifikasi, tidak setara approval database/import, dan tidak menyatakan field bebas typo. human_verification_status selalu unreviewed; nilai human status dalam input tidak dapat mengesahkan output otomatis ini. Tidak ada workflow/UI human review pada tahap ini.

## Issues dan severity

Semua issue memiliki code, field atau null, severity INFO/WARNING/ERROR, static safe message, requires_review. Severity menggambarkan issue, bukan langsung document disposition. ERROR format optional dengan review waiver bisa tetap READY bila aturan lain lulus; itu bukan FAILED. Failed hanya kegagalan proses eksplisit. Review reasons berupa kode, tanpa nilai identitas, input filename atau exception text.

Kode utama: INVALID_NIK_LENGTH, INVALID_NIK_CHARACTERS, AMBIGUOUS_NIK, INVALID_NAME_FORMAT, INVALID_DATE_FORMAT, INVALID_CALENDAR_DATE, FUTURE_BIRTH_DATE, INVALID_RT_RW_FORMAT, UNKNOWN_GENDER_VALUE, UNKNOWN_NATIONALITY_VALUE, MISSING_PRIORITY_FIELD, INVALID_PRIORITY_FIELD, AMBIGUOUS_PRIORITY_FIELD, LOW_FIELD_CONFIDENCE, UNKNOWN_FIELD_CONFIDENCE, FIELD_LABEL_CONTAMINATION, LOW_IMAGE_QUALITY, DOCUMENT_TYPE_UNKNOWN, UNSUPPORTED_DOCUMENT, OCR_ERROR, PARSER_ERROR, VALIDATION_ERROR.

Reuse/additional safe vocabulary: FIELD_REQUIRED_FOR_REVIEW, FIELD_NOT_FOUND, INVALID_FIELD_TYPE, CONTROL_CHARACTERS, MULTIPLE_FIELD_CANDIDATES, AMBIGUOUS_DATE, INVALID_NIK_FORMAT, AMBIGUOUS_LABEL, BOUNDING_BOX_UNAVAILABLE, EMPTY_OCR_RESULT, IMAGE_READ_ERROR, LOW_OCR_CONFIDENCE, UNKNOWN_OCR_STATUS, PARSER_REVIEW_REQUIRED. LOW_IMAGE_QUALITY tidak dipancarkan tanpa pengukuran nyata. Catalog dan messages ada pada models/validation_result.py.

## CLI, schema dan storage

CLI extract secara default menghasilkan augmented extraction+validation JSON hanya dengan --output. `validate --input EXISTING_JSON [--config PATH] [--reference-date YYYY-MM-DD] [--output PATH]` tidak memanggil OCR. --overwrite tetap diperlukan untuk mengganti output; input tidak boleh ditimpa, symlink output ditolak, filename harus JSON anonim. Exit 1 untuk FAILED atau command/input/report error. NEEDS_REVIEW dan UNSUPPORTED adalah hasil valid yang tidak dianggap crash. evaluate-validation menulis seluruh report dan exit 0 setelah evaluasi selesai meskipun corpus sengaja memuat FAILED; fatal config/input/report errors exit 1.

[validation.schema.json](validation.schema.json) mendokumentasikan schema augmented: schema_version tetap 1.0 untuk extraction; validation_schema_version 1.0 baru; root status/data/warnings/candidates tetap original. extraction_status, validation_status, human status, quality, summary, field_results, normalized_data, validation_issues, review_reasons, validation_policy ditambahkan. extraction_timing mempertahankan waktu source; timing berisi original total + measured validation_ms. Revalidating output memakai extraction_timing sehingga tidak mengakumulasi validasi lama. Bila original tidak punya total timing, total validation-only, bukan estimasi OCR yang tidak terukur. Serialization/report writing dan startup CLI tidak termasuk overhead validator.

Schema validation memperbolehkan raw scalar bertipe invalid pada original data (misalnya NIK numeric dari input salah), agar tidak terjadi destructive coercion. field_results menjelaskan invalidity; normalized_data hanya safe normalization. Field confidence original dipertahankan, sedangkan interpreted validation confidence nullable dan dibatasi 0–1. File JSON menolak NaN saat penulisan.

## Evaluation dan denominator

`evaluate-validation --input DIRECTORY [--ground-truth LABELS_JSON] [--limit 100] [--output DIRECTORY]`. Default input-format images JPG/JPEG/PNG, satu level directory, sorted filename. Vision Accurate/id-ID satu OCR per gambar. Semua ExtractionResult digunakan ulang untuk tiga threshold; additional OCR=0. `--input-format extractions` membaca JSON extraction, tidak membuat engine. Malformed extraction record dihitung sebagai FAILED; exception tidak mencetak data. Parameter --relaxed-min/.80, --balanced-min/.90, --strict-min/.95 configurable dan harus ascending. Reference date sama untuk semua profile. Tidak ada worker/queue/database/batch produksi.

Ground truth memakai array format Tahap 1 dan alias nama -> nama_lengkap. Nilai compare adalah original ditambah hanya safe normalization yang terdokumentasi; string compare NFC/uppercase/whitespace, NIK tanpa character repair. GT null berarti diketahui tidak ada; missing GT-positive dihitung error. Known incorrect bila ada satu mismatch anotasi yang diketahui pada enabled+priority scope, atau mismatch type/false extraction non-KTP. Known correct hanya bila semua enabled+priority fields memiliki anotasi dan type KTP diketahui dengan OCR/extraction sukses, atau known non-KTP ditolak dengan benar. Partial all-matching annotations dan tanpa GT tetap unknown, tidak diasumsikan benar.

| Metric | Denominator / definisi |
|---|---|
| READY/NEEDS_REVIEW/FAILED/UNSUPPORTED rate | Status count / seluruh documents; jumlah rates=1 |
| Field validation/missing/ambiguity rate | Status field masing-masing / seluruh enabled-field occurrences pada seluruh documents |
| Priority field exact match accuracy | Joint semua priority cocok / dokumen dengan anotasi non-null seluruh priority |
| NIK/Nama exact accuracy | Correct field / dokumen dengan anotasi non-null field tersebut |
| Accuracy of READY documents | Known-correct READY / READY dengan correctness diketahui |
| False acceptance rate | Known-incorrect READY / seluruh known-incorrect documents |
| False review rate | Known-correct NEEDS_REVIEW / seluruh known-correct documents, termasuk correctly rejected non-KTP |
| Error detection rate | Known-incorrect non-READY / seluruh known-incorrect documents; flagging, bukan diagnosis sebab |
| NIK/Nama accuracy READY | Correct field pada READY / READY dengan anotasi non-null field terkait |
| Estimated manual review 50K | 50.000 × NEEDS_REVIEW / seluruh documents; FAILED/UNSUPPORTED dilaporkan terpisah |

Semua numerator/denominator disertakan pada validation_summary.json. Unknown GT tidak pernah dimasukkan sebagai benar. Denominator kosong -> null/blank/N/A. False acceptance bukan persentase data salah di antara READY (itu 1-READY accuracy untuk correctness-known subset). GT match mengukur OCR data, bukan keaslian dokumen: correct printed data yang tetap berisiko format dapat meminta review dan masuk false-review statistik ini.

Duration mean/P95 memakai actual perf_counter. End-to-end pada image mode = current measured extraction + validation; JSON mode hanya dapat memakai recorded extraction timing bila tersedia, dan bukan pengukuran OCR baru. Jika tidak ada recorded total, end-to-end N/A. Tidak membuat angka OCR simulasi.

Enam report: validation_summary.json, validation_summary.csv, field_validation.csv, threshold_comparison.csv, review_reason_summary.csv, validation_report.md. Berisi agregat, bukan nilai identitas/nama file. Existing report dilindungi; --overwrite diperlukan. GT/input tidak boleh diganti report.

## Dataset sintetis, kalibrasi dan batasan

Dua kelompok evaluasi berbeda: native delapan image fiktif Tahap 1 menggunakan confidence Vision aktual; corpus 16 authored extraction fixtures untuk missing/invalid/conflict/failure/low/unknown confidence memakai score simulasi yang dinyatakan eksplisit. Generator tidak menjalankan Vision dan ground truth berasal authored source values independen, bukan output OCR. Corpus simulasi tidak mengkalibrasi engine confidence. Ulang satu fixture untuk microbenchmark juga bukan 1.000 KTP berbeda.

Pada native fixture, format-valid address salah tetap READY bahkan Strict; threshold tidak dapat memastikan data benar. Jangan memilih policy berdasarkan volume READY tertinggi atau corpus sintetis saja. Threshold produksi dan acceptance data sah masih pending. Jika data memungkinkan, gunakan sampel selection/calibration dan holdout final yang terpisah. Tidak memproses 50.000 gambar; review volume hanya ekstrapolasi.

## Security

Offline guard, Vision-only runtime dan dependency versions Tahap 1 dipertahankan. Tidak ada external identity lookup, enrichment, face recognition, biometrics, training atau database. Input/output lokal terenkripsi FileVault, directory non-cloud-sync, dasar pemrosesan sah, least data dan permission tetap wajib operator. Setup membuat output/validation 700; JSON/report 600 melalui private storage. Structured identity data opt-in output, tidak ditulis ke log/terminal. Static issues tidak menginterpolasi nilai/source errors. Dataset, output, cache dan .venv ignored Git. Fixtures/docs seluruhnya fiktif, jangan memberi KTP nyata kepada coding agent. Native tests/evaluation dijalankan dengan network proses diblokir; ini bukan audit seluruh layanan OS. Tahap 3 belum diimplementasikan.
