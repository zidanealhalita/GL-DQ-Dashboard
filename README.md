# GL Data Quality & Close Monitor (Streamlit)

**Pipeline pembersihan data GL, kontrol kualitas, dan monitor monthly close, plus kesehatan automation.**

Dibangun oleh **Muhammad Zidane Alhalita** (Data Analyst, Finance Analytics) dengan Python, pandas, Plotly, dan Streamlit.

> **Masalah bisnis:** waktu analis habis untuk menyiapkan data, dan masalah di sumber data baru ketahuan setelah laporan terbit.
> Dashboard ini memindahkan pemeriksaan itu ke hulu: data dibersihkan dengan jejak audit, setiap masalah punya severity dan tindakan, dan hasilnya direkonsiliasi ke control total sebelum laporan dipakai.

**Skill yang ditunjukkan:** data-quality checks, validasi dan integrasi multi-sumber, otomasi pelaporan, troubleshooting.

## Halaman

| # | Halaman | Isi |
|---|---------|-----|
| 1 | **Cleaning Pipeline** | 11 langkah pandas yang meniru Power Query (parse 5 notasi tanggal, angka teks & kredit `(1,234)`, trim/standarisasi cost center & GL, standarisasi mata uang, konversi FX, dedup). Pilih langkah untuk melihat contoh sebelum -> sesudah. Unduh CSV hasil. |
| 2 | **DQ Scorecard** | 14 rule (duplikat, master data tidak valid, akun tidak ter-map, outlier x100, posting lintas periode, late posting, dll). Tiap temuan punya severity dan tindakan: *auto-fix*, *raise ke data owner*, atau *review*. Ada backtest ke `injected_issues.csv`. |
| 3 | **Reconciliation** | Data bersih vs `reference_actuals_opex` per periode x cost center x GL (690 sel). Selisih dijelaskan oleh baris yang ditahan, dengan jembatan per penyebab dan saran alokasi sel. |
| 4 | **Close Tracker** | 7 task closing, due vs completed, SLA on-time %, tren keterlambatan (MA 3 bulan), per task / tim, dan hubungan dengan insiden automation. |
| 5 | **Automation Health** | Log run bergaya Power Automate / Power BI Service: success rate, durasi, error terbanyak + runbook, kegagalan berantai dari upstream, dan refresh di atas data parsial. |

![Cleaning Pipeline](docs/01-cleaning-pipeline.png)
![DQ Scorecard](docs/02-dq-scorecard.png)
![Reconciliation](docs/03-reconciliation.png)
![Close Tracker](docs/04-close-tracker.png)
![Automation Health](docs/05-automation-health.png)

## Hasil utama

* **4.875 baris GL mentah -> 4.631 baris bersih.** 60 duplikat dikecualikan, 184 baris ditahan untuk data owner (tidak ditebak), 208 baris diperbaiki otomatis.
* **695 baris bermasalah, 14 rule, recall 100% dan presisi 100%** terhadap answer key (`injected_issues.csv` berisi 14 jenis issue, masing-masing dipetakan ke satu rule).
* **Rekonsiliasi:** 544 dari 690 sel langsung tied; 146 sel sisanya selisihnya dijelaskan oleh baris ter-flag. Sisa tak terjelaskan total sekitar Rp 36 juta dari selisih Rp 14,6 miliar.
* **Automation:** success rate 87%; 7 kegagalan berantai (PBI gagal karena extract GL gagal) dan 4 refresh PBI yang tetap "Succeeded" di atas extract parsial, risiko laporan terbit dengan data tidak lengkap.
* **Close:** SLA on-time 74% (target 85%); FP&A (forecast & management pack) paling sering telat.

## Keputusan analitis yang perlu diketahui

* **Yang pasti diperbaiki, yang tidak pasti ditahan.** Format (CC, GL, mata uang, tanggal) diperbaiki otomatis. Cost center kosong/tidak valid/blocked, GL tidak ter-map, mata uang tanpa kurs (DKK), dan outlier x100 ditahan dan masuk antrian owner. Total bersih sengaja lebih kecil dari control total sampai owner memperbaikinya.
* **Nominal dalam kurung `(4,184,900)` dibaca negatif** (credit note). Ini tidak ada di answer key; tanpa penanganan ini 6 baris hilang dan 3 sel rekonsiliasi menunjukkan selisih positif palsu.
* **Posting lintas periode** hanya di-flag bila tanggal posting di luar fiscal period *dan* lebih baru dari tanggal entry (toleransi cut-off 2 hari, `CUTOFF_GRACE_DAYS`). 15 posting tanggal 2 Maret untuk periode Februari yang di-key-in pada/sesudah tanggal itu dianggap cut-off wajar, bukan temuan.
* **DKK tidak ada di tabel FX.** Baris ditahan; hanya untuk rekonsiliasi nilainya dihitung indikatif dengan peg EUR/DKK 7,46. Tidak masuk total bersih sampai Treasury menetapkan kurs.
* **Saran alokasi cost center adalah bantuan analis**, bukan posting. Backtest: 96-100% tepat, tetapi untuk cost center kosong pada sel kecil kecocokan nominal bisa kebetulan, jadi konfirmasi owner tetap wajib.
* **Dataset ini sintetis** dan `injected_issues.csv` dipakai untuk mengukur rule. Di data nyata tidak ada answer key; ambang di `gldq/config.py` perlu dikalibrasi.

## Struktur proyek

```
app.py                  # entry point Streamlit (st.navigation, 5 halaman)
ui.py                   # tema, KPI card, helper chart & tabel
.streamlit/config.toml  # tema & server
pages/                  # 5 halaman dashboard
gldq/                   # lapisan analitik (tanpa dependensi UI)
  config.py             # ambang, katalog 14 rule (severity, tindakan, owner)
  cleaning.py, dq.py, recon.py, close.py, automation.py
  loader.py             # membangun semua dataset (di-cache st.cache_resource)
data/raw/               # 8 file CSV sumber
scripts/run_pipeline.py # jalankan pipeline tanpa UI, tulis CSV ke data/processed/
tests/                  # regresi analitik + smoke test tiap halaman (Streamlit AppTest)
```

## Menjalankan lokal

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py                                   # http://localhost:8501
```

Opsional: `pip install -r requirements-dev.txt && pytest` dan `python scripts/run_pipeline.py`.

## Deploy

Push ke GitHub dulu:

```bash
git init && git add . && git commit -m "GL Data Quality & Close Monitor (Streamlit)"
git branch -M main
git remote add origin https://github.com/<username>/gl-dq-monitor.git
git push -u origin main
```

### Opsi A - Render (Blueprint)

*New +* -> **Blueprint** -> pilih repo. Render membaca `render.yaml` (build `pip install -r requirements.txt`, start `streamlit run app.py --server.port $PORT --server.address 0.0.0.0`). Atau *New +* -> *Web Service* dan isi manual dengan dua perintah itu. Health check: `/_stcore/health`.

Catatan free plan: tidur setelah 15 menit tanpa trafik, request pertama ~30-60 detik. Aplikasi memakai ~250 MB RAM dari 512 MB.

### Opsi B - Streamlit Community Cloud (gratis, tanpa konfigurasi server)

[share.streamlit.io](https://share.streamlit.io) -> *Create app* -> pilih repo, branch `main`, **Main file path: `app.py`** -> Deploy. Pilih Python 3.13 di *Advanced settings* bila tersedia.

Data dibaca dari `data/raw/` di dalam repo, jadi tidak perlu database.

## Mengganti data

Timpa file di `data/raw/` dengan nama dan kolom yang sama. `injected_issues.csv` hanya dipakai untuk backtest; tanpa file itu, hapus pemanggilan `score_against_answer_key` di `gldq/loader.py`.
