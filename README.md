# pddikti

Klien Python tidak resmi untuk situs **PDDIKTI** (Kemdiktisaintek), dengan
penanganan **Cloudflare Turnstile** otomatis.

> **Penting (v0.2.0):** PDDIKTI memigrasikan situsnya ke Next.js dan menghapus
> JSON API lama (`/api/...`). Paket ini sekarang membaca data dari halaman
> server-rendered situs baru. Sebagian method bisa dipertahankan, sebagian
> berubah bentuk respons, dan beberapa memang tidak punya padanan lagi.
> Lihat bagian [Cakupan method](#cakupan-method).

---

## Instalasi

```bash
pip install -e .            # dari root repo ini
pip install -e '.[login]'   # + Playwright untuk login otomatis
```

Jika memakai `[login]`, pastikan Chrome/Chromium tersedia. Login membutuhkan
browser **headed** (Turnstile biasanya gagal di mode headless).

Persyaratan: Python >= 3.9, `requests`, `cryptography`.

---

## Mulai cepat

```python
from pddikti import Client, PDDIKTIError

with Client() as pdd:
    dosen = pdd.search_dosen("budi")["data"]
    if dosen:
        d = dosen[0]
        print(d["nama"], "-", d.get("nama_pt") or "-")

        teaching = pdd.get_dosen_teaching_history(d["id"])["data"]
        for group in teaching:
            print(group["semester"], len(group["rows"]), "kelas")

    mhs = pdd.search_mahasiswa("budi")["data"]
    for item in mhs[:3]:
        print(item["nama"], "-", item["nama_pt"])

    print("Total PT:", pdd.get_pt_count()["data"]["jumlah"])
```

Panggilan pertama akan membuka browser untuk menyelesaikan Turnstile (jika
cache sesi belum ada/kedaluwarsa). Setelah itu sesi dipakai ulang lintas
pemanggilan dan lintas script.

### Kompatibel dengan `pddiktipy`

```python
from pddikti import api

client = api(auto_cookie=True)   # nama argumen lama tetap diterima
client.search_dosen("budi")
```

Nama method dipertahankan, tetapi bentuk respons/field dapat berbeda dari API
lama. Error dilempar sebagai exception (bukan `None`).

### Tanpa browser (server / CI)

Tempel cookie dari DevTools (Application → Cookies → `__Host-pddikti_vs`):

```python
from pddikti import Client, ManualCookieSession

sess = ManualCookieSession(
    cookie="__Host-pddikti_vs=...",
    user_agent="Mozilla/5.0 ... Chrome/150",
)
with Client(session=sess) as pdd:
    print(pdd.get_pt_count())
```

### Login eksplisit

```python
from pddikti import Client, PlaywrightSession

pdd = Client(session=PlaywrightSession(headless=False))
pdd.get_pt_count()
```

---

## Penanganan error

Semua kegagalan melempar turunan `PDDIKTIError`:

```python
from pddikti import (
    Client, PDDIKTIError, NotFoundError, UnsupportedError, SessionExpiredError,
)

try:
    data = Client().get_dosen_teaching_history(dosen_id)
except SessionExpiredError:
    ...
except UnsupportedError as e:
    print("Fitur tidak ada di situs baru:", e)
except NotFoundError as e:
    print("Halaman/resource tidak ada:", e.endpoint)
except PDDIKTIError as e:
    print(e.status_code, e.message)
```

Hierarki: `PDDIKTIError` → `APIConnectionError`, `APITimeoutError`,
`APIRateLimitError`, `APIResponseError` (→ `NotFoundError`), `ValidationError`,
`AuthenticationError` (→ `SessionExpiredError`), `UnsupportedError`.

---

## CLI

```bash
pddikti login                       # buat/segarkan sesi (membuka browser)
pddikti info                        # lihat sesi, expiry, kuota
pddikti get /api/session            # GET path JSON (escape hatch)
pddikti search mhs budi             # search: all|mhs|dosen|pt|prodi
```

Opsi umum: `--session-file PATH`, `--cf-clearance VALUE`, `login --headless`.

`pddikti get` hanya untuk endpoint JSON (mis. `/api/session`); halaman data
situs baru adalah HTML dan harus diakses lewat method Python.

---

## Cakupan method

Method mengikuti wrapper lama sebisa mungkin. Data diambil dari halaman
server-rendered situs baru (RSC/React flight), bukan lagi JSON API.

### Tersedia

- **Pencarian**: `search_all`, `search_mahasiswa`, `search_dosen`, `search_pt`,
  `search_prodi`, `search_pt_filter`, `search_prodi_filter`
- **Mahasiswa**: `get_detail_mhs`
- **Dosen**: `get_dosen_profile`, `get_dosen_penelitian`,
  `get_dosen_pengabdian`, `get_dosen_karya`, `get_dosen_paten`,
  `get_dosen_study_history`, `get_dosen_teaching_history`
- **Perguruan tinggi**: `get_detail_pt`, `get_pt_current_semester`,
  `get_prodi_pt`, `get_logo_pt`, `get_rasio_pt`, `get_mahasiswa_pt`,
  `get_waktu_studi_pt`, `get_name_histories_pt`, `get_cost_range_pt`,
  `get_graduation_rate_pt`, `get_jumlah_prodi_pt`,
  `get_jumlah_mahasiswa_pt`, `get_jumlah_dosen_pt`,
  `get_sarpras_file_name_pt`, `get_sarpras_blob_pt`
- **Program studi**: `get_detail_prodi`, `get_desc_prodi`,
  `get_name_histories_prodi`, `get_num_students_lecturers_prodi`,
  `get_cost_range_prodi`, `get_rasio_dosen_mahasiswa_prodi`,
  `get_graduation_rate_prodi`, `get_logo_prodi`, `get_homebase_prodi`,
  `get_penghitung_ratio_prodi`
- **Agregat**: `get_pt_count`
- **Konten/lainnya**: `get_beranda` (parsial), `get_contributor`, `get_news`,
  `get_announcements`, `get_publications`, `get_bidang_ilmu_prodi`,
  `get_data_prodi_bidang_ilmu`
- **Escape hatch**: `client.get(path, **params)` (JSON only)

### Bentuk respons berubah

Karena situs baru tidak memakai JSON API, beberapa hasil tidak lagi identik
dengan API lama:

- `search_pt_filter` / `search_prodi_filter` memakai query situs baru
  (`jenis`, `provinsi`, `akreditasi`, `status`, `nama`/`q`, `bidang`,
  `page`, `size`) dan mengembalikan `{data, total, page, size}`.
- `get_graduation_rate_pt` / `get_graduation_rate_prodi` diambil dari daftar
  PT/prodi; hasil berisi `persentase_lulusan` (string persen).
- `get_sarpras_file_name_pt` mengembalikan daftar fasilitas `{id, nama, url}`;
  `get_sarpras_blob_pt` mengembalikan daftar gambar base64.
- `get_logo_prodi(prodi_id)` sekarang memakai logo prodi
  (`/media/logo?type=prodi&id=...`), bukan logo PT.
- `get_num_students_lecturers_prodi` mengembalikan tabel `homebase`,
  `dosen_penghitung_rasio`, dan `mahasiswa` per semester.
- `get_beranda` mengembalikan `bidang_ilmu` + `publikasi`; total PT/prodi/
  mahasiswa/dosen tidak lagi ditampilkan (`null`) dan statistik resmi ada di
  <https://data.kemdiktisaintek.go.id>.
- `get_pt_count` mengembalikan `{"jumlah": ...}`; `get_pt_current_semester`
  mengembalikan `{"semester": "20261"}`.
- ID entity bersifat **opaque** (ciphertext) dan bisa berbeda antar respons;
  gunakan `id`/`href` dari respons yang sama.

### Tidak tersedia (`UnsupportedError`)

- `get_prodi_count`, `get_dosen_count`, `get_mahasiswa_count`
- `get_dosen_count_active`, `get_mahasiswa_count_active`
- Semua `get_data_*` visualisasi (kecuali `get_data_prodi_bidang_ilmu`)
- `get_activities`, `get_activity_detail`
- `get_pt_locations` (peta baru hanya agregat wilayah)
- `get_daya_tampung_prodi`

Situs baru juga tidak menampilkan total seluruh program studi; `get_prodi_count`
sengaja di-`UnsupportedError` agar tidak mengembalikan angka yang menyesatkan
(jumlah nama program studi unik per bidang berbeda dari total prodi).

---

## Sesi & keamanan

- Cookie sesi disimpan di `~/.cache/pddikti_session.json`
  (override dengan env `PDDIKTI_SESSION`).
- Sesi **terikat IP**: login dan pemakaian harus dari mesin/egress yang sama.
- Login otomatis butuh browser **headed**; untuk server pakai
  `ManualCookieSession`.
- Halaman data hanya terisi jika cookie sesi valid. Paket mendeteksi halaman
  skeleton, menyegarkan sesi sekali, lalu mencoba lagi.
- Paket ini **tidak resmi** dan tidak berafiliasi dengan PDDIKTI/Kemdiktisaintek.
  Gunakan secara wajar dan patuhi ketentuan layanan upstream.

---

## Pengembangan

```bash
pip install -e .
pytest -q
ruff check src tests
```

Contoh: `python3 examples/basic.py`.

Struktur singkat:

- `src/pddikti/flight.py` — decode RSC/React flight dari HTML Next.js.
- `src/pddikti/site.py` — parser halaman (dosen, mhs, PT, prodi, konten).
- `src/pddikti/client.py` — API publik yang mempertahankan nama method lama.
- `src/pddikti/session.py` — login Turnstile + cache sesi.
