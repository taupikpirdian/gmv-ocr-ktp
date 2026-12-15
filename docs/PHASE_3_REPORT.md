# Laporan Tahap 3 — Batch Processing & Parallel Worker

Verifikasi aktual 15 Desember 2026. Implementasi source Tahap3 selesai; native Apple Vision ARM64, unit/regression, benchmark dan stability sintetis telah dijalankan. Real-data acceptance/calibration dan persistent recovery tetap pending. Tidak memproses 50.000 gambar dan tidak melanjutkan Tahap4.

## 1. Existing project analysis

Source/config/dependency/tests dan laporan Tahap0–2 diperiksa sebelum perubahan. Baseline aktual:159 unit/regression lulus. AppleVisionEngine Accurate/id-ID, OCRResult pixel top-left, ExtractionPipeline, spatial KTPParser, ExtractionResult, KTPValidator/ValidationResult, private storage, safe logging dan offline guard digunakan kembali. Tahap1/2 source DoD terpenuhi; acceptance data asli dan calibration yang memang pending tidak diklaim selesai.

Gap penghambat: batch perlu membedakan transient/permanent processing errors tanpa mengurai traceback atau memuat identitas. Ditambahkan optional safe processing_error_code pada ExtractionResult/serializer/schema; transient errno image read dan TimeoutError diklasifikasikan aman. Warning/status existing tidak diubah maknanya. Anonymous ID menerima opaque doc_ identifier agar structured result terkait dengan job. Shared configuration menerima section batch. Tidak ada refactor besar parser/validator atau upgrade dependency.

Doctor aktual: macOS27.2.1, Apple M1 Pro, arm64 native,10 physical/10 logical cores,32GiB RAM, Python3.11.15; Vision tersedia dan id-ID didukung, Rosetta false. PaddlePaddle/PaddleOCR tidak terpasang pada .venv-vision. GPU/ANE tidak diprofilkan dan tidak diklaim.

## 2. Summary implementasi

Streaming discovery, bounded live-job queue, spawn worker pool, isolated OCR/parser/validation, bounded retries/restarts/timeouts, resource hysteresis, Rich progress/EMA ETA, P/R/Q dan Ctrl+C, summary-only/optional incremental JSONL, technical reports, dry-run, worker benchmark dan stability analysis tersedia. Default1worker/100dokumen; tanpa limit harus --all eksplisit. Pipeline tiap dokumen memakai satu OCR kecuali retry teknis yang sah; warm-up benchmark tambahan dicatat terpisah.

## 3. Final project structure

```text
src/ktp_extractor/
  cli.py, config.py, pipeline.py
  engines/, parsers/, processors/, validators/, evaluation/, utils/
  models/
    ocr_result.py, ktp_data.py, extraction_result.py, validation_result.py
    batch_job.py, batch_result.py, batch_progress.py
  batch/
    __init__.py, configuration.py, scanner.py, processor.py
    worker.py, worker_pool.py, control.py, progress_tracker.py
    resource_monitor.py, retry_handler.py, result_writer.py, reporter.py, benchmark.py
scripts/
  create_phase3_dataset.py, analyze_batch_stability.py
 tests/
  batch_fakes.py, test_batch_processing.py, test_batch_native.py
 docs/
  BATCH_PROCESSING.md, PHASE_3_REPORT.md, extraction.schema.json, validation.schema.json
```

Semua modul Tahap0–2, requirements/lock, historical benchmark dan laporan lama dipertahankan. Nama pipeline existing tetap src/ktp_extractor/pipeline.py; tidak menduplikasi business logic dalam batch/pipeline.py.

## 4. Daftar file dibuat dan diubah

Baru: seluruh13file pada batch/ di struktur di atas; tiga model batch; scripts/create_phase3_dataset.py dan analyze_batch_stability.py; tiga file test batch; docs/BATCH_PROCESSING.md dan PHASE_3_REPORT.md.

Diubah: Makefile, README.md, config.example.json, docs/extraction.schema.json, docs/validation.schema.json, src/ktp_extractor/cli.py, config.py, models/extraction_result.py, pipeline.py, processors/image_processor.py, utils/logger.py, validators/validation_rules.py. Tidak ada perubahan dependency/lock atau laporan historis.

Artifacts aktual lokal Git-ignored:1000salinan gambar fiktif, smoke10,12run benchmark100, medium500, stability1000, semua report benchmark/batch. Corpus1000 menyalin delapan synthetic images Tahap1, bukan1000identitas berbeda.

## 5. Batch processing architecture

DirectoryScanner -> bounded coordinator queue -> spawn WorkerPool -> existing ExtractionPipeline -> existing parser -> existing validator -> serializable BatchResult -> coordinator writer/tracker/report. Source path hanya internal job, tidak masuk report. Scalar validation/human state dipertahankan; READY bukan identity verification.

Discovery metadata-only tidak membuka gambar. Extension case-insensitive, hidden/symlink diabaikan, inaccessible directory dicatat safe code, output subtree dikecualikan. Ordering files sorted per-directory lalu sorted child directories; repeatable selama input immutable. Initial metadata inventory memberi total, discovery streaming memasok task, signature metadata akhir memeriksa perubahan. Bukan filesystem snapshot atau persistent manifest. ID path-v1 SHA256 root+relative path, truncated24hex; stabil pada lokasi sama, bukan content dedup.

## 6. Multiprocessing strategy

mp.get_context('spawn'), termasuk mode sequential1worker. Tidak fork native macOS state. Engine diinisialisasi dalam child, tidak mengirim native PyObjC object lewat IPC; hanya job/config/result Python serializable. Offline guard parent dan child. ObjC autorelease pool per task dan cleanup/gc berkala. Worker stdout/stderr ditekan untuk mencegah native traceback/path/identity leakage.

## 7. Worker lifecycle

Spawn -> initialize engine sekali -> optional benchmark warm-up -> ready barrier -> satu assigned task -> result -> reuse -> None sentinel -> close/gc/join. Monitoring process.is_alive/Pipe mendeteksi death. Task assigned yang belum terminal mendapatkan safe failure untuk bounded retry. Default2global restart, task timeout120s, start60s, shutdown130s; configurable. Recovery tidak aman membuat runFAILED dan pendingCANCELLED. Process diakhiri jika timeout/hang/shutdown deadline, bukan CPU tinggi.

Actual mock tests menguji os._exit unexpected termination, timeout, retrymax, init failure dan cleanup. Native run tidak mengalami restart/forced termination. Ini recovery terbatas dalam sesi; bukan crash recovery/persistent queue.

## 8. Queue management

Satu in-flight task per worker, coordinator waiting buffer dan outstanding ledger dibatasi queue_size+workers (default33/34/36/40 menurut worker). Completed payload/IDs tidak disimpan sepanjang run; retry memakai job sequence sama dengan attempt baru. Progress menolak result stale/duplicate. Benchmark menyimpan private semantic digests untuk maksimal1000dokumen saja; bukan mode batch biasa. Percentile reservoir4096 bounded, exact pada semua run teruji <=1000, approximation ditandai untuk run lebih besar.

## 9. Resource monitoring

psutil system RAM/available/CPU, parent+recursive-child sampled RSS, active tasks, free disk, throughput. Resource CSV ditulis incremental, sample default2s. Memory warn75%, submission pause85%, resume<=70%; max pause300s mencegah indefinite resource deadlock. Manual/resource pause independen, in-flight tetap selesai. Disk minimum256MiB dan I/O failures menghentikan submission secara aman. CPU tidak men-trigger kill.

Temperature/thermal pressure N/A, tidak direkayasa. RSS shared pages mungkin double counted; layanan Apple Vision di luar tree dapat tidak tercakup, peak sample dapat melewatkan spike. System CPU/memory juga mencakup aplikasi lain, bukan attribution khusus OCR.

## 10. Pause dan resume behavior

BatchControl API dan kontrol TTY P/R/Q; Ctrl+C menjadi graceful stop di parent, terminal/signal dipulihkan. Pause menghentikan submission saja, resume melanjutkan job yang belum selesai; stop tidak retry, drain in-flight, cancel pending, flush dan partial summary. State INITIALIZING/SCANNING/RUNNING/PAUSING/PAUSED/STOPPING/COMPLETED/CANCELLED/FAILED. SCANNING ditampilkan sebelum metadata inventory; progress OCR dimulai setelahnya.

Unit integration menggunakan thread/controller menguji pause/resume dan pembatalan serta count consistency. TTY fisik P/R/Q end-user interaction belum diuji manual, interface memakai termios/select dan fallback programmatic tersedia. Resume setelah app ditutup belum tersedia.

## 11. Retry strategy

Default max_attempts2 termasuk pertama, delay0.25s bounded exponential. Retryable hanya explicit transient image errno, temporary OCR timeout/recognition failure, resource memory error, worker termination dan task timeout. Corrupt/missing/unsupported image/dependency/init failure non-retryable. Tidak OCR ulang untuk invalid NIK, missing field, low confidence, unsupported document atau NEEDS_REVIEW. Unknown exception tidak dianggap transient. Tidak fallback/Paddle atau preprocessing otomatis.

## 12. Result writer implementation

ABC BatchResultWriter write/flush/close; SummaryOnlyWriter default tidak menyimpan identity payload; JSONLResultWriter hanya --save-results. Coordinator-only, O_EXCL create, file600/directory700, unique timestamp+random run ID, tanpa overwrite. JSONL incremental dan periodic fsync, best-effort tail rollback pada write failure. Hard power loss masih dapat meninggalkan last record tidak lengkap. Writer failure menghasilkan runFAILED dan records_written memungkinkan audit incomplete persistence; kalau disk penuh total, final report dapat gagal dibuat tanpa menimpa hasil lama.

Run directory berisi run_config.json, batch_summary.json, batch_report.md, processing_metrics.csv, error_summary.csv dan resource_metrics.csv. results.jsonl opt-in saja, tanpa raw OCR text. Default native run tidak membuat results.jsonl. Run config/report tidak menyimpan source path atau identity values. Structured output retain original extraction + separate normalized data dan human unreviewed.

## 13. CLI usage

```sh
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --workers 1 --limit 100
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --recursive --workers 4 --limit 500
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --workers 4 --limit 100 --save-results --output output/batch
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --recursive --dry-run
.venv-vision/bin/python -m ktp_extractor.cli benchmark-batch --input data/samples --workers 1,2,4,8 --limit 100 --repeat 3
```

Dry-run CLI aktual10files:10supported,702877bytes,0metadata errors, tanpa OCR; estimasi N/A tanpa chosen comparable baseline. Limit100 default; --all explicit. Common config.example.json tervalidasi, maxworkers8, output rawOCR ditolak. Makefile batch/benchmark-batch ditambahkan. Semua CLI Tahap1/2 tetap tersedia. Exit0run selesai,1coordinator/config/output fatal,130cancelled; per-document failed count harus dicek terpisah.

## 14. Hasil automated testing aktual

Final: **196 passed, 9 deselected, 5.76 s**, dua warning deprecated Typer/Click existing. Ini159 regression +37 test baru, mencakup scan recursive/extension/hidden/symlink/inaccessible/empty/invalid/limit/outputexclusion; spawn1/2/4; init/crash/timeout; bounded ledger; retries/permanent/max; dedupcounts/EMA ETA; programmatic pause/resume/cancel; resource warning/hysteresis/integration pause-resume; JSONL incremental/permissions/exclusive/partialrollback/diskfailure; reports/privacy; dryrunnoOCR; parent/child Python network guard; benchmark/reports/consistency.

```sh
.venv-vision/bin/python -m pytest -m 'not integration' -q
```

pip check: No broken requirements found. git diff --check bersih. Dependency warning cache pip non-writable tidak mengganggu pemeriksaan dependency dan tidak memerlukan perubahan environment. Tidak memakai data nasabah.

## 15. Hasil native integration testing aktual

Final: **5 passed,198deselected,2.92s** di Mac native ARM64 dengan network diblokir OS. Tiga regression native Tahap1/2 (correction false/true dan validation) ditambah dua native spawn batch1/2worker. Native benchmark aktual juga memverifikasi4/8worker. Tidak ada Paddle runtime.

```sh
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv-vision/bin/python -m pytest -m 'integration and not legacy' -q
```

Smoke10native1worker:2.315s,4.320images/s,9READY/1UNSUPPORTED,0failed/retry. OS sandbox deny-network diterapkan ke parent dan inherited children. Python socket guard juga diuji di parent/child mocks; guard Python sendiri bukan sandbox seluruh API native.

## 16. Benchmark 1,2,4,8worker

Dataset100image sintetis urutan/config sama; empat konfigurasi dijalankan terpisah, masing-masing3repeat. Accurate/id-ID, correctiontrue, EXIForientationtrue, preprocessinglainoff, thresholdpriority0.90 existing. Per-worker warm-up satu gambar, engine init/warmup/startup dicatat terpisah. Warmup tidak masuk100outcomes; headline elapsed mencakup metadata scan/startup/init/warmup/processing/shutdown/flush, tidak final aggregate rendering. Semua outcome100perrun:88READY,12UNSUPPORTED,0failed/retry.12run/1200document executions, bukan1200identitas unik.

| Metric | 1worker | 2workers | 4workers | 8workers |
|---|---:|---:|---:|---:|
| Documents/run |100|100|100|100|
| Mean total s |17.465|8.417|5.562|5.020|
| Images/s |5.726|11.880|17.978|19.921|
| Mean P95 pipeline ms |193.120|168.080|190.837|421.509|
| Peak sampled RSS GiB |0.281|0.453|0.804|1.495|
| Average system CPU % (mean runs) |33.86|35.34|49.52|52.68|
| Peak system CPU % |60.0|45.1|57.6|55.5|
| Mean engine init/worker ms |246.896|243.161|270.535|286.828|
| Speedup |1.000|2.075|3.140|3.479|
| Parallel efficiency |1.000|1.037|0.785|0.435|
| 50K hours extrapolation |2.426|1.169|0.773|0.697|
| Structured result consistency |true|true|true|true|

Efficiency>1 pada2worker adalah hasil timing/cache/system variation yang terukur, bukan klaim scaling ideal. Konsistensi membandingkan semantic data+normalized values+document/validation/field statuses; confidence jitter dan timing dikecualikan. Bukan bukti correctness/accuracy. Historical known high-confidence address errors Tahap2 tetap relevan.

Reports aktual: output/benchmark/batch/phase3-measured/{worker_comparison.json,worker_comparison.csv,worker_benchmark.md,resource_metrics.csv,processing_details.csv}; per-run init/warmup/latency/CPU/RSS detail dalam runs/. Tidak ada raw values/path/digest pada report.

## 17. Memory stability test

| Test | Workers | Documents | Elapsed s | Images/s | Peak RSS GiB | Failed/retry/restart |
|---|---:|---:|---:|---:|---:|---|
| Smoke |1|10|2.315|4.320|0.263|0/0/0|
| Medium |8|500|18.304|27.317|1.553|0/0/0|
| Stability |4|1000|44.977|22.234|0.815|0/0/0|

Medium:438READY/62UNSUPPORTED,500unique technical rows,0missing/duplicates, queue peak40/40. Stability:875READY/125UNSUPPORTED,1000unique rows,0missing/duplicates, queue peak36/36. Workers all joined normally,0forced termination. No native resource pauses observed; guardbehavior tested through mocked samples.

After initial20% elapsed,4worker RSS first866140160bytes -> last859668480, sampled peak874643456, late change−6.17MiB. Firstquarter pipeline mean177.376ms -> lastquarter168.078ms, tidak ada latency degradation pada run ini.23resource samples; stable late memory on this short test, bukan proof bebas leak.

8worker medium after20%:1583104000 ->1662582784bytes, late+75.80MiB, sampled peak1667350528. Firstquarter309.232ms -> last253.623ms;10resource samples. Ada kenaikan RSS selama run pendek8worker, belum bukti leak dan belum cukup menyebut long-run plateau. Ini alasan tidak menetapkan8sebagai produksi. Analisis reproducible: scripts/analyze_batch_stability.py menerima run directory dan hanya membaca technical CSV/summary.

5000extended optional belum dijalankan. Stability corpus mengulang8gambar, durasi kurang semenit; stress beberapa jam/native pool lifetime panjang tetap pending sebelum produksi.

## 18. Recommended worker configuration

Default tetap1 untuk development/control baseline. **4worker adalah kandidat awal pengujian lanjutan lokal**, karena17.978images/s pada benchmark100,0.804GiB peak, hasil konsisten dan1000image stability tanpa growth berkelanjutan.8worker tercepat19.921images/s pada100 (sekitar10,8% di atas4), tetapi1.495GiB peak dan P95 lebih tinggi;500run menunjukkan peningkatan RSS yang masih perlu diuji lebih lama.2worker alternatif footprint lebih kecil.

Ini bukan worker count produksi. Corpus/length berbeda tidak boleh dianggap controlled direct throughput comparison antara500/1000. Thermal pressure tidak diketahui dan real KTP/workload belum representatif. Long-run representative acceptance tetap diperlukan.

## 19. Estimated duration50.000

Ekstrapolasi headline benchmark100:1worker2.426h,2worker1.169h,4worker0.773h,8worker0.697h. Formula50000/measured end-to-end images/s/3600. Stability4worker1000 menghasilkan0.625h, medium8worker5000.508h; startup amortization, cache dan systemvariation memengaruhi angka. Bukan aktual50K, throughput target, SLA atau janji produksi; tidak memasukkan human review/real distribution/storage recovery.

## 20. Known issues dan limitations

- Native framework macOS27.2.1/PyObjC11.1 teruji di device ini; versi perangkat lain perlu verification, tidak upgrade dependency.
- No persistent queue/database/crash recovery/resume antar-sesi; hard shutdown dapat incompleteJSONL, run ulang tidak otomatis dedup.
- Input immutable diperlukan; signaturemetadata bukan snapshot dan race file/symlink replacement tidak tereliminasi sepenuhnya.
- Scanner sorting O(lebar directory terbesar); coordinator/result ledger bounded dan tidak membaca seluruh gambar ke RAM.50Kmetadata scale tidak diuji50Kfile aktual pada tahap ini.
- Default resourcepeak sampled, RSS bukan total resource Vision; thermal N/A. System CPU mencakup aplikasi lain.
- TTY keyboard interaction manual pending; programmatic controls/cancellation tested. Force termination last resort pada hang tidak menjamin flush native in-flight, outcome dilaporkanfailed/cancelled.
- Full disk dapat menghalangi final report; existing results tidak ditimpa. Last-record rollback best effort, bukan transactiondurability.
- Latency reservoir approximate>4096, benchmarkdigests bounded<=1000; no raw output untuk audit OCRdefault.
- Dataset berulang/fiktif bukan akurasi produksi; READY masih dapat typo identity/address walau confidence tinggi, sebagaimana laporanTahap2.
- Medium/stability tidak cukup membuktikan beberapa jam tanpa memorygrowth/thermaldegradation.5000optional pending.

## 21. Security verification

Audit aktual atas 95 file report teknis: tidak ditemukan sentinel nama/NIK fiktif atau source path; seluruh file mode0600 dan default stability tanpa results.jsonl.

Actual native test/benchmark/stability memakai OS deny-network; offline guard parent+worker terpasang dan diuji. Tidak ada API client/external lookup/enrichment/facial processing/additionalAI/Paddle/db. Source image hanya dibaca; synthetic generator hanya menyalin corpusfiktifknownpath, tidak membaca samplesnasabah.

Default workers mengembalikan safe metadata tanpa structured identity payload; private digest hanya boundedbenchmark dan tidak dipublikasikan. Report/config/metrics tidak memuat sourcepath/nama/NIK/alamat/rawOCR. Mock sentinelPII dan safecode/CLI tests lulus. Structured personal JSONL perlu --save-results dan permission600/700; exclusive output dan fsync/partialfail tested. `.gitignore` tetap mengabaikan dataset/output/env. FileVault/operator inputpermissions/non-cloudsync tetap tanggung jawab deployment; status enkripsi tidak diasumsikan verified.

## 22. Definition of Done checklist

- [x] Existing Apple Vision, parser, validator, regressions tetap berjalan tanpa Paddle
- [x] Streaming recursive scanner, extension/filter/limit/outputexclusion tersedia
- [x] Sequential dan spawn parallel1/2/4/8 native teruji
- [x] Once-per-worker engine init, bounded queue/ledger, safe lifecycle/timeouts/recovery
- [x] Rich progress, actual counts, smoothed ETA, CPU/RSS/memory/disk monitoring
- [x] Hysteresis resourceguard dan in-session pause/resume tersedia/automatedtested
- [x] Graceful cancellation, boundedretry, isolatederror, duplicateprevention
- [x] Summary-only default, explicit privateincrementalJSONL, technicalreports
- [x] Batch CLI/dryrun/workerbenchmark, explicit--all, previousCLIcompatible
- [x] Workerbenchmark3repeats, smoke10/medium500/stability1000 actual
- [x]196 unit/regression dan5native tests lulus; dependency unchanged/pipcheck
- [x] Offline parent/worker, no personal applicationlogs/rawOCRdefault
- [x] README/BATCH_PROCESSING/PHASE_3_REPORT tersedia
- [ ] Manual P/R/Q TTY acceptance:pending (programmatic control tested)
- [ ] Extended5000/multi-hour representative stability:optional/pending
- [ ] Real authorized datasetaccuracy/thresholdcalibration/productionacceptance:pending
- [ ] Persistentrecovery dan persetujuan sebelumproduction50K:pending Tahap4/acceptance

## 23. Readiness untuk Tahap4

Batch source/interface siap menjadi fondasi persistent manifest/storage/recovery pada Tahap4: stableopaquejobIDs, explicit attempt/status, safe terminal outcome, coordinator-only writer abstraction dan aggregate telemetry tersedia. Belum ada SQLiteResultWriter/database/queuepersistent atau recoveryantar-sesi. Belum production-ready untuk50K hingga representative accuracy, calibration, long-run acceptance, persistentrecovery dan persetujuan pengguna terpenuhi. Pekerjaan berhenti padaTahap3.
