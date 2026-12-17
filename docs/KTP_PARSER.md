# Parser KTP Tahap 1

## Runtime dan konfigurasi

ExtractionPipeline hanya membuat AppleVisionEngine dengan Accurate, id-ID wajib, language correction true (configurable), dan offline guard aktif. Request diinisialisasi satu kali per instance. Satu gambar biasanya menghasilkan satu inferensi; pengecualian terbatas untuk pemulihan nomor SIM dijelaskan di bawah. Parser dan audit transkripsi tidak melakukan OCR. Tidak ada model tambahan atau engine OCR lain. Mode Fast dan Paddle hanya tersisa pada tool historis legacy_cli.

Jika nomor SIM aktif masih kosong, pipeline memeriksa apakah label `No. SIM` terpisah dan observasi OCR masa berlaku yang terlalu tinggi menumpanginya. Hanya pola ini memicu maksimal satu pembacaan tambahan atas area nilai nomor. Batas area mengikuti bounding box label dan observasi yang bertumpang tindih, menghindari kolom sidik jari; teks kecil diperbesar 3 kali. Hasil harus berupa satu nomor berformat sah tanpa kandidat yang bertentangan. Observasi asli tetap tersedia dan observasi baru dipetakan kembali ke koordinat gambar. Digit tidak diperbaiki atau ditebak. Gagal membaca area tetap NEEDS_REVIEW; kegagalan retry tidak menggagalkan hasil awal. Waktu tambahan masuk ke `ocr_ms` dan `parser_ms`; engine tetap diinisialisasi sekali.

ExtractionConfig mengatur enabled_fields, priority_fields, fuzzy_threshold (0–100; default 85), language_correction dan PreprocessConfig Tahap 0. Konfigurasi file JSON eksplisit; CLI --fields mengganti daftar enabled, --language-correction/--no-language-correction mengganti flag. Priority fields yang dinonaktifkan tidak dipakai untuk status. Daftar field tidak dikenal/duplikat/empty ditolak. Parameter OCR engine/profile/language/offline selain konfigurasi wajib ditolak.

## Arsitektur

Input -> load/EXIF/preprocess Tahap 0 -> Vision -> OCRResult -> normalizer -> spatial rows -> document classification -> label/value candidates -> field normalization -> confidence/warnings/status -> ExtractionResult. Pipeline mencatat loading, preprocessing, initialization, OCR, parser, total dengan perf_counter. Zero menandai tahap yang tidak dijalankan pada kegagalan atau initialization yang sudah selesai pada gambar sebelumnya; total tetap durasi aktual. Total mencakup initialization pertama, tanpa model download. Ini durasi pipeline gambar-ke-object, tidak mencakup startup CLI, serialisasi file output atau penulisan report. Pemrosesan tidak mengubah gambar asli.

Parser murni menerima OCRResult; tidak mengimpor PyObjC atau memanggil engine. Historical OCRResult tetap didukung; language metadata baru bersifat opsional. language=null bila sumber historis tidak menyediakannya, bukan mengasumsikan id-ID. CLI parse mengganti image_id input dengan UUID anonim agar ID sumber tidak bocor. API parser mempertahankan ID pola anonim yang dikenal dan meng-hash ID lain; hash ini bukan jaminan anonimisasi terhadap pihak yang mengetahui ID sumber.

## Normalisasi

NFKC Unicode, hapus control/zero-width non-printable, trim dan collapse whitespace. Uppercase/pembuangan separator hanya untuk pencocokan label. Value mempertahankan spelling, gelar, tanda baca dan case yang terbaca. Tidak ada global O->0, I->1, S->5 atau dictionary autocorrect. NIK hanya menggabungkan token digit yang dipisahkan whitespace; digit tidak ditambah/dihapus/diganti. String ambigu/kurang 16 digit tetap disimpan dan diberi warning, bukan diam-diam diperbaiki.

Label terpusat mendukung N I K; Nama/Nama Lengkap tanpa colon; Tempat / Tgl Lahir atau Tempat Tanggal Lahir; Jenis Kelamin; Gol . Darah; Alamat; RT / RW; Kel / Desa atau Kelurahan/Desa; Kecamatan; Agama; Status Perkawinan; Pekerjaan; Kewarganegaraan; Berlaku Hingga. Exact/normalized/regex matching didahulukan atas fuzzy. Header PROVINSI, KOTA, KABUPATEN diproses terpisah.

## Spatial reconstruction dan label matching

Perbaikan 16 Desember 2026 mempertahankan empat sudut teks dari `VNRecognizedTextObservation` (lihat [dokumentasi Apple](https://developer.apple.com/documentation/vision/vnrectangleobservation)). Sebelumnya `boundingBox` axis-aligned menghilangkan kemiringan: kotak satu baris panjang dapat bertumpang tindih dengan beberapa baris lain. Parser sekarang memperkirakan sudut median dari sisi atas kotak teks yang lebar (hingga20 derajat), lalu meluruskan koordinat internal tanpa mengubah gambar, teks OCR, atau bounding box sumber. Satu gambar tetap satu inferensi.

Penggabungan baris memakai irisan vertikal antarfragmen dan jarak pusat terdekat. Dua fragmen yang menempati kolom horizontal yang sama tidak digabung sebagai satu baris. Ini mencegah kotak tinggi memperbesar satu baris secara berantai sampai mencakup baris berikutnya. Untuk jenis kelamin, golongan darah, agama, status perkawinan, pekerjaan, kewarganegaraan dan masa berlaku, gap kolom yang melebihi tiga tinggi teks setelah value dimulai menjadi batas footer/foto. Nama dan alamat tetap mempertahankan kata-kata pada fragmen terpisah.

Perlindungan tanggal lahir/masa berlaku kini berdasarkan sumber fragmen value, sehingga tanggal penerbitan pada kolom footer yang terpisah tetap dapat dibaca meskipun sejajar vertikal dengan masa berlaku. Tanggal value yang benar-benar milik field lahir/berlaku tidak dipakai sebagai penerbitan. Threshold confidence dan aturan review NIK/nama tetap. NIK/nama tidak ditebak dari filename dan karakter NIK tidak diganti; No HP tetap berasal dari filename sesuai fitur ekspor.

Bounding box pixel origin kiri atas dari Tahap 0 dipakai ulang. Fragment disortir menurut center vertikal, digabung menjadi baris jika vertical overlap >=45% tinggi teks terkecil, lalu disortir horizontal. Semua toleransi relatif terhadap tinggi teks, tanpa hardcoded pixel coordinates. Pemetaan offset teks ke index OCR line dipertahankan. Box kosong, tidak finite atau degenerat memicu text-based fallback untuk dokumen tersebut dan BOUNDING_BOX_UNAVAILABLE; ini bukan fallback OCR.

Label dan value terpisah pada baris yang sama digabung lewat posisi; label terpisah N/I/K juga dapat direkonstruksi. Label tanpa value dapat mengambil satu baris berikutnya yang berdekatan dan sejajar. Address mengambil sampai empat continuation rows yang berdekatan, berhenti pada label berikutnya (termasuk field nonaktif), header atau footer yang dikenali. Jika label/value berada pada box yang sama, posisi karakter tidak ditebak dari panjang string; alignment memakai batas kiri box. Label tanpa colon yang jauh di kanan kolom label (>3 tinggi teks) diperlakukan sebagai value/continuation.

Label identitas bukan syarat READY. Pada KTP dengan beberapa field pendukung, parser mengenali label NIK yang berubah satu karakter (misalnya NIR/NIX/VIK), atau nilai 16 digit tanpa label pada bagian identitas sebelum field lahir/alamat. Label nama rusak dikenali hanya di posisi antara NIK dan field body. Nama tanpa label dapat dibaca dari baris nilai yang berdekatan, sejajar kolom nilai, berisi huruf/tanda baca nama, dan berada di antara NIK dan body. Kandidat berbeda tetap dipertahankan sebagai konflik. Normalisasi nomor membersihkan noise tanda baca di batas, spasi serta titik/hyphen antar kelompok angka tanpa menambah, mengganti, atau memotong digit.

SIM modern dengan field bernomor 1–6 dikenali dari judul SIM serta field nama (1) dan lahir (2). Nomor 14 digit dicari di antara judul dan field 1; header/footer lain tidak dipakai sebagai identitas. SIM lama menerima variasi OCR label `No. S/M`. Confidence rendah/unknown hanya informasi secara default; nilai identitas valid dan tidak berkonflik menentukan READY.

Beberapa field dalam satu baris didukung dengan delimiter colon. Pasangan Jenis Kelamin/Gol. Darah juga didukung tanpa colon. Kata yang menyerupai label di dalam value tidak dipakai sebagai boundary tanpa separator eksplisit; gap antarfragment saja tidak cukup untuk memotong nama. Fuzzy hanya terhadap prefix label awal baris, bukan substring bebas pada nama/alamat. RapidFuzz ratio >= configurable threshold; kandidat label berbeda dengan selisih <=2 poin diperlakukan AMBIGUOUS_LABEL. Fuzzy tidak mengoreksi data identitas. Separator tidak lazim dapat dikenali lewat normalisasi prefix/fuzzy dengan similarity 1 bila hanya punctuation yang berbeda.

## Field extraction dan supported fields

Seluruh 18 field tersedia: nik, nama_lengkap, tempat_lahir, tanggal_lahir, jenis_kelamin, golongan_darah, alamat, rt, rw, kelurahan_desa, kecamatan, kabupaten_kota, provinsi, agama, status_perkawinan, pekerjaan, kewarganegaraan, berlaku_hingga. Default menonaktifkan golongan_darah, agama, status_perkawinan, berlaku_hingga. Field nonaktif tidak disertakan dalam JSON data/confidence/matching quality/sources.

NIK, RT/RW string, leading zero dipertahankan. Format NIK 16 digit hanya pemeriksaan format, bukan keaslian. Tidak menurunkan tanggal/gender/wilayah dari NIK. Tempat/tanggal lahir hanya dari label lahir; DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY diterima dengan validasi kalender Python date, diserialisasi ISO. Invalid tanggal menjadi null; dua tanggal pada kandidat lahir menjadi AMBIGUOUS_DATE. Tanggal berlaku/penerbitan tidak dipakai sebagai tanggal lahir. Jenis kelamin dinormalisasi uppercase dan ejaan LAKI LAKI/LAKI - LAKI menjadi LAKI-LAKI. Nilai field lainnya dinormalisasi whitespace tanpa enrichment.

Provinsi dan kabupaten/kota hanya dari header sebelum body labels. Prefix KOTA/KABUPATEN dipertahankan; wilayah tidak ditebak dari NIK, alamat atau kamus. Kandidat identik digabung dengan provenance bersama. Kandidat berbeda pada field yang sama menghasilkan null dan MULTIPLE_FIELD_CANDIDATES; tidak memilih berdasarkan confidence tertinggi. Tidak ada geocoding, foto wajah, tanda tangan, atau ekstraksi biometrik.

## Document type

non_ktp bila salah satu tiga baris awal menunjukkan tipe lain yang eksplisit (invoice, faktur, paspor, kartu keluarga, SIM, surat keterangan, rekening). ktp membutuhkan header provinsi+municipality dengan >=2 label body, atau judul KARTU TANDA PENDUDUK dengan >=2 label, atau >=5 label berbeda termasuk NIK+Nama. Selainnya unknown. Keberadaan NIK saja tidak cukup. non_ktp menghasilkan unsupported_document dan data null tanpa memaksakan extraction. unknown masih dapat memuat field berbukti, selalu needs_review. Klasifikasi struktur ini tidak memverifikasi keaslian.

## Confidence dan provenance

field_confidence = minimum confidence OCR line yang memuat nilai field, termasuk continuation dan kandidat identik. Fragmen yang hanya berisi label tidak menurunkan confidence nilai yang terbaca jelas. Jika label dan nilai ada dalam satu observasi OCR, skor observasi tersebut tetap digunakan. Jika satu saja sumber nilai tidak memiliki confidence, hasil null. `field_sources` tetap menyimpan sumber label dan nilai untuk pelacakan. Ini agregasi skor engine, bukan probabilitas kebenaran. Tidak ada nilai confidence buatan atau confidence threshold untuk status Tahap 1.

field_matching_quality terpisah: strategies label yang benar-benar digunakan; label_similarity hanya RapidFuzz ratio/100 pada fuzzy matching, null pada strategi lain. field_sources berisi index OCR line asal, tanpa raw text. Nilai confidence tidak boleh dianggap accuracy atau dijadikan dasar pemilihan language correction.

## Status dan warning

Urutan status deterministik:

1. failed: loading/OCR/parser gagal atau OCR kosong. Tidak mempertahankan data parsial dari exception.
2. unsupported_document: dokumen eksplisit non-KTP.
3. needs_review: priority field aktif hilang, dokumen unknown, NIK invalid/ambigu, tanggal invalid/ambigu, ambiguous label, atau multiple conflicting candidates.
4. partial: ada field aktif non-prioritas yang hilang tanpa kondisi kritis di atas.
5. extracted: seluruh field aktif tersedia tanpa kondisi kritis.

BOUNDING_BOX_UNAVAILABLE sendiri bukan warning kritis. FIELD_NOT_FOUND ditulis untuk field aktif yang tidak ditemukan pada parsing biasa. Priority field adalah indikator kelengkapan, bukan mandatory master nasabah GMV. extracted tidak berarti identitas terverifikasi/siap import tanpa pemeriksaan.

Kode yang tersedia: FIELD_NOT_FOUND, INVALID_NIK_FORMAT, AMBIGUOUS_NIK, INVALID_DATE_FORMAT, AMBIGUOUS_DATE, AMBIGUOUS_LABEL, MULTIPLE_FIELD_CANDIDATES, LOW_OCR_CONFIDENCE, BOUNDING_BOX_UNAVAILABLE, DOCUMENT_TYPE_UNKNOWN, UNSUPPORTED_DOCUMENT, EMPTY_OCR_RESULT, IMAGE_READ_ERROR, OCR_ERROR, PARSER_ERROR. LOW_OCR_CONFIDENCE disediakan sebagai vocabulary tetapi tidak dipancarkan oleh threshold buatan; aturan threshold lanjutan ditunda ke Tahap 2. Warning hanya berisi code/field, tanpa nilai identitas.

## JSON schema dan CLI

[extraction.schema.json](extraction.schema.json) menjelaskan schema_version 1.0. data hanya berisi subset field aktif; string/date/null; confidence number 0–1/null; tanggal ISO. Invalid NIK boleh tetap berupa string untuk review, sehingga schema tidak memaksakan pattern 16 digit. Warnings, source indices dan matching quality tidak mengandung raw OCR text. to_dict mengubah date menjadi ISO dan menghilangkan field nonaktif.

`extract --image PATH [--config PATH] [--fields nik,nama_lengkap] [--no-language-correction] [--output PATH] [--overwrite]`; `parse --input OCR_RESULT_JSON [--output PATH]`; `evaluate-parser --input DIRECTORY [--ground-truth LABELS_JSON] [--limit 100] [--output REPORT_DIRECTORY] [--overwrite]`. Exit 1 untuk failed/command error; needs_review, partial dan unsupported_document merupakan hasil terstruktur dan tidak dianggap crash. Evaluasi dengan failed document tetap menyelesaikan dokumen lain, menulis report, kemudian exit 1.

File structured dibuat secara exclusive dengan 600; replacement hanya dengan --overwrite memakai temporary file+atomic replace. Symlink output ditolak. Output structured wajib berekstensi .json dan tidak boleh menunjuk input image/OCR yang sama, sekalipun memakai --overwrite; report tidak boleh menggantikan file ground truth. Existing directory output dibatasi ke 700. Raw exception, image filename, nama dan NIK tidak ditampilkan. Default CLI tidak menyimpan identity data; --output adalah opt-in eksplisit. Error validasi config/input menghasilkan kode umum yang aman.

## Evaluasi

Loop evaluasi satu proses, maximum 100 file JPG/JPEG/PNG tingkat pertama directory, nama file diurutkan identik untuk correction off lalu on. Tidak ada warmup inferensi ekstra; satu OCR/gambar/kondisi. Inisialisasi instance pertama dimasukkan dalam end-to-end dan dicatat terpisah. CPU lain/urutan cache OS dapat memengaruhi selisih waktu off/on; run ini bukan eksperimen counterbalanced untuk klaim kecepatan language correction.

Ground truth array kompatibel Tahap 0 (`nama` -> `nama_lengkap`). Exact memakai uppercase/whitespace terstandar tanpa character repair. GT tidak ada/tidak dianotasi menghasilkan null/blank/N/A di JSON/CSV/Markdown. Missing GT-positif dihitung salah; null eksplisit berarti diketahui tidak ada dan diperiksa sebagai false positive. Per-field accuracy adalah correct/annotated-positive. Address similarity macro mean RapidFuzz ratio/100, missing menjadi 0.

OCR success = OCR sukses / semua dokumen. Extraction success = extracted atau partial / semua dokumen, sehingga penolakan non-KTP yang benar menurunkan rate ini; lihat document/status counts. Structured output rate juga memasukkan needs_review. Field extraction rate = field terisi / seluruh field aktif × semua dokumen; field tersebut belum tentu benar. Missing field rate adalah komplemennya. Annotated missing/extraction rates memakai hanya GT-positif, sehingga field yang memang tidak dicetak pada fixture Tahap 0 tidak diperlakukan sebagai error anotasi. Needs review rate = needs_review / semua dokumen. False extraction rate = dokumen non-KTP terverifikasi yang menghasilkan field / dokumen non-KTP beranotasi; N/A bila tidak ada negative example terverifikasi.

Manual transcription atau manual_ocr_result memungkinkan counterfactual parser audit. Ketidakcocokan yang hilang pada transkripsi manual ditandai ocr_or_layout; yang tetap salah parser_or_annotation; tanpa bukti manual unattributed. Ini bukan pembuktian sebab karena transkripsi linear bisa kehilangan layout. error_summary hanya mengagregasi code/field/attribution/count. Timing rata-rata dan P95 berasal dari pengukuran aktual. Estimasi 50K = 50.000 × mean total ms /1000, ditekan jika ada failed; belum membuktikan long-run memory/thermal atau throughput produksi.

## Batasan dan keamanan

Heuristik Tahap 1 belum mencakup seluruh layout KTP, label rusak berat, perspective/rotasi ekstrem, table dengan kolom bertumpuk, atau alamat lebih dari empat continuation rows. Mixed bbox yang hilang memakai fallback text untuk seluruh dokumen, sehingga urutan OCR asli menjadi penting. Label/value yang ambigu sengaja tidak ditebak. Jika kata value menyerupai label dengan delimiter eksplisit, layout sulit mungkin masih membutuhkan review. Evaluasi sintetis bukan accuracy produksi.

Input, ground truth dan structured output memerlukan dasar pemrosesan sah, FileVault/volume terenkripsi, directory 700 dan file 600, di luar cloud sync. Jangan menaruh data asli di tests/fixtures, docs, repository atau memberi data asli ke coding agent. FileVault tidak diaktifkan otomatis oleh aplikasi. Data, model cache dan output ignored Git; /models/ di-anchor ke root agar source src/ktp_extractor/models tidak terabaikan. Offline guard memblokir socket/DNS Python; pengujian native memakai deny network* pada sandbox macOS. Penerapan firewall/isolasi seluruh OS dan validasi KTP nyata tetap tanggung jawab operator. Acceptance data nyata dilakukan lokal sebelum production batch, bukan prasyarat source parser selesai. Tahap 2 belum diimplementasikan.

## Tambahan Tahap 3.1

Model menambahkan `tempat_penerbitan` dan `tanggal_penerbitan`. Parser memakai bounding box pixel top-left yang sudah tersedia, tetapi keputusan footer berdasarkan relative text extent: kandidat tanggal lengkap di bagian kanan bawah, serta tempat pada fragmen yang sama atau fragmen di atas yang dekat dan overlap horizontal. Tidak memakai koordinat pixel tetap, header/city fallback, NIK inference, birth/expiry date fallback atau OCR ulang. Label birth/expiry mencegah tanggal pada baris tersebut digunakan sebagai penerbitan. Tanpa bounding box atau bila kandidat bertentangan, nilai terkait null dan evidence/warning internal dipertahankan. Confidence tetap minimum source-line yang tersedia, bukan score layout buatan.

Pendekatan ini konservatif dan belum dikalibrasi terhadap semua layout KTP asli. Background text, crop, rotasi/perspektif berat, posisi footer yang berbeda dan OCR gabungan lintas kolom dapat membuat field penerbitan tidak terbaca. Internal ExtractionResult/ValidationResult tetap dipertahankan. Mapper GMV terpisah mengubah field menjadi schema bisnis23key dan null untuk format invalid/ambigu; tidak mengubah source extraction. Lihat [laporan Tahap3.1](PHASE_3_1_REPORT.md) dan [schema bisnis](gmv_output.schema.json).
