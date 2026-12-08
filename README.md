# pddikti

Klien Python tidak resmi untuk API publik **PDDIKTI** (Kemdiktisaintek), dengan
penanganan **Cloudflare Turnstile** otomatis.

PDDIKTI melindungi API-nya dengan Turnstile. Situs web menyelesaikannya sekali,
lalu menukar token di `POST /api/session` menjadi cookie sesi
(`__Host-pddikti_vs`) yang mengautentikasi request berikutnya. Paket ini
mengotomasi alur tersebut:

1. Menyelesaikan Turnstile di browser sungguhan (Playwright) **sekali**.
2. Menyimpan cookie sesi ke cache di disk.
3. Memakai ulang cookie untuk semua panggilan API (kuota ±600 request).
4. Menyegarkan sesi otomatis saat kedaluwarsa / kena 401/403/captcha.

---

## Instalasi

```bash
pip install -e .            # dari root repo ini
pip install -e '.[login]'   # + Playwright untuk login otomatis
```

Jika memakai `[login]`, pastikan Chrome/Chromium tersedia. Login membutuhkan
browser **headed** (Turnstile sering gagal di mode headless).

Persyaratan: Python >= 3.9, `requests`, `cryptography`.

---

## Mulai cepat

```python
from pddikti import Client

with Client() as pdd:
    hasil = pdd.search_mahasiswa("budi")
    for m in hasil["data"][:3]:
        print(m["nama"], "-", m["nama_pt"])

    detail = pdd.get_detail_mhs(hasil["data"][0]["id"])
    print(detail["data"]["nama_pt"])

    print("Mahasiswa aktif:", pdd.get_mahasiswa_count_active()["data"])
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

Perbedaan utama: error **di-raise** sebagai exception (bukan mengembalikan
`None`).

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
from pddikti import Client, PDDIKTIError, NotFoundError, SessionExpiredError

try:
    data = Client().search_prodi("informatika")
except SessionExpiredError:
    ...
except NotFoundError as e:
    print("Endpoint/resource tidak ada:", e.endpoint)
except PDDIKTIError as e:
    print(e.status_code, e.message)
```

Hierarki: `PDDIKTIError` → `APIConnectionError`, `APITimeoutError`,
`APIRateLimitError`, `APIResponseError` (→ `NotFoundError`), `ValidationError`,
`AuthenticationError` (→ `SessionExpiredError`).

---

## CLI

```bash
pddikti login                       # buat/segarkan sesi (membuka browser)
pddikti info                        # lihat sesi, expiry, kuota
pddikti get /api/pt/count           # GET path/URL apa pun
pddikti search mhs budi             # search: all|mhs|dosen|pt|prodi
```

Opsi umum: `--session-file PATH`, `--cf-clearance VALUE`, `login --headless`.

Setelah `login`, CLI mencetak cookie + header siap tempel untuk **Postman/cURL**.

---

## Cakupan endpoint

Method mengikuti `pddiktipy` (paritas), ditambah beberapa penyesuaian ke API
terbaru:

- **Pencarian**: `search_all`, `search_mahasiswa`, `search_dosen`, `search_pt`,
  `search_prodi`, `search_pt_filter`, `search_prodi_filter`
- **Mahasiswa**: `get_detail_mhs`
- **Dosen**: `get_dosen_profile`, `get_dosen_penelitian`, `get_dosen_pengabdian`,
  `get_dosen_karya`, `get_dosen_paten`, `get_dosen_study_history`,
  `get_dosen_teaching_history`
- **Perguruan tinggi**: `get_detail_pt`, `get_pt_current_semester`,
  `get_prodi_pt`, `get_logo_pt`, `get_rasio_pt`, `get_mahasiswa_pt`,
  `get_waktu_studi_pt`, `get_name_histories_pt`, `get_cost_range_pt`,
  `get_graduation_rate_pt`, `get_jumlah_prodi_pt`, `get_jumlah_mahasiswa_pt`,
  `get_jumlah_dosen_pt`, `get_sarpras_file_name_pt`, `get_sarpras_blob_pt`
- **Program studi**: `get_detail_prodi`, `get_desc_prodi`,
  `get_name_histories_prodi`, `get_num_students_lecturers_prodi`,
  `get_cost_range_prodi`, `get_daya_tampung_prodi`,
  `get_rasio_dosen_mahasiswa_prodi`, `get_graduation_rate_prodi`,
  `get_logo_prodi`, `get_homebase_prodi`, `get_penghitung_ratio_prodi`
- **Agregat**: `get_dosen_count_active`, `get_mahasiswa_count_active`,
  `get_prodi_count`, `get_pt_count`, `get_dosen_count`, `get_mahasiswa_count`
- **Konten/lainnya**: `get_beranda`, `get_contributor`, `get_news`,
  `get_announcements`, `get_publications`, `get_activities`,
  `get_activity_detail`, `get_pt_locations`, `get_bidang_ilmu_prodi`
- **Escape hatch**: `client.get(path, **params)`

### Perubahan upstream yang sudah ditangani

- Detail **dosen** dan **mahasiswa** kini `POST` dengan body `{"id": ...}`
  (bukan GET path).
- Padding `=` pada ID **tidak** boleh di-URL-encode; paket ini mempertahankannya.
- `/pencarian/enc/all` dan `/visualisasi/*` **sudah dihapus** upstream (404).
  Method terkait tetap ada demi kompatibilitas tetapi akan `NotFoundError`.
  Statistik kini ada di <https://data.kemdiktisaintek.go.id>.
- `get_prodi_pt` saat ini mengembalikan `data: null` dari upstream.

---

## Sesi & keamanan

- Cookie sesi disimpan di `~/.cache/pddikti_session.json`
  (override dengan env `PDDIKTI_SESSION`).
- Sesi **terikat IP**: login dan pemakaian harus dari mesin/egress yang sama.
- Kuota ±600 request dengan TTL pendek; paket menyegarkan otomatis.
- Login otomatis butuh browser **headed**; untuk server pakai
  `ManualCookieSession`.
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
