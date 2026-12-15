# Laporan Tahap 3.1 — Finalisasi Batch Extraction & JSON Output

Verifikasi aktual:15 Desember 2026, MacBook Pro Apple M1 Pro native ARM64, Python3.11.15, macOS27.2.1,10CPUcores/32GiB RAM. Source Tahap3.1 selesai dan teruji menggunakan data fiktif. Dataset nasabah asli tidak dibaca; production accuracy acceptance masih pending. Tidak melanjutkan SQLite/dashboard/API/Laravel atau tahap berikutnya.

## 1. Summary implementasi

Default structured batch `--save-results` kini menghasilkan **JSON Array bisnis** dalam `results.json`, bukan wrapper/JSONL. Semua object mempunyai23field dalam urutan tetap. Tambahan `failed.json`, `summary.json`, protected `manifest.csv` dan `technical_results.jsonl` memisahkan data bisnis, kegagalan, agregat dan kebutuhan review. JSONL historis tetap opsional melalui `--output-format jsonl`; tanpa --save-results tetap summary-only.

Output streaming ke temporary file, UTF-8, tanpa trailing comma, fsync dan atomic rename dalam unique private run directory. Tidak mengumpulkan seluruh hasil OCR dalam memory. Pembatalan graceful menghasilkan results.partial.json/failed.partial.json; belum ada persistent crash recovery.

Model internal menambah tempat_penerbitan/tanggal_penerbitan; parser menggunakan footer geometry relatif tanpa mengambil header/city atau tanggal lahir/berlaku sebagai pengganti. Normalisasi ekspor berada pada mapper terpisah; original extraction/validation tetap disimpan secara terlindungi saat structured output diaktifkan.

## 2. Existing project analysis

Laporan/source Tahap0–3, AppleVisionEngine, OCRResult/normalisasi bounding box, parser/normalizer/spatial reconstruction, validation/confidence, batch/scanner/worker pool/resource guard/CLI dan result writer dianalisis. Existing pipeline telah memakai Apple Vision Accurate/id-ID offline, language correctiontrue, orientation correctiontrue dan worker spawn; semuanya dipakai ulang.

Gap yang ditemukan: output structured masih JSONL internal; belum ada mapper bisnis, JSON Array streaming atau footer issuance fields. Golongan darah/agama/status perkawinan/masa berlaku sudah didukung parser namun default14field tidak mengaktifkannya. Model internal18field diperluas menjadi20field, bukan diganti. Default batch JSON kini seluruh20field bila tidak ada enabled_fields eksplisit; default single-image14field dipertahankan untuk kompatibilitas.

Tidak ada perubahan requirements.txt/requirements.lock/PyObjC compatibility atau OCR engine. Language correctiontrue dipertahankan dari konfigurasi sebelumnya, bukan dipilih ulang berdasarkan confidence. Default Paddle dependency tetap0, tidak ada model tambahan/download model saat processing. Historical benchmark/report tidak dihapus.

## 3. Daftar perubahan file

Baru:

- src/ktp_extractor/exporters/__init__.py
- src/ktp_extractor/exporters/mapper.py
- src/ktp_extractor/exporters/json_array.py
- src/ktp_extractor/parsers/issuance.py
- scripts/create_phase3_1_dataset.py
- scripts/verify_phase3_1.py
- tests/test_json_export.py
- tests/fixtures/issued_ktp.json
- docs/gmv_output.schema.json
- docs/PHASE_3_1_REPORT.md

Diubah:

- README.md — ringkasan aplikasi, instalasi, setup, running limit/all, output/review, testing/privacy; mengganti instruksi lama yang sudah tidak sesuai.
- config.example.json — seluruh field didukung, optional validation scope, default output formatjson.
- docs/BATCH_PROCESSING.md, docs/KTP_PARSER.md — tambahan perilaku Tahap3.1.
- docs/extraction.schema.json, docs/validation.schema.json — dua internalfield baru dan enumfield terkait.
- src/ktp_extractor/batch/configuration.py — json default, jsonl optional.
- src/ktp_extractor/batch/processor.py — reuse worker/result coordinator dengan exporter baru, source context terlindungi dan finalization.
- src/ktp_extractor/batch/result_writer.py — close technical CSV tetap melepas file pada flush failure.
- src/ktp_extractor/cli.py — --output-format, default full-field structured batch dan progress Extracted.
- src/ktp_extractor/models/batch_result.py — internal source_file/relative_path context, tidak masuk safe_dict/log.
- src/ktp_extractor/models/ktp_data.py — dua optional issuance fields.
- src/ktp_extractor/parsers/ktp_parser.py — footer candidates/provenance/date normalization, tidak OCR ulang.
- src/ktp_extractor/validators/field_validator.py — issuance calendar/text checks dan explicit WNA country text handling.
- tests/batch_fakes.py, tests/test_batch_native.py, tests/test_batch_processing.py, tests/test_parser.py — synthetic/regression compatibility.

Legacy complete-fixture regression tetap memeriksa seluruh18field historis. Scope test itu dibuat eksplisit karena ALL_FIELDS kini mencakup dua field yang tidak terdapat pada fixture lama; test footer baru memeriksa tambahan field. Existing JSONL regression memilih formatjsonl eksplisit. Tidak menghapus test coverage lama.

## 4. Final output schema dan mapping

Schema mesin: [gmv_output.schema.json](gmv_output.schema.json). Root bertipearray, setiap object semua23key required dan additionalPropertiesfalse. Urutan tetap:

```text
source_file, nik, name, birthplace, birthdate, gender, blood_type,
address, rt, rw, village, district, city, province, religion,
marital_status, occupation, citizenship, nationality_code,
valid_until, is_lifetime, issued_in, issued_at
```

| Internal/sumber | JSON output |
|---|---|
| Basename asli |source_file|
| nik |nik|
| nama_lengkap |name|
| tempat_lahir / tanggal_lahir |birthplace / birthdate|
| jenis_kelamin / golongan_darah |gender / blood_type|
| alamat / rt / rw |address / rt / rw|
| kelurahan_desa / kecamatan |village / district|
| kabupaten_kota / provinsi |city / province|
| agama / status_perkawinan |religion / marital_status|
| pekerjaan / kewarganegaraan |occupation / citizenship|
| Negara eksplisit dari kewarganegaraan |nationality_code|
| berlaku_hingga |valid_until / is_lifetime|
| tempat_penerbitan / tanggal_penerbitan |issued_in / issued_at|

Value tidak ditemukan/disabled/ambigu ->null, bukan empty string. Object utama tidak memuat ID, confidence, warnings, timing, validation status atau technicalmetadata. `source_file` mempertahankan basename asli/spasi/Unicode, tanpa absolute path. Duplicate basename tetap dua record; protected manifest memuat relative path dan anonymous document_id serta zero-based output_index. Hasil paralel mengikuti completion order; bukan janji scanner order.

Contoh schema berikut fiktif dan ilustratif; bukan klaim hasil OCR produksi:

```json
[
  {
    "source_file": "KTP fiktif 日本.png",
    "nik": null,
    "name": "NAMA FIKTIF",
    "birthplace": "BANDUNG",
    "birthdate": "1995-01-01",
    "gender": "MALE",
    "blood_type": "O",
    "address": "JL. CONTOH NO. 10",
    "rt": "001",
    "rw": "005",
    "village": "CONTOH",
    "district": "CONTOH",
    "city": "KOTA BANDUNG",
    "province": "JAWA BARAT",
    "religion": null,
    "marital_status": null,
    "occupation": "WIRASWASTA",
    "citizenship": "WNI",
    "nationality_code": "ID",
    "valid_until": null,
    "is_lifetime": true,
    "issued_in": "JAKARTA UTARA",
    "issued_at": "2015-10-02"
  }
]
```

## 5. Normalization dan penerbitan

- NIK string16ASCII digits; leading zero utuh. Invalid/ambiguous/conflicting candidates ->null utama, kandidat original tetap technical result. Tidak silent correction atau infer data dari NIK.
- Gender LAKI-LAKI/PEREMPUAN ->MALE/FEMALE; unknownnull. Blood A/B/AB/O, strip/kosong/unreadablenull.
- RT/RW string digit tanpa padding; leading zero dipertahankan, sisi missingnull.
- birthdate/valid_until/issued_at memakai ISO calendar date. DMY separator - / . didukung; invalid/multiple/ambiguous menjadi null. DOB future yang ditolak validator tidak diekspor sebagai valid date.
- WNI ->citizenshipWNI/codeID. WNA ->WNA dan code hanya bila suffix country eksplisit dikenali local ISO alias table. Mapping saat ini konservatif/subset (misalnya JEPANG/JP, MALAYSIA/MY); negara/alias tidak dikenali tetap null. Tidak mengambil negara dari nama/NIK/lokasi.
- SEUMUR HIDUP ->valid_untilnull/is_lifetimetrue. Tanggal berlaku valid ->ISO/false. Missing/unreadable ->null/null, tanpa asumsi lifetime.
- Nama/gelar/tanda baca, alamat dan wilayah tidak di-autocorrect/enrich. Mapper tidak memutasi ExtractionResult/ValidationResult. Optional field yang disabled tetap keynull, tidak diturunkan dari field lain.

Footer extraction memakai relative extent teks: kandidat tanggal lengkap pada kanan bawah, dan place fragment di atas/dekat dengan overlap horizontal atau prefix pada fragmen tanggal yang sama. Koordinat bukan fixedpixel. Birth/expiry-labeled row dicegah menjadi sumber issue date; header tidak dipakai sebagai place. Tanpa bounding boxes, date invalid atau konflik, field terkaitnull; warning/candidate/sourceindices/confidence existing dipertahankan. Agregasi confidence tetap minimum available source-line confidence, bukan invented layout confidence.

## 6. Writer, review dan konsistensi summary

Unique UTC timestamp+random run directory di bawah --output, directory700/file600. Satu coordinator menulis semua output; worker tidak menulis ke shared file. Temporary array ditulis satu object per append, rollback tail best effort bila write gagal, ditutup dengan bracket, fsync dan atomic rename. Existing output dicek dan ditolak, run lama tidak ditimpa. Default no-save tidak menyimpan personal payload.

```text
output/run_<UTC>_<random>/
  results.json
  failed.json
  summary.json
  manifest.csv
  technical_results.jsonl
  run_config.json
  batch_summary.json
  batch_report.md
  processing_metrics.csv
  resource_metrics.csv
  error_summary.csv
```

results berisi KTP yang extracted/partial/needs_review. failed berisi image/OCR/parser failures dan dokumen non-KTP; unknown document juga dipisahkan dengan DOCUMENT_TYPE_UNKNOWN. Setiap failure object hanya source_file/error_code. Cancelled task dicatat di manifest dan summary, tidak disamakan dengan processing failure.

technical_results.jsonl memakai existing internal writer untuk extraction+validation evidence, tanpa raw OCR lines. manifest.csv menyimpan source path relatif, ID, index dan export review marker/EXPORT_FIELD_SUPPRESSED; file ini sensitif karena filename dapat berisi informasi pribadi. Tidak dicetak terminal atau report agregat.

summary.json mempunyai counts aktual: extracted=ready+needs_review; processed=extracted+failed+unsupported pada output lengkap; total_files=processed+cancelled+pending. Batch summary internal tetap memakai status validator. Export dapat meminta review tambahan karena format field disembunyikan atau memisahkan unknown document sebagai failed. Perbedaan disposition eksplisit pada summary ekspor/manifest, tidak mengubah original validation. Human verification tetap unreviewed.

Graceful cancellation mempublikasikan results.partial.json dan failed.partial.json valid. Pada disk failure, runFAILED, records_written dan filepartial dipakai audit; beberapa file bukan satu transaksi atomik bersama. Jika disk penuh total, final summary/rename mungkin gagal. Hard shutdown bisa meninggalkan temporary/partial recordtechnicalJSONL; tidak ada recovery lintas sesi.

## 7. Cara install, setup dan running

Panduan lengkap telah diperbarui di [README.md](../README.md), termasuk penjelasan singkat aplikasi dan diagnosis doctor.

```sh
make setup PYTHON=python3.11 VENV=.venv-vision
source .venv-vision/bin/activate
python -m ktp_extractor.cli doctor
python -m ktp_extractor.cli batch --input ./input --dry-run
python -m ktp_extractor.cli batch --input ./input --output ./output --workers 1 --save-results --limit 10
python -m ktp_extractor.cli batch --input ./input --output ./output --workers 4 --save-results --limit 100
# Seluruh folder hanya dengan flag eksplisit dan acceptance operator:
python -m ktp_extractor.cli batch --input ./input --output ./output --workers 4 --save-results --all
# Kompatibilitas JSONL:
python -m ktp_extractor.cli batch --input ./input --output ./output --save-results --limit 10 --output-format jsonl
```

Setup memeriksa native ARM64/Rosetta dan memasang lock existing, tidak mewajibkan Paddle/model tambahan. `--config config.local.json` memilih konfigurasi eksplisit. Default1worker/limit100; workers1..8, queue/resource guard/retry/pause/resume/Ctrl+C existing dipertahankan. --all tidak dijalankan terhadap dataset nasabah oleh agent. Dry-run --all aktual pada corpus100:100supported,1unsupported,6104878bytes,0metadata errors, tanpa OCR.

## 8. Hasil testing aktual

- **239 unit/regression tests passed**, 11 deselected, 8.28 s; termasuk196test Tahap0–3 dan43test baru/parameterized. Dua warning deprecation Typer/Click existing, tidak mengubah dependency.
- **7 native integration tests passed**,4.50s, di macOS ARM64 dengan OS deny-network. Termasuk5native regression serta2native footer/business-export spawn1/2worker. Native CLI100 juga menguji4worker.
- Python compileall berhasil, git diff --check bersih, pip check:No broken requirements found.
- JSON schema/key order/mapping, nulls, Unicode/spasi, duplicate basename/manifest, leadingzeros, gender/blood/nationality/lifetime/date ambiguity, footer geometry scaling/offset/order, invalid date/conflicting dates/header exclusion/no boxes, incremental/50Kjson.load, failure separation/summary, cancellationpartial dan overwrite protection teruji.
- Parent/worker offline guard dan seluruh regression batch/retry/resources tetap lulus. Native tests/runs menggunakan sandbox-exec dengan `(deny network*)`.

```sh
.venv-vision/bin/python -m pytest -m 'not integration' -q
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv-vision/bin/python -m pytest -m 'integration and not legacy' -q
```

## 9. Final verification dan pengukuran aktual

Corpus authoredfiktif100files:82KTP (termasuk dua basename sama pada subfolder),9invoice non-KTP,9corruptimage. Unsupported .txt diabaikan. Tidak ada data nasabah. Seluruh valid KTP mengulang source layout fiktif yang sama; ini functional/performance smoke, bukan diversity/productionaccuracy.

| Native scenario | Workers | Files | results | Failed image | Unsupported | Actual elapsed s | Files/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single |1|1|1|0|0|0.948841|1.053918|
| Ten |1|10|8|1|1|2.987727|3.347026|
| Hundred final |4|100|82|9|9|4.435036|22.547729|

Seluruh runCOMPLETED,0retry/restart/duplicate/pending. Seluruh emitted object dibaca json.load dan lolos schema; nik/birthdate/issued_in/issued_at/lifetime cocok dengan authored source sintetis. Duplicate basename tetap dua record dengan relativepaths berbeda. Native count100 tidak membuktikan accuracyKTP asli; angka22.55files/s mencakup9corrupt cepat dan9invoice, tidak dapat dibandingkan langsung dengan benchmark Tahap3 atau dianggap kapasitas produksi. Final100elapsed termasuk finalisasi/publikasi arrays; initial1/10smoke sebelum accounting tersebut ditambahkan memiliki final rename di luar elapsed yang tercatat.

Run aktual:

- single/run_20261215_144456_044179887c
- ten/run_20261215_145256_10d0fc6ea6
- hundred/run_20261215_150107_b9107ca309

Semuanya di output/phase3_1/ (Git-ignored). Ada satu run100awal tambahan sebagai verifikasi sebelum final timing adjustment; angka tabel memakai final100. Peak sampled process-tree RSS run100final849231872bytes (0.791GiB),3resource samples, bukan continuous peak atau total resource OS Vision. Init perworker sekitar266–269ms; tidak diprofilkan GPU/ANE.

**Writer-only50.000object**, tanpa OCR:

| Metric | Actual |
|---|---:|
| Objects |50000|
| Valid JSON / setiap object schema |passed|
| Writer elapsed dengan tracemalloc |2.023742s|
| Output bytes |22800003|
| Peak traced Python allocations selama writer |4755bytes|
| OCR invocation |0|

Input record fiktif diulang; writer tidak menyimpan record sebelumnya. Traced4755bytes adalah tambahan Python allocations selama writing/validation/finalization setelah contoh record dibuat, bukan RSS seluruh aplikasi, bukan kernel/filesystemcache/nativeallocation. json.load seluruh50000records untuk verifikasi dilakukan setelah memorymeasurement dihentikan; langkah verifikasi tersebut memang menggunakan O(N)memory dan tidak dipakai production writer. Tidak mengklaim peakRAM50Kbatch hanya4755bytes.

Artifacts:output/phase3_1/verification.json, writer_scale/results.json, writer_scale/writer_metrics.json. Reproducible helpers:create_phase3_1_dataset.py dan verify_phase3_1.py, keduanya hanya menggunakan path corpus/output sintetis yang diketahui. Verify helper menolak overwrite writer-scale output existing; gunakan output baru/arsipkan hasil lama untuk rerun. Tidak menjalankan OCR50.000gambar atau menetapkan SLA produksi.

## 10. Security dan known limitations

- Tidak ada external API/networkrequest yang ditambahkan, identitylookup/enrichment, biometrik, fallbackPaddle, database, dashboard, APIserver atau Laravel integration. Semua outputlokal, native test/runs OSnetworkdenied, parent/child Pythonguard aktif.
- Audit aktual 20 file agregat/teknis pada empat native runs tidak menemukan sentinel identitas fiktif, filename sumber atau absolute source path; mode file600 dan run directory700 terverifikasi.
- File/directorypermission600/700, outputbaruunique, raw OCR tidak disimpan. Structureddata/filename/source-relativepath hanya setelah --save-results; jangan menganggap failed/manifest aman dipublikasikan karena nama file dapat sensitif. Application terminal/log/agregat tidak memuat nama/NIK/alamat/filename sumber.
- Dataset/output tetap ignored Git, fixture/source memakai data fiktif. FileVault/inputpermission/non-cloudsync dan dasar pemrosesan sah tetap tanggung jawab operator; enkripsi storage tidak diasumsikan verified.
- Issuance heuristic konservatif, belum mencakup semua crop/layout/perspektif/background. Header tidak dipakai sebagai fallback. Missing/ambigu menghasilkan null; representative original KTP acceptance masih diperlukan.
- Local country alias table bukan seluruh ISOcountry dictionary. ExplicitWNAcountry tak dikenal tetap nullcode, perlu review/operator, tanpa external lookup.
- Main mapper memfilter nilai invalid/ambigu, tetapi format-valid high-confidence identity typo masih dapat lolos. READY bukan verifikasi identitas atau izin import. Masalah known-address Tahap2 tetap relevan.
- Input harus immutable sepanjang scan/run; scanner metadata snapshot bukan atomicfilesystemsnapshot. Sharedbasename ditangani manifest, bukan production dedup.
- JSONper-file atomic, bukan transaksi multi-file. Hardcrash/diskfull dapat menghalangi finalisasi/summary. Tidak persistent queue atau recoveryantar-sesi. Pembatalan graceful teruji.
- Writer50Ktest adalah50000object sintetik, bukan50000OCR/identitas. Native100corpusberulang bukan bukti long-run/thermal/productionaccuracy; hasil stability Tahap3tetap historis.

## 11. Definition of Done

- [x] Input directory, recursive JPG/JPEG/PNG, spasi/Unicode, hidden/symlink/outputfilters existing dipakai ulang
- [x] Apple Vision Accurate/id-ID beberapa gambar otomatis, correctiontrue dipertahankan, offline/nativeARM64teruji
- [x] Parser seluruh supportedfields, plus issued place/date berbasisrelativegeometry
- [x] Mapper23key tetap, nulls/format/gender/country/lifetime, sourcebasename asli
- [x] results.json JSONArray valid; failed.json dan summary.json terpisah
- [x] Original extraction/validation dan protectedreview/relativepathmanifest dipertahankan
- [x] Incrementalwriting/temporary/atomicpublish, tanpa menampung seluruhOCR, overwriteprotection
- [x] Gracefulcancel menghasilkan validpartialJSON
- [x] Parallelspawn/progress/resourceguard/retryexistingtetap berjalan
- [x] CLIlimit/explicit--all/dryrun/jsonlbackwardoption tersedia
- [x]239unit/regression dan7nativeintegration lulus
- [x] Native1/10/100 dan writer-only50000objects aktual diverifikasi json.load/schema
- [x] README lengkap:deskripsi,install,setup,running,output/review/testing/privacy
- [x] Laporan/schema/documentation tersedia; dependency/historicalreportsdipertahankan
- [ ] RepresentativeKTP asli berizin/accuracyacceptance/calibration:pendingoperatorlokal
- [ ] Multi-hourproductionstability/persistentrecovery:belum tersedia/di luarTahap3.1

## 12. Readiness untuk dataset asli

Aplikasi siap untuk **pilot lokal terbatas oleh operator** dengan limit10lalu100 pada data sah, tanpa memberikan dataset tersebut ke coding agent. Operator memeriksa semua field penting beserta source/manifest dan kebutuhan review, bukan hanya statusREADY/confidence. Jangan memakai JSON langsung sebagai import production tanpa acceptance/verifikasiyangsesuai. Seluruh50Ktetap memerlukan representatifaccuracyacceptance, calibration, kebijakanrecovery dan persetujuan eksekusi terpisah.

Tidak ada pemrosesan dataset asli secara otomatis, SQLite/dashboard/API/server/Laravel atau implementasi tahap berikutnya. Pekerjaan berhenti padaTahap3.1.
