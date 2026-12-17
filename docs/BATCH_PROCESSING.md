# Batch Processing — Tahap 3

Kolom pekerjaan dikosongkan bila nilai OCR mengandung angka (termasuk tanggal seperti `08-02-20-12`) atau tidak mengandung huruf. Angka tidak dihapus untuk membentuk pekerjaan baru. Aturan berlaku pada validasi scan dan ekspor ulang hasil lama, dengan data OCR asli tetap tersimpan. Pekerjaan merupakan field opsional, sehingga pengosongan ini sendiri tidak mewajibkan review.

Seluruh field identitas hasil ekspor memakai pembersihan simbol sisa OCR, termasuk di tengah nilai: `_: KARYAWAN SWASTA` menjadi `KARYAWAN SWASTA`. Huruf, angka, serta tanda baca bermakna dalam nama, gelar, alamat, nomor SIM, dan tanggal dipertahankan. Spasi dirapikan dan nilai yang hanya berisi simbol dikosongkan. Nama/path file, kode status, dan data OCR asli tetap dipertahankan.

Kolom **Lokasi File** di ketiga workbook memakai `identities/{folder_input}/{relative_path}`, misalnya `identities/2017/foto.jpg`. Subfolder input tetap dipertahankan, misalnya `identities/2017/pelanggan/foto.jpg`. Nama folder input diambil dari `input_path`; saat ekspor ulang dibaca dari `summary.json`. Manifest tetap menyimpan relative path asli.

Hasil READY juga disalin terkompres ke `success-images/` saat finalisasi JSON dengan `--save-results`, memakai pengaturan yang sama dengan review-images. Item dengan review tambahan dari mapper tetap di review-images. `success_images.csv` menyimpan lokasi/ukuran/status kompresi dan `summary.json` mencatat `success_images_directory` serta `success_images`. Untuk run lama: `python -m ktp_extractor.cli copy-success-images --run <folder_run> [--input <folder_input_sekarang>]`.

Salinan `failure-images/` juga dikompres memakai pengaturan review-images (JPEG quality75, sisi maksimal1600, PNG optimize). File sumber tetap utuh. `copy-failure-images` dapat mengompres salinan asli dari run lama; tujuan yang sudah berisi data lain tidak ditimpa. Gambar yang tidak dapat didekode tetap disalin utuh dengan status UNREADABLE. `failure_images.csv` mencatat ukuran/status per file dan `summary.json` menyimpan statistik `failure_images`.

Saat copy, `failure-images/` dan `review-images/` dibagi ke `batch-001/`, `batch-002/`, dan seterusnya, maksimal 20 gambar per batch pada masing-masing kategori. Urutan mengikuti manifest; gambar kategori lain tidak ikut dihitung. Nama file dan subfolder relatif input dipertahankan di dalam batch. CSV mencatat lokasi tujuan lengkap, misalnya `review-images/batch-002/pelanggan/foto.jpg`. Menjalankan ulang copy memperbarui CSV ke lokasi baru; salinan lama di luar folder batch tidak dihapus otomatis.

Batch menggunakan Apple Vision Accurate, strict `id-ID`, parser dan validator existing. Default satu worker, queue 32, limit development 100. Tidak ada Paddle, database, persistent queue, production deduplication atau resume antar-sesi. READY adalah pemeriksaan otomatis awal, bukan human verification atau izin import.

## Pemakaian

Gunakan Python native ARM64 3.11 dan environment Apple-only yang sama dengan Tahap 2. Dependency dan lock tidak diubah.

```sh
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --workers 1 --limit 100
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --recursive --workers 4 --limit 500
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --workers 4 --limit 100 --save-results --output output/batch
.venv-vision/bin/python -m ktp_extractor.cli batch --input data/samples --recursive --dry-run
.venv-vision/bin/python -m ktp_extractor.cli benchmark-batch --input data/samples --workers 1,2,4,8 --limit 100 --repeat 3
```

Tanpa limit hanya dengan `--all` eksplisit. Jangan memakai flag ini untuk 50.000 KTP sebelum acceptance, calibration, persistent recovery dan persetujuan pengguna. Dry run hanya membaca metadata; tidak membuat engine atau membuka gambar. Estimasi dry run N/A jika tidak ada baseline terpilih yang representatif. `--no-recursive` tersedia. CLI lama dipertahankan. Exit 0 selesai (termasuk document failures yang terisolasi), 1 kegagalan coordinator/config/output, 130 cancelled. Lihat summary.failed untuk outcome gambar gagal.

## Arsitektur dan discovery

`DirectoryScanner -> bounded live-job queue -> spawn WorkerPool -> ExtractionPipeline -> KTPParser -> KTPValidator -> coordinator -> writer/progress/report`.

Scanner metadata-only, streaming per-directory, case-insensitive JPG/JPEG/PNG, hidden dan symlink diabaikan, tidak mengikuti symlink directory. Inaccessible directory/file metadata dicatat dengan safe code. Urutan: files pada directory saat ini disortir casefold/name, lalu child directories dengan urutan yang sama. Memory sorting mengikuti lebar directory terbesar, bukan seluruh manifest atau isi gambar.

ID `doc_` adalah truncated SHA-256 root absolut + relative path dengan namespace `path-v1`. Stabil pada root/path yang sama, bukan content dedup atau hash identitas; pindah root/rename mengubah ID. Source path hanya internal job, tidak dipublikasikan. Metadata scan awal menentukan total; discovery kedua memasok job; signature akhir mengecek perubahan metadata terhadap inventory awal. Input harus tetap immutable sepanjang run. Pemeriksaan ini bukan atomic filesystem snapshot atau persistent manifest; perubahan dan race berkas tidak dapat dipulihkan lintas sesi.

Output subtree dan root `output/` dikecualikan. Input yang berada dalam output ditolak. File asli tidak diubah, dihapus, dipindah atau dibuka ketika scanning.

## Worker lifecycle dan queue

Semua mode memakai multiprocessing `spawn`, termasuk sequential satu worker. Satu instance engine per worker, diinisialisasi di child; tidak memakai fork. Child menginstal offline guard, mengabaikan SIGINT, menonaktifkan third-party stdout/stderr, dan hanya menerima serializable Python job/config. Native PyObjC object tidak dikirim melalui Pipe. Native autorelease pool per gambar dan gc berkala melepaskan resource; gambar/raw OCR tidak disimpan lintas task.

Coordinator mengirim paling banyak satu task per worker. Total outstanding (waiting + in-flight + retry) dibatasi `queue_size + workers`. Ledger menyimpan hanya job hidup, bukan seluruh hasil/ID selesai. Sequence dan attempt mencegah double counting. State job PENDING/PROCESSING/RETRYING/COMPLETED/FAILED/CANCELLED terpisah dari READY/NEEDS_REVIEW/FAILED/UNSUPPORTED. Job COMPLETED dapat NEEDS_REVIEW atau UNSUPPORTED.

Worker death dideteksi melalui lifecycle/Pipe; assigned job mendapatkan safe failure dan boleh retry. Restart global default maksimal dua. Start/task timeout configurable; recovery tidak aman menghentikan submission, membatalkan task tersisa dan melaporkan FAILED. Task yang macet dibatasi timeout dan process dapat diakhiri hanya pada kondisi ini atau shutdown deadline, bukan CPU tinggi. Ini bounded in-session recovery, bukan crash recovery penuh.

## Konfigurasi

`config.example.json` memakai section `batch` bersama `ocr/extraction/preprocessing/validation`; `--config` membaca section ini. Semua konfigurasi divalidasi. Maximum worker hard cap 8; CLI worker override tetap menghormati configured max_workers. Output JSONL personal membutuhkan `--save-results` eksplisit, walaupun config menyebut true. Raw OCR export tidak didukung.

- `workers=1`, `max_workers=8`, `recursive=true`, `queue_size=32`.
- `retry.enabled=true`, `max_attempts=2` termasuk percobaan pertama; backoff 0,25 detik eksponensial terbatas.
- Resource sample 2 detik; memory warn75%, pause85%, resume70%; pause timeout300 detik; minimum free disk256MiB.
- Progress interval1 detik, flush interval1 detik.
- Worker startup timeout60 detik, task timeout120 detik, shutdown deadline130 detik, max_worker_restarts2.

## Resource guard dan kontrol

psutil mengukur total/available/system RAM, system CPU, coordinator + recursive child RSS, free disk dan active workers. CPU sample pertama N/A. Suhu CPU dan RPM kipas dibaca melalui AppleSMC pada macOS jika tersedia; akses sensor yang ditolak atau tidak didukung menghasilkan N/A tanpa menghentikan OCR. Thermal pressure tetap N/A. CPU tinggi tidak memicu forced termination. System memory termasuk aplikasi lain. RSS adalah sampled process-tree RSS; shared pages dapat double count dan layanan macOS/Vision di luar tree mungkin tidak tercakup. Peak adalah peak sample, bukan jaminan menangkap setiap spike.

Progress terminal menampilkan resource pada baris tersendiri: `CPU sistem` (%), `RAM sistem` (% dan used/total GiB berdasarkan total dikurangi available), serta `RAM OCR` (RSS coordinator dan worker dalam GiB). Angka terakhir tetap terlihat di antara interval pengukuran; default resource diperbarui setiap 2 detik. Baris status, jumlah hasil, dan kecepatan dipisahkan agar resource tetap terbaca di terminal 80 kolom. CPU sistem mencakup seluruh aplikasi; RAM OCR hanya process tree aplikasi ini. Mulai proses batch baru untuk memakai tampilan yang diperbarui.

Baris `Suhu CPU` menampilkan suhu tertinggi dari sensor CPU `Tp01`–`Tp16` yang tersedia pada Apple Silicon, atau `TC0P` pada Intel; suhu ini bukan rata-rata seluruh chip. `Kipas 1`, `Kipas 2`, dan seterusnya menampilkan RPM aktual dari `F0Ac`, `F1Ac`, dan seterusnya sesuai `FNum`. Angka 0 RPM adalah pembacaan sah; tanpa kipas ditampilkan hanya jika jumlah kipas terbaca 0. Reader memakai IOKit/ctypes bawaan tanpa instalasi paket tambahan atau sudo, dan hanya menjalankan perintah baca/key-info AppleSMC. Ketersediaan bergantung model Mac dan izin OS. Bentuk ABI dan tipe sensor dapat dibandingkan dengan [go-smc](https://github.com/caseymrm/go-smc). Tidak ada perubahan kontrol kipas atau aturan pause/stop otomatis.

`resource_metrics.csv` mencatat `temperature_celsius` dan `fan_speeds_rpm` (array JSON per indeks kipas, atau null bila tidak tersedia). Bagian `resources` pada `batch_summary.json` menyimpan pembacaan sensor terakhir dan `peak_temperature_celsius`; nilai yang tidak tersedia tetap null.

Memory85% menghentikan submission; in-flight diselesaikan. Resume hanya <=70% (hysteresis). Warning75% aman tanpa data pribadi. User pause dan resource pause independen; user resume tidak mem-bypass resource guard. Disk minimum diperiksa untuk seluruh report/output. Resource pause mempunyai timeout agar batch tidak macet tanpa batas; keyboard tetap responsif.

Pada TTY: P pause, R resume, Q stop. Non-TTY memakai public `BatchControl.pause/resume/stop()` dari thread/controller dalam sesi yang sama. Ctrl+C ditangani parent sebagai graceful stop; original signal dan terminal mode dipulihkan. Pause hanya submission, tidak menyela OCR in-flight. Stop mencegah retry/submission baru, menyelesaikan in-flight, menandai pending sebagai CANCELLED, flush dan menulis partial summary. Tidak ada resume setelah proses ditutup.

State: INITIALIZING, SCANNING (metadata phase), RUNNING, PAUSING, PAUSED, STOPPING, COMPLETED, CANCELLED, FAILED. CLI pertama merender setelah inventory metadata tersedia. Total metadata scanning bukan progress OCR.

Nomor SIM yang tidak tertangkap karena observasi OCR masa berlaku menumpangi baris nomor mendapatkan maksimal satu retry area teks, memakai instance Apple Vision yang sama. Ini pemulihan ekstraksi internal, bukan retry job/worker dan tidak menambah `retry_attempts`. Dokumen lain tetap satu pembacaan; tambahan durasi dihitung dalam `ocr_ms` dan total processing. Detail syarat dan pembatasan ada di KTP_PARSER.md.

Progress memakai actual terminal outcomes; processed=READY+NEEDS_REVIEW+FAILED+UNSUPPORTED, cancelled terpisah; pending=selected total-terminal. Retry tidak menambah processed. EMA throughput alpha0,3 diperbarui minimal0,5 detik; ETA N/A sebelum dua hasil atau saat pause/stop. Display dibatasi configured interval. Overall images/s=processed/actual elapsed; cancelled tidak dihitung throughput.

## Retry dan error isolation

Retry hanya TEMPORARY_IMAGE_READ_ERROR (errno transient), TEMPORARY_OCR_ERROR (termasuk timeout native yang dikenali), TEMPORARY_RESOURCE_PRESSURE, WORKER_TERMINATED, TASK_TIMEOUT. Unknown exceptions tidak diasumsikan transient. Missing/corrupt/unsupported-format/dependency/init errors tidak diulang; unsupported document, missing field, invalid NIK, low confidence dan NEEDS_REVIEW tidak menyebabkan OCR ulang. Tidak ada fallback engine atau pengulangan OCR dengan preprocessing lain.

Sebelum OCR, preprocessing melakukan orientasi EXIF lalu pelurusan piksel (`deskew: true`) jika kemiringan 3–25° terdeteksi dengan cukup konsisten. Sudut kecil, bukti garis lemah, atau transformasi yang tidak aman dibiarkan utuh. Seluruh bingkai dipertahankan dengan kanvas tambahan; sumber dan salinan arsip terkompresi tidak diganti oleh gambar hasil normalisasi. Normalisasi tidak memulihkan teks yang buram, terhapus, atau kartu yang tertekuk. Rotasi 90/180° tanpa EXIF belum ditangani tahap ini.

Koreksi perspektif tersedia lewat `preprocessing.perspective: true`, tetapi default `false`: uji OCR lokal menemukan perubahan nama yang salah pada salah satu kontrol. Pelurusan sudut kecil di bawah 3° juga dinonaktifkan berdasarkan perbandingan tersebut. Perspektif hanya diterapkan bila terdeteksi satu batas kartu yang sesuai dan transformasi aman; beberapa kartu dalam satu gambar tidak dipotong menjadi satu kartu. Untuk mematikan seluruh normalisasi geometri, set `deskew: false` dan `perspective: false`. Tahap ini tetap menggunakan satu inferensi OCR per gambar.

Uji lokal 16 Desember 2026 dengan default akhir: 530 gambar review dan 100 kontrol READY dari run `run_20261216_1119_2018`. Seluruh kontrol tetap READY dengan NIK/nama/jenis dokumen sama; hanya 4 kontrol memenuhi syarat pelurusan akhir, sehingga pengujian ini bukan jaminan akurasi umum. Status review turun menjadi 527. Pemeriksaan visual tiga perpindahan READY menemukan dua identitas terbaca sesuai gambar dan satu nama masih tercampur dari beberapa dokumen dalam satu foto. Karena itu penurunan status review tidak boleh dianggap bukti ketepatan identitas. Output utama run sebelumnya tidak diganti oleh eksperimen ini; untuk gambar berisi beberapa dokumen, normalisasi tidak menyelesaikan pemisahan identitas.

Worker exception/traceback/path tidak dicetak. ExtractionResult mempunyai optional safe `processing_error_code` untuk membedakan kegagalan teknis; warning parser/validator lama tetap dipertahankan. Per-gambar failure tidak menghentikan gambar lain. Coordinator/storage fatal menghentikan submission untuk menjaga integritas.

## Output incremental dan konsistensi

Setiap run memakai UTC timestamp + random suffix dalam directory700 baru:

```text
output/batch/run_YYYYMMDD_HHMM_namafolder/
  run_config.json
  batch_summary.json
  batch_report.md
  processing_metrics.csv
  resource_metrics.csv
  error_summary.csv
  results.jsonl          # hanya --save-results
```

File600, exclusive create tanpa overwrite. Coordinator satu-satunya writer. Default SummaryOnlyWriter hanya menghitung record; technical CSV tidak menyimpan nilai, source path, raw OCR atau digest. JSONL opt-in memuat metadata outcome dan `result` structured extraction+validation; original extraction, normalized data dan human_verification_status unreviewed dipertahankan. Failed/cancelled job dapat tidak mempunyai structured result.

JSONL flush/fsync berkala; write failure mencoba truncate record parsial dan graceful stop. Bila disk benar-benar penuh, final report mungkin tidak dapat ditulis: CLI safe error, hasil lama tidak ditimpa. Hard shutdown masih dapat meninggalkan record terakhir tidak lengkap; JSONL bukan database transaksional atau persistent recovery. Bandingkan storage.records_written dengan terminal counts untuk audit output tidak lengkap.

Summary invariant pada discovery immutable lengkap: discovered=processed+cancelled+pending. COMPLETED hanya bila discovery habis dan seluruh target terminal. File berubah/inventory mismatch menghasilkan FAILED. Memory ledger bounded; latency percentile menggunakan deterministic reservoir4096 (exact <=4096, approximate setelahnya); semua technical durations tetap di CSV.

## Benchmark dan stabilitas

`benchmark-batch` menguji konfigurasi terpisah, bukan bersamaan; worker1 wajib sebagai baseline, repeat default3, limit1..1000. Setiap worker warm-up satu gambar awal; gagal warm-up menghasilkan safe failure. Engine init/warm-up/startup dicatat terpisah; warm-up tidak masuk document counts. Headline throughput elapsed mencakup scan, startup, initialization/warm-up, seluruh document, worker shutdown dan flush; final aggregate report rendering tidak termasuk. Processing latency adalah measured pipeline image->validation, bukan queue wait atau process startup.

Speedup=mean elapsed1/mean elapsedN; efficiency=speedup/N. 50K hours=50000/end-to-end images/s/3600, selalu ekstrapolasi. Nilai structured dibandingkan private semantic digest dalam memory (data, normalized data, document type, validation status, human status dan field validation statuses); timing/confidence numerical jitter dikecualikan. Tidak mempublikasikan digest atau nilai. Konsistensi bukan akurasi.

Output `worker_comparison.json/csv`, `worker_benchmark.md`, `resource_metrics.csv`, `processing_details.csv`; rincian run pada subdirectory runs. Output benchmark existing ditolak. Input immutable, urutan/config sama. Profil tercepat pada corpus sintetis hanya kandidat untuk pengujian lanjutan; default tetap1.

Buat synthetic-only corpus dengan `scripts/create_phase3_dataset.py`, yang menyalin delapan gambar fiktif Tahap1 (bukan 1000 identitas berbeda). Smoke10, comparison100x3x4, medium500 dan stability1000 diukur terpisah. 5000 optional. Pengulangan synthetic images menguji resource/queue, bukan akurasi produksi atau keragaman nasabah.

## Testing dan keamanan

```sh
.venv-vision/bin/python -m pytest -m 'not integration' -q
RUN_OCR_INTEGRATION=1 sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv-vision/bin/python -m pytest -m 'integration and not legacy' -q
```

Parent dan worker memasang Python socket audit guard. Native network diblokir pada integration/benchmark melalui OS sandbox; Python guard sendiri tidak menyandbox seluruh API native. Semua gambar/fixtures pengujian fiktif. Dataset/output/env tetap Git-ignored. Input permission tidak diubah otomatis; operator membatasi directory input700 dan file600, memakai FileVault/local encrypted disk serta menghindari cloud-sync. Tidak ada external lookup/API, biometrik, face recognition atau raw identity log.

Tahap4 (persistent storage/recovery) memerlukan persetujuan terpisah. Production50K juga menunggu representatif accuracy acceptance dan threshold calibration; READY tidak menghilangkan kebutuhan tersebut.

## Perubahan Tahap 3.1 — output aktif

Default `--save-results` sekarang menghasilkan JSON Array bisnis melalui mapper terpisah: `results.json`, `failed.json`, `summary.json`. Seluruh key selalu tersedia, field disabled/ambigu menjadi null. JSONL internal lama masih dapat dipilih dengan `--output-format jsonl`; default tanpa --save-results tetap summary-only.

Format JSON juga otomatis membuat tiga workbook: `ready_result.xlsx` (READY), `review_result.xlsx` (NEEDS_REVIEW), dan `failed_result.xlsx` (FAILED, UNSUPPORTED, CANCELLED). Pembagian mengikuti status akhir dari mapper, termasuk review tambahan saat ekspor. Setiap file mendapat tepat satu baris dalam salah satu workbook; kategori kosong tetap mempunyai header. Excel memuat status, keterangan, kode error, semua field ekstraksi, relative path, dan No HP Nasabah dari basename gambar. Nomor berawalan 08/628/+628 dipertahankan sebagai teks; suffix salinan seperti -1 diabaikan. Jika tidak ditemukan satu nomor yang jelas, kolom kosong disertai catatan. `phone_number` juga ditambahkan ke JSON bisnis dan failed JSON. Nomor identitas 16 digit tidak diperlakukan sebagai nomor HP.

Folder run mengikuti `run_YYYYMMDD_HHMM_namafolder` memakai jam lokal dan basename input (spasi menjadi underscore); tabrakan nama mendapat suffix numerik. Format JSON dengan `--save-results` menyalin semua gambar FAILED/UNSUPPORTED dalam manifest ke `failure-images/` saat finalisasi, termasuk run parsial. Struktur relative path dipertahankan, sumber tidak diubah, folder700/file600. Kegagalan menyalin menggagalkan finalisasi; salinan existing dengan isi berbeda tidak ditimpa. `summary.json` mencatat `failure_images_directory` dan `failure_images_copied`. Untuk run lama: `python -m ktp_extractor.cli copy-failure-images --run <folder_run> [--input <folder_input_sekarang>]`.

Gambar sukses yang NEEDS_REVIEW atau memerlukan review tambahan dari mapper disalin ke `review-images/` dan dikompres sebelum disimpan. Nama/path dan format asli dipertahankan. Batas sisi1600, JPEG quality75 optimized/progressive, PNG optimize/compress_level9. Jika encoding tidak lebih kecil, gunakan salinan asli (ALREADY_SMALL); gambar yang tidak dapat didekode tetap disalin dengan status UNREADABLE. Tidak ada perubahan pada sumber. Semua gambar review tetap tercakup, dengan permission folder700/file600. `review_images.csv` menyimpan relative path dan ukuran/status kompresi tiap gambar; summary mencatat `review_images_directory` serta statistik `review_images`. Run lama: `python -m ktp_extractor.cli copy-review-images --run <folder_run> [--input <folder_input_sekarang>]`.

Workbook ditulis streaming tanpa dependency tambahan, header dibekukan dan tersedia filter. Seluruh cell data bertipe teks, termasuk NIK dan nomor HP. Excel dibentuk dari manifest + technical JSONL setelah writer ditutup, dengan pemeriksaan kesamaan ID dan jumlah record total ketiga workbook. `summary.json` menyimpan nama file pada `excel_files` (ready/review/failed), serta total baris pada `excel_records`. Saat run tidak COMPLETED, masing-masing nama memakai suffix `.partial.xlsx`. Run JSON lama dapat dikonversi tanpa scan ulang menggunakan `python -m ktp_extractor.cli export-excel --run <folder_run>`; output existing ditolak. Mode JSONL internal tidak membuat Excel.

JSON Array ditulis incremental ke temporary file600, ditutup tanpa trailing comma, fsync, lalu atomic rename dalam private unique run directory. Pembatalan graceful memakai results.partial.json/failed.partial.json. Tidak ada persistent crash recovery. Hasil paralel mengikuti urutan completion, bukan janji urutan scanner; manifest.csv menyimpan zero-based output_index dan relative path agar duplikasi basename dapat ditelusuri.

Nama file asli hanya masuk output bisnis/failed dan protected manifest ketika operator memakai --save-results. Tidak dimasukkan application log/terminal/report agregat. technical_results.jsonl memakai writer internal existing untuk original extraction/validation, tanpa raw OCR; manifest menambahkan export issue/review marker. summary.json memakai disposition ekspor (unknown document masuk failed; field suppressed dapat menambah review), sedangkan batch_summary tetap mempertahankan counts validation pipeline. Keduanya diberi konteks terpisah.

Default batch JSON mengaktifkan seluruh20field internal; konfigurasi enabled_fields eksplisit dihormati. Ditambahkan tempat_penerbitan/tanggal_penerbitan berdasarkan footer geometry relatif. Detail schema, actual native verification1/10/100 dan writer50K: [PHASE_3_1_REPORT.md](PHASE_3_1_REPORT.md). Panduan instalasi/setup/running terbaru: [README.md](../README.md).
