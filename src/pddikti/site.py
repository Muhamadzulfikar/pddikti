"""Server-side backend for the new PDDIKTI website.

The upstream JSON API (``/api/...``) was removed when PDDIKTI moved to a
Next.js frontend. All data is now rendered server-side. This module fetches
those pages with the existing authenticated session and extracts the data from
the embedded React Server Components (RSC) payload.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs, quote, unquote, urlparse

from .endpoints import ORIGIN
from .exceptions import (
    APIResponseError,
    NotFoundError,
    SessionExpiredError,
)
from .flight import FlightPage, find_href, iter_elements, text_of
from .transport import Transport

_NUMBER_RE = re.compile(r"[\d.,]+")
_RATIO_RE = re.compile(r"\d+\s*:\s*\d+(?:[.,]\d+)?")
_PHONE_RE = re.compile(r"0\d{8,}")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ACCREDITATIONS = {
    "Unggul",
    "Baik Sekali",
    "Baik",
    "Terakreditasi",
    "Tidak Terakreditasi",
    "Belum Terakreditasi",
    "A",
    "B",
    "C",
}
_PT_STATUSES = {"Aktif", "Alih Bentuk", "Tutup", "Alih Kelola", "Pembinaan"}
_BIDANG_FALLBACK = [
    "Agama",
    "Ekonomi",
    "Humaniora",
    "Kesehatan",
    "MIPA",
    "Pendidikan",
    "Pertanian",
    "Seni",
    "Sosial",
    "Teknik",
]


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _id_from_href(href: Optional[str]) -> Optional[str]:
    if not href:
        return None
    path = urlparse(href).path
    parts = [part for part in path.split("/") if part]
    if not parts:
        return None
    return unquote(parts[-1])


def _query_value(href: str, name: str) -> Optional[str]:
    values = parse_qs(urlparse(href).query).get(name)
    return values[0] if values else None


class SiteBackend:
    """Fetch and parse pages from the new PDDIKTI website."""

    def __init__(self, transport: Transport, cache_ttl: int = 300) -> None:
        self.transport = transport
        self.cache_ttl = cache_ttl
        self._pages: Dict[str, Tuple[float, FlightPage]] = {}
        self._misc_cache: Dict[str, Tuple[float, Any]] = {}

    # -- page fetching ------------------------------------------------------
    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> FlightPage:
        key = path + "?" + repr(sorted((params or {}).items()))
        cached = self._pages.get(key)
        if cached and time.time() - cached[0] < self.cache_ttl:
            return cached[1]
        html = self.transport.get_text(path, params=params)
        page = FlightPage(html, endpoint=f"{ORIGIN}{path}")
        if not page.looks_like_skeleton():
            self._pages[key] = (time.time(), page)
        return page

    def _refresh(self) -> None:
        try:
            self.transport.provider.refresh()
        except Exception as exc:  # noqa: BLE001 - surface a friendlier error
            raise SessionExpiredError(
                "Sesi PDDIKTI tidak valid dan gagal disegarkan. "
                f"{exc}"
            ) from exc

    def page(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        require: Optional[str] = None,
    ) -> FlightPage:
        page = self._get(path, params)
        if page.is_not_found():
            raise NotFoundError("Halaman tidak ditemukan", status_code=404, endpoint=path)
        if require and not page.has(require):
            if page.looks_like_skeleton():
                self._refresh()
                page = self._get(path, params)
                if page.is_not_found():
                    raise NotFoundError(
                        "Halaman tidak ditemukan", status_code=404, endpoint=path
                    )
            if require and not page.has(require):
                if page.looks_like_skeleton():
                    raise SessionExpiredError(
                        "Sesi PDDIKTI kedaluwarsa atau tidak valid",
                        endpoint=path,
                    )
                raise APIResponseError(
                    "Struktur halaman PDDIKTI tidak dikenali (mungkin situs berubah)",
                    endpoint=path,
                )
        return page

    def _cached(self, key: str, ttl: int, factory) -> Any:
        cached = self._misc_cache.get(key)
        if cached and time.time() - cached[0] < ttl:
            return cached[1]
        value = factory()
        self._misc_cache[key] = (time.time(), value)
        return value

    # -- search -------------------------------------------------------------
    def search(self, keyword: str) -> Dict[str, List[Dict[str, Any]]]:
        path = f"/search/{quote(keyword, safe='')}"
        page = self.page(path, require="Hasil pencarian")
        return self._parse_search(page)

    def _parse_search(self, page: FlightPage) -> Dict[str, List[Dict[str, Any]]]:
        categories: Dict[str, List[Dict[str, Any]]] = {
            "dosen": [],
            "mahasiswa": [],
            "pt": [],
            "prodi": [],
        }
        mapping = {
            "Hasil pencarian Dosen": "dosen",
            "Hasil pencarian Mahasiswa": "mahasiswa",
            "Hasil pencarian Perguruan Tinggi": "pt",
            "Hasil pencarian Program Studi": "prodi",
        }
        seen: Dict[str, set] = {key: set() for key in categories}
        for props in page.find_props("caption"):
            caption = props.get("caption")
            category = mapping.get(caption)
            if not category:
                continue
            headers = self._row_texts(props.get("head"))
            for row in props.get("rows") or []:
                if isinstance(row, str) and row.startswith("$L"):
                    row = page.rows.get(row[2:])
                if not isinstance(row, list) or len(row) < 4:
                    continue
                children = row[3].get("children") if isinstance(row[3], dict) else []
                cells = [
                    _clean(" ".join(page.visible_texts(child)))
                    for child in (children or [])
                    if isinstance(child, list) and child and child[1] == "td"
                ]
                href = find_href(row)
                record_id = _id_from_href(href)
                if not record_id and len(row) > 2 and isinstance(row[2], str):
                    record_id = re.sub(r"-\d+$", "", row[2])
                if not record_id or record_id in seen[category]:
                    continue
                seen[category].add(record_id)
                if not href:
                    path = {
                        "dosen": "detail-dosen",
                        "mahasiswa": "detail-mahasiswa",
                        "pt": "detail-pt",
                        "prodi": "detail-prodi",
                    }[category]
                    href = f"/{path}/{record_id}"
                item: Dict[str, Any] = {"id": record_id, "href": href}
                for header, value in zip(headers, cells):
                    key = self._search_key(category, header)
                    if key:
                        item[key] = value
                categories[category].append(item)
        return categories

    @staticmethod
    def _row_texts(row: Any) -> List[str]:
        if not isinstance(row, list):
            return []
        values = row[3].get("children") if len(row) > 3 else []
        return [
            _clean(text_of(child))
            for child in (values or [])
            if isinstance(child, list) and child and child[1] == "th"
        ]

    @staticmethod
    def _search_key(category: str, header: str) -> Optional[str]:
        header = header.lower()
        if category == "dosen":
            return {
                "nama": "nama",
                "perguruan tinggi": "nama_pt",
                "program studi": "nama_prodi",
            }.get(header)
        if category == "mahasiswa":
            return {
                "nama": "nama",
                "nim": "nim",
                "perguruan tinggi": "nama_pt",
                "program studi": "nama_prodi",
            }.get(header)
        if category == "pt":
            return {
                "kode pt": "kode_pt",
                "singkatan": "singkatan",
                "nama perguruan tinggi": "nama",
            }.get(header)
        return {
            "nama program studi": "nama_prodi",
            "jenjang": "jenjang",
            "nama lembaga": "nama_lembaga",
        }.get(header)

    # -- lecturers ----------------------------------------------------------
    def _dosen_page(self, dosen_id: str) -> FlightPage:
        return self.page(
            f"/detail-dosen/{quote(dosen_id, safe='=')}",
            require="groups",
        )

    @staticmethod
    def _labels(page: FlightPage) -> Dict[str, str]:
        return page.label_values()

    def dosen_profile(self, dosen_id: str) -> Dict[str, Any]:
        page = self._dosen_page(dosen_id)
        labels = self._labels(page)
        return {
            "id": dosen_id,
            "nama": labels.get("Nama", ""),
            "jenis_kelamin": labels.get("Jenis Kelamin", ""),
            "nama_pt": labels.get("Perguruan Tinggi", ""),
            "nama_prodi": labels.get("Program Studi", ""),
            "jabatan_fungsional": labels.get("Jabatan Fungsional", ""),
            "pendidikan_terakhir": labels.get("Pendidikan Terakhir", ""),
            "status_ikatan_kerja": labels.get("Status Ikatan Kerja", ""),
            "status_aktivitas": labels.get("Status Aktivitas", ""),
        }

    def dosen_study_history(self, dosen_id: str) -> List[Dict[str, Any]]:
        page = self._dosen_page(dosen_id)
        table = page.table_by_caption("Riwayat pendidikan dosen")
        if not table:
            return []
        return self._table_records(
            table,
            {
                "Perguruan Tinggi": "nama_pt",
                "Gelar Akademik": "gelar_akademik",
                "Tahun": "tahun_lulus",
                "Jenjang": "jenjang",
            },
        )

    def dosen_teaching_history(self, dosen_id: str) -> List[Dict[str, Any]]:
        page = self._dosen_page(dosen_id)
        for props in page.find_props("groups"):
            groups = props.get("groups")
            if isinstance(groups, list):
                return groups
        return []

    def dosen_portfolio(self, dosen_id: str, caption: str) -> List[Dict[str, Any]]:
        page = self._dosen_page(dosen_id)
        for props in page.find_dicts_with("data", "caption"):
            if _clean(props.get("caption")).lower() != caption.lower():
                continue
            data = props.get("data")
            if isinstance(data, list):
                return data
        return []

    # -- students -----------------------------------------------------------
    def mhs_detail(self, mahasiswa_id: str) -> Dict[str, Any]:
        page = self.page(
            f"/detail-mahasiswa/{quote(mahasiswa_id, safe='=')}",
            require="Tanggal Masuk",
        )
        labels = self._labels(page)
        jenjang_prodi = labels.get("Jenjang - Program Studi", "")
        jenjang = ""
        nama_prodi = jenjang_prodi
        if " - " in jenjang_prodi:
            jenjang, nama_prodi = jenjang_prodi.split(" - ", 1)
        hrefs = [
            href
            for href in (find_href(element) for element in page.elements())
            if href
        ]
        id_prodi = next(
            (
                _id_from_href(href)
                for href in hrefs
                if str(href).startswith("/detail-prodi/")
            ),
            None,
        )
        id_pt = next(
            (
                _id_from_href(href)
                for href in hrefs
                if str(href).startswith("/detail-pt/")
            ),
            None,
        )
        return {
            "id": mahasiswa_id,
            "nama": labels.get("Nama", ""),
            "nim": labels.get("NIM", "").strip(),
            "nama_pt": labels.get("Perguruan Tinggi", ""),
            "id_pt": id_pt,
            "jenjang": jenjang,
            "nama_prodi": nama_prodi,
            "id_prodi": id_prodi,
            "jenis_kelamin": labels.get("Jenis Kelamin", ""),
            "tanggal_masuk": labels.get("Tanggal Masuk", ""),
            "status_awal": labels.get("Status Awal Mahasiswa", ""),
            "status_akhir": labels.get("Status Terakhir Mahasiswa", ""),
        }

    # -- universities -------------------------------------------------------
    def _pt_page(self, pt_id: str, semester: Optional[Any] = None) -> FlightPage:
        params = {"smt": str(semester)} if semester is not None else None
        return self.page(
            f"/detail-pt/{quote(pt_id, safe='=')}",
            params=params,
            require="semesterOptions",
        )

    def pt_detail(self, pt_id: str, semester: Optional[Any] = None) -> Dict[str, Any]:
        page = self._pt_page(pt_id, semester)
        labels = self._labels(page)
        headings = [
            _clean(text_of(element))
            for element in page.elements()
            if isinstance(element, list) and len(element) > 1 and element[1] == "h1"
        ]
        name = next(
            (
                text
                for text in headings
                if text
                and text not in ("Halaman tidak ditemukan", "404")
                and "Biodata" not in text
            ),
            "",
        )
        city = _location_text(page)
        maps_href = next(
            (
                href
                for href in (find_href(element) for element in page.elements())
                if isinstance(href, str) and "google.com/maps" in href
            ),
            "",
        )
        latitude = longitude = None
        if maps_href:
            coordinates = _query_value(maps_href, "q")
            if coordinates and "," in coordinates:
                latitude, longitude = coordinates.split(",", 1)
        email = _find_email(page)
        phone_match = _PHONE_RE.search(page.text())
        website = _find_website(page)
        table_props = self._prodi_table_props(page)
        rows = (table_props or {}).get("rows") or []
        semester_options = (table_props or {}).get("semesterOptions") or []
        total_dosen = sum(int(row.get("jumlah_dosen") or 0) for row in rows)
        total_mahasiswa = sum(int(row.get("jumlah_mahasiswa") or 0) for row in rows)
        study_duration = self._table_records(
            page.table_by_caption("Rata-rata masa studi per jenjang")
            or {"headers": [], "rows": []},
            {"Jenjang": "jenjang", "Rata - rata Masa Studi": "masa_studi"},
        )
        name_history = self._table_records(
            page.table_by_headers(["Nama Perguruan Tinggi", "Tahun"])
            or {"headers": [], "rows": []},
            {
                "Nama Perguruan Tinggi": "nama_pt",
                "Tahun": "tahun",
                "Jenis Perubahan": "jenis_perubahan",
            },
        )
        facilities = []
        for image in page.images_with_src("/media/sarpras?"):
            sarpras_id = _query_value(image["src"], "id")
            facilities.append(
                {
                    "id": sarpras_id,
                    "nama": image.get("alt", ""),
                    "url": image["src"],
                }
            )
        rasio = page.value_after_label("Rasio Dosen: Mahasiswa", _RATIO_RE)
        if not rasio and total_mahasiswa:
            rasio = f"1:{round(total_mahasiswa / total_dosen, 1)}" if total_dosen else None
        return {
            "id": pt_id,
            "nama": name,
            "kota_provinsi": city,
            "kode_pt": labels.get("Kode", ""),
            "status": labels.get("Status", ""),
            "akreditasi": labels.get("Akreditasi", ""),
            "biaya_kuliah": labels.get("Biaya Kuliah", ""),
            "tanggal_berdiri": labels.get("Tanggal Berdiri", ""),
            "no_sk_pendirian": labels.get("No SK Pendirian", ""),
            "tanggal_sk_pendirian": labels.get("Tanggal SK Pendirian", ""),
            "kontak": labels.get("Kontak", ""),
            "alamat": labels.get("Alamat", ""),
            "email": email,
            "no_tel": phone_match.group(0) if phone_match else "",
            "website": website,
            "lintang": latitude,
            "bujur": longitude,
            "semester": (table_props or {}).get("semester"),
            "semester_options": semester_options,
            "jumlah_dosen": total_dosen,
            "jumlah_mahasiswa": total_mahasiswa,
            "jumlah_prodi": len(rows),
            "rasio": rasio,
            "rata_rata_mahasiswa_baru": page.value_after_label(
                "Rata rata Mahasiswa Baru", _NUMBER_RE
            ),
            "rata_rata_lulusan": page.value_after_label(
                "Rata rata Jumlah Lulusan", _NUMBER_RE
            ),
            "masa_studi": study_duration,
            "riwayat_nama": name_history,
            "fasilitas": facilities,
        }

    def pt_prodi(self, pt_id: str, semester: Any) -> List[Dict[str, Any]]:
        page = self._pt_page(pt_id, semester)
        props = self._prodi_table_props(page)
        if not props:
            return []
        return props.get("rows") or []

    def pt_current_semester(self) -> str:
        def factory() -> str:
            items = self.pt_list(limit=1)
            if not items["data"]:
                raise NotFoundError("Tidak ada perguruan tinggi untuk menentukan semester")
            pt_id = items["data"][0]["id"]
            page = self._pt_page(pt_id)
            props = self._prodi_table_props(page) or {}
            options = props.get("semesterOptions") or []
            if not options:
                raise APIResponseError("Semester saat ini tidak ditemukan")
            return str(options[0].get("value"))

        return self._cached("current-semester", 600, factory)

    @staticmethod
    def _prodi_table_props(page: FlightPage) -> Optional[Dict[str, Any]]:
        for props in page.find_dicts_with("semesterOptions", "rows"):
            return props
        return None

    def _list_page(
        self, path: str, params: Optional[Dict[str, Any]] = None
    ) -> FlightPage:
        page = self._get(path, params)
        if page.is_not_found():
            raise NotFoundError("Halaman tidak ditemukan", status_code=404, endpoint=path)
        if not page.has("total") and not page.has("Tidak ada data"):
            if page.looks_like_skeleton():
                self._refresh()
                page = self._get(path, params)
                if page.is_not_found():
                    raise NotFoundError(
                        "Halaman tidak ditemukan", status_code=404, endpoint=path
                    )
            if not page.has("total") and not page.has("Tidak ada data"):
                if page.looks_like_skeleton():
                    raise SessionExpiredError(
                        "Sesi PDDIKTI kedaluwarsa atau tidak valid",
                        endpoint=path,
                    )
                raise APIResponseError(
                    "Struktur halaman PDDIKTI tidak dikenali (mungkin situs berubah)",
                    endpoint=path,
                )
        return page

    def pt_list(self, limit: int = 10, offset: int = 0, **filters: Any) -> Dict[str, Any]:
        limit = max(int(limit), 1)
        offset = max(int(offset), 0)
        mapped_filters: Dict[str, Any] = {}
        for key, value in filters.items():
            if value is None or value == "":
                continue
            mapped = {"name": "nama", "search": "nama", "keyword": "nama"}.get(key, key)
            mapped_filters[mapped] = value
        site_size = 48
        first_page = offset // site_size + 1
        last_page = (offset + limit - 1) // site_size + 1
        items: List[Dict[str, Any]] = []
        total = 0
        for site_page in range(first_page, last_page + 1):
            params: Dict[str, Any] = {"size": site_size, "page": site_page}
            params.update(mapped_filters)
            page = self._list_page("/perguruan-tinggi", params=params)
            if site_page == first_page:
                for props in page.find_dicts_with("total"):
                    total = int(props.get("total") or 0)
                    break
            batch = self._parse_pt_cards(page)
            if not batch:
                break
            items.extend(batch)
        start = offset - (first_page - 1) * site_size
        return {
            "data": items[start : start + limit],
            "total": total,
            "page": offset // limit + 1,
            "size": limit,
        }

    def _parse_pt_cards(self, page: FlightPage) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        for element in page.elements():
            if not (isinstance(element, list) and len(element) > 3):
                continue
            props = element[3] if isinstance(element[3], dict) else {}
            pt_id = props.get("id")
            if not pt_id or pt_id == "$undefined":
                continue
            class_name = _class_of(element)
            if "h-[380px]" not in class_name and "flex-col" not in class_name:
                continue
            if pt_id in seen:
                continue
            seen.add(pt_id)
            href = find_href(element) or f"/detail-pt/{quote(pt_id, safe='=')}"
            texts = page.visible_texts(element)
            joined = " ".join(texts)
            name = _title_in(element)
            if not name:
                name = next(
                    (
                        text
                        for text in texts
                        if len(text) > 3
                        and ", Prov." not in text
                        and "%" not in text
                        and text not in _PT_STATUSES
                        and text not in _ACCREDITATIONS
                    ),
                    "",
                )
            status = next((text for text in texts if text in _PT_STATUSES), "")
            location = next((text for text in texts if ", Prov." in text), "")
            accreditation = next(
                (text for text in texts if text in _ACCREDITATIONS), ""
            )
            prodi_match = re.search(r"(\d+)\s+Program Studi", joined)
            rate_match = re.search(r"([\d.,]+)\s*%\s*per tahun", joined)
            cost_match = re.search(r"Rp[\d.,\s\-]+", joined)
            items.append(
                {
                    "id": pt_id,
                    "href": href,
                    "nama": name,
                    "status": status,
                    "kota_provinsi": location,
                    "akreditasi": accreditation,
                    "jumlah_prodi": int(prodi_match.group(1)) if prodi_match else None,
                    "persentase_lulusan": (
                        rate_match.group(1) + "%" if rate_match else None
                    ),
                    "biaya_kuliah": _clean(cost_match.group(0)) if cost_match else "",
                }
            )
        return items

    def pt_count(self) -> int:
        page = self._list_page("/perguruan-tinggi", params={"size": 1})
        for props in page.find_dicts_with("total"):
            return int(props.get("total") or 0)
        return 0

    def pt_graduation_rate(self, pt_id: str) -> Dict[str, Any]:
        detail = self.pt_detail(pt_id)
        name = detail.get("nama") or ""
        if not name:
            raise NotFoundError("Nama perguruan tinggi tidak ditemukan")
        result = self.pt_list(limit=15, nama=name)
        for item in result["data"]:
            if _clean(item.get("nama", "")).lower() == _clean(name).lower():
                return {
                    "id": pt_id,
                    "nama": item.get("nama", ""),
                    "graduation_rate": item.get("persentase_lulusan"),
                }
        raise NotFoundError(
            "Persentase lulusan perguruan tinggi tidak ditemukan",
            endpoint="/perguruan-tinggi",
        )

    # -- study programs -----------------------------------------------------
    def _prodi_page(self, prodi_id: str, semester: Optional[Any] = None) -> FlightPage:
        params = {"smt": str(semester)} if semester is not None else None
        return self.page(
            f"/detail-prodi/{quote(prodi_id, safe='=')}",
            params=params,
            require="homebase",
        )

    def prodi_detail(self, prodi_id: str, semester: Optional[Any] = None) -> Dict[str, Any]:
        page = self._prodi_page(prodi_id, semester)
        labels = self._labels(page)
        texts = page.visible_texts(page_flight(page))
        prodi_name = ""
        jenjang = ""
        for text in texts:
            match = re.match(r"^(D3|D4|S1|S2|S3|Profesi|Sp1|Sp2)\s+(.+)$", text)
            if match:
                jenjang, prodi_name = match.group(1), match.group(2)
                break
        headings = [
            _clean(text_of(element))
            for element in page.elements()
            if isinstance(element, list) and len(element) > 1 and element[1] == "h1"
        ]
        nama_pt = next(
            (
                text
                for text in headings
                if text
                and text not in ("Halaman tidak ditemukan", "404")
                and "Biodata" not in text
            ),
            "",
        )
        city = _location_text(page)
        hrefs = [
            href
            for href in (find_href(element) for element in page.elements())
            if href
        ]
        id_pt = next(
            (
                _id_from_href(href)
                for href in hrefs
                if str(href).startswith("/detail-pt/")
            ),
            None,
        )
        bidang = next(
            (
                unquote(str(href).split("/program-studi/", 1)[1]).strip("/")
                for href in hrefs
                if str(href).startswith("/program-studi/")
            ),
            None,
        )
        email = _find_email(page)
        website = _find_website(page)
        tabs = self._prodi_tabs_props(page)
        name_history = self._table_records(
            page.table_by_caption("Riwayat program studi")
            or {"headers": [], "rows": []},
            {
                "Nama Program Studi": "nama_prodi",
                "Tahun": "tahun",
                "Jenis Perubahan": "jenis_perubahan",
            },
        )
        return {
            "id": prodi_id,
            "nama_prodi": prodi_name,
            "jenjang": jenjang,
            "nama_pt": nama_pt,
            "id_pt": id_pt,
            "bidang": bidang,
            "kota_provinsi": city,
            "kode_prodi": labels.get("Kode", ""),
            "biaya_kuliah": labels.get("Biaya Kuliah", ""),
            "tanggal_berdiri": labels.get("Tanggal Berdiri", ""),
            "akreditasi": labels.get("Akreditasi", ""),
            "akreditasi_internasional": labels.get("Akreditasi Internasional", ""),
            "rasio_dosen_mahasiswa": labels.get("Rasio Dosen : Mahasiswa", ""),
            "rasio_diterima_pendaftar": labels.get("Rasio Diterima : Pendaftar", ""),
            "sk_selenggara": labels.get("SK Selenggara", ""),
            "tanggal_sk_selenggara": labels.get("Tanggal SK Selenggara", ""),
            "email": email,
            "website": website,
            "semester": (tabs or {}).get("selected"),
            "semester_options": (tabs or {}).get("semesters") or [],
            "riwayat_nama": name_history,
        }

    def prodi_desc(self, prodi_id: str) -> Dict[str, str]:
        page = self._prodi_page(prodi_id)
        return {
            "deskripsi": page.section_text("Informasi Umum"),
            "ilmu_yang_dipelajari": page.section_text("Ilmu yang Dipelajari"),
            "kompetensi": page.section_text("Kompetensi"),
        }

    def prodi_homebase(self, prodi_id: str, semester: Any) -> List[Dict[str, Any]]:
        page = self._prodi_page(prodi_id, semester)
        props = self._prodi_tabs_props(page) or {}
        homebase = props.get("homebase") or {}
        return homebase.get("rows") or []

    def prodi_penghitung_ratio(self, prodi_id: str, semester: Any) -> List[Dict[str, Any]]:
        page = self._prodi_page(prodi_id, semester)
        props = self._prodi_tabs_props(page) or {}
        rasio = props.get("rasio") or {}
        return rasio.get("rows") or []

    def prodi_num_students_lecturers(self, prodi_id: str) -> Dict[str, Any]:
        page = self._prodi_page(prodi_id)
        props = self._prodi_tabs_props(page) or {}
        return {
            "homebase": (props.get("homebase") or {}).get("rows") or [],
            "dosen_penghitung_rasio": (props.get("rasio") or {}).get("rows") or [],
            "mahasiswa": (props.get("mahasiswa") or {}).get("rows") or [],
            "semester": props.get("selected"),
            "semester_options": props.get("semesters") or [],
        }

    @staticmethod
    def _prodi_tabs_props(page: FlightPage) -> Optional[Dict[str, Any]]:
        for props in page.find_dicts_with("semesters", "homebase"):
            return props
        for props in page.find_dicts_with("semesters", "selected"):
            return props
        return None

    def _bidang_names(self) -> List[str]:
        def factory() -> List[str]:
            page = self.page("/program-studi", require="Bidang Ilmu")
            names = []
            for element in page.elements():
                href = find_href(element)
                if not isinstance(href, str) or not href.startswith("/program-studi/"):
                    continue
                name = unquote(href.split("/program-studi/", 1)[1]).strip("/")
                if name and name not in names:
                    names.append(name)
            return names or list(_BIDANG_FALLBACK)

        return self._cached("bidang-names", 600, factory)

    def bidang_ilmu(self) -> List[Dict[str, Any]]:
        page = self.page("/program-studi", require="Bidang Ilmu")
        return self._parse_bidang_cards(page)

    def _parse_bidang_cards(self, page: FlightPage) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        for element in page.elements():
            class_name = _class_of(element)
            if "bg-white" not in class_name or "rounded" not in class_name:
                continue
            href = find_href(element)
            if not isinstance(href, str) or not href.startswith("/program-studi/"):
                continue
            name = unquote(href.split("/program-studi/", 1)[1]).strip("/")
            if not name or name in seen:
                continue
            texts = page.visible_texts(element)
            if not any("Total Lulusan Mahasiswa" in text for text in texts):
                continue
            seen.add(name)
            total_lulusan = self._stat_after(texts, "Total Lulusan Mahasiswa")
            persentase = self._percentage_after(texts, "Persentase Lulusan")
            items.append(
                {
                    "bidang": name,
                    "total_lulusan_mahasiswa": total_lulusan,
                    "persentase_lulusan": persentase,
                    "href": href,
                }
            )
        return items

    def prodi_list(
        self,
        bidang: Optional[str] = None,
        limit: int = 10,
        offset: int = 0,
        q: str = "",
        **filters: Any,
    ) -> Dict[str, Any]:
        limit = max(int(limit), 1)
        offset = max(int(offset), 0)
        page_meta = offset // limit + 1
        if bidang:
            site_size = 24
            first_page = offset // site_size + 1
            last_page = (offset + limit - 1) // site_size + 1
            items: List[Dict[str, Any]] = []
            total = 0
            for site_page in range(first_page, last_page + 1):
                params: Dict[str, Any] = {
                    "size": site_size,
                    "page": site_page,
                    "q": q or "",
                }
                params.update(filters)
                page = self._list_page(
                    f"/program-studi/{quote(bidang, safe='')}", params=params
                )
                if site_page == first_page:
                    for props in page.find_dicts_with("total"):
                        total = int(props.get("total") or 0)
                        break
                batch = self._parse_prodi_cards(page, bidang)
                if not batch:
                    break
                items.extend(batch)
            start = offset - (first_page - 1) * site_size
            return {
                "data": items[start : start + limit],
                "total": total,
                "page": page_meta,
                "size": limit,
            }

        items = []
        total = 0
        seen: set = set()
        for name in self._bidang_names():
            params = {"size": 24, "q": q or ""}
            params.update(filters)
            page = self._list_page(
                f"/program-studi/{quote(name, safe='')}", params=params
            )
            for props in page.find_dicts_with("total"):
                total += int(props.get("total") or 0)
                break
            for item in self._parse_prodi_cards(page, name):
                key = (item.get("nama_prodi"), item.get("bidang"))
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
        return {
            "data": items[offset : offset + limit],
            "total": total,
            "page": page_meta,
            "size": limit,
        }

    def _parse_prodi_cards(self, page: FlightPage, bidang: str) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        for element in page.elements():
            if "rounded-2xl" not in _class_of(element):
                continue
            href = find_href(element)
            if not isinstance(href, str) or not href.startswith("/perbandingan-prodi?"):
                continue
            name = _query_value(href, "q")
            if not name or name in seen:
                continue
            texts = page.visible_texts(element)
            if not any("Total Lulusan Mahasiswa" in text for text in texts):
                continue
            seen.add(name)
            total_lulusan = self._stat_after(texts, "Total Lulusan Mahasiswa")
            persentase = self._percentage_after(texts, "Persentase Lulusan")
            display_name = _title_in(element) or unquote(name)
            items.append(
                {
                    "nama_prodi": display_name,
                    "bidang": unquote(_query_value(href, "bidang") or bidang),
                    "total_lulusan_mahasiswa": total_lulusan,
                    "persentase_lulusan": persentase,
                    "href": href,
                }
            )
        return items

    def graduation_rate_prodi(self, prodi_id: str) -> Dict[str, Any]:
        detail = self.prodi_detail(prodi_id)
        bidang = detail.get("bidang")
        name = detail.get("nama_prodi") or ""
        if not bidang or not name:
            raise NotFoundError("Bidang/nama program studi tidak ditemukan")
        page = self._list_page(
            f"/program-studi/{quote(str(bidang), safe='')}",
            params={"q": name, "size": 24},
        )
        for item in self._parse_prodi_cards(page, str(bidang)):
            if item["nama_prodi"].lower() == name.lower():
                return {
                    "id": prodi_id,
                    "nama_prodi": item["nama_prodi"],
                    "bidang": item["bidang"],
                    "persentase_lulusan": item["persentase_lulusan"],
                    "total_lulusan_mahasiswa": item["total_lulusan_mahasiswa"],
                }
        raise NotFoundError(
            "Persentase lulusan program studi tidak ditemukan",
            endpoint=f"/program-studi/{bidang}",
        )

    # -- content ------------------------------------------------------------
    def _content_items(
        self, kind: str, page_number: int, page_size: int, search: str
    ) -> Tuple[List[Dict[str, Any]], int]:
        label = "Total Publikasi" if kind == "publikasi" else "Total Pengumuman"
        parser = (
            self._parse_publication_articles
            if kind == "publikasi"
            else self._parse_announcement_articles
        )
        needed = max(page_number, 1) * max(page_size, 1)
        items: List[Dict[str, Any]] = []
        total = 0
        site_page = 1
        while True:
            page = self.page(
                f"/{kind}",
                params={"q": search or "", "page": site_page, "size": 25},
                require=label,
            )
            if site_page == 1:
                total = self._count_near_label(page, label)
            batch = parser(page)
            if not batch:
                break
            known = {item.get("judul") for item in items}
            for item in batch:
                if item.get("judul") in known:
                    continue
                items.append(item)
            if len(items) >= needed or len(items) >= total:
                break
            site_page += 1
            if site_page > 40:
                break
        start = (max(page_number, 1) - 1) * max(page_size, 1)
        return items[start : start + max(page_size, 1)], total

    def publications(
        self, page_number: int = 1, page_size: int = 10, search: str = ""
    ) -> Dict[str, Any]:
        items, total = self._content_items("publikasi", page_number, page_size, search)
        return {
            "data": items,
            "total": total,
            "page": page_number,
            "size": page_size,
        }

    def announcements(
        self, page_number: int = 1, page_size: int = 10, search: str = ""
    ) -> Dict[str, Any]:
        items, total = self._content_items("pengumuman", page_number, page_size, search)
        return {
            "data": items,
            "total": total,
            "page": page_number,
            "size": page_size,
        }

    def _parse_publication_articles(self, page: FlightPage) -> List[Dict[str, Any]]:
        return self._parse_content_items(page, "publikasi")

    def _parse_announcement_articles(self, page: FlightPage) -> List[Dict[str, Any]]:
        return self._parse_content_items(page, "pengumuman")

    @staticmethod
    def _heading_in(node: Any, tags: Tuple[str, ...]) -> str:
        for element in iter_elements(node):
            if (
                isinstance(element, list)
                and len(element) > 1
                and element[1] in tags
            ):
                text = _clean(text_of(element))
                if text:
                    return text
        return ""

    def _parse_content_items(
        self, page: FlightPage, kind: str
    ) -> List[Dict[str, Any]]:
        link_texts = ("Unduh", "Baca Selengkapnya")
        items: Dict[str, Dict[str, Any]] = {}

        def add(item: Dict[str, Any]) -> None:
            title = item.get("judul")
            if not title:
                return
            order = page.flight.find(title)
            item["_order"] = order if order >= 0 else 10**9
            existing = items.get(title)
            if existing is None:
                items[title] = item
                return
            if item["_order"] < existing["_order"]:
                existing["_order"] = item["_order"]
            for key, value in item.items():
                if value and not existing.get(key):
                    existing[key] = value

        for element in page.elements():
            title = self._heading_in(element, ("h2", "h3"))
            if not title:
                continue
            href = _link_by_text(element, link_texts)
            if not href:
                continue
            texts = page.visible_texts(element)
            date = next(
                (
                    text
                    for text in texts
                    if re.fullmatch(r"\d{1,2}\s+\w+\s+\d{4}", text)
                ),
                "",
            )
            path = next(
                (
                    str(props.get("path"))
                    for props in _props_with_path(element)
                    if str(props.get("path", "")).startswith("/publication/")
                ),
                None,
            )
            add({"judul": title, "tanggal": date, "url": href, "gambar": path})

        # The first card (and sometimes the whole card grid) is streamed as a
        # text row rather than a React element. Parse the obvious fields.
        for row in page.rows.values():
            if not isinstance(row, str) or '"h2"' not in row:
                continue
            title_match = re.search(r'"h2",null,\{[^}]*?"children":"([^"]+)"', row)
            if not title_match:
                continue
            title = _clean(title_match.group(1))
            date_match = re.search(
                r'"p",null,\{[^}]*?"children":"(\d{1,2}\s+\w+\s+\d{4})"', row
            )
            date = date_match.group(1) if date_match else ""
            href = ""
            for ref in re.findall(r"\$L([0-9a-f]+)", row):
                resolved = page.rows.get(ref)
                if resolved is None:
                    continue
                candidate = _link_by_text(resolved, link_texts)
                if candidate:
                    href = candidate
                    break
            if not href:
                href_match = re.search(r'"href":"([^"]+)"', row)
                href = href_match.group(1) if href_match else ""
            path_match = re.search(r'"(/publication/[^"]+)"', row)
            add(
                {
                    "judul": title,
                    "tanggal": date,
                    "url": href,
                    "gambar": path_match.group(1) if path_match else None,
                }
            )

        result = sorted(items.values(), key=lambda item: item.get("_order", 10**9))
        for item in result:
            item.pop("_order", None)
        return result

    def _parse_home_publications(
        self, page: FlightPage, limit: int = 4
    ) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        for element in page.elements():
            if "rounded-2xl" not in _class_of(element):
                continue
            if not any(
                str(props.get("path", "")).startswith("/publication/")
                for props in _props_with_path(element)
            ):
                continue
            href = find_href(element)
            texts = page.visible_texts(element)
            title = next((text for text in texts if len(text) > 8), "")
            if not title or title in seen:
                continue
            seen.add(title)
            date = next(
                (
                    text
                    for text in texts
                    if re.search(r"\d{1,2}\s+\w+\s+\d{4}", text)
                ),
                "",
            )
            path = next(
                (
                    str(props.get("path"))
                    for props in _props_with_path(element)
                    if str(props.get("path", "")).startswith("/publication/")
                ),
                None,
            )
            items.append(
                {
                    "judul": title,
                    "tanggal": date,
                    "url": href or "",
                    "gambar": path,
                }
            )
            if len(items) >= limit:
                break
        return items

    @staticmethod
    def _stat_after(texts: List[str], label: str) -> Optional[str]:
        for index, text in enumerate(texts):
            if label in text and index + 1 < len(texts):
                value = texts[index + 1]
                if value:
                    return value
        return None

    @staticmethod
    def _percentage_after(texts: List[str], label: str) -> Optional[str]:
        value = SiteBackend._stat_after(texts, label)
        if not value:
            return None
        if value.endswith("%"):
            return value
        for index, text in enumerate(texts):
            if label in text and index + 2 < len(texts) and texts[index + 2] == "%":
                return value + "%"
        return value + "%" if value.replace(",", "").replace(".", "").isdigit() else value

    @staticmethod
    def _count_near_label(page: FlightPage, label: str) -> int:
        for row in page.rows.values():
            for children in _children_lists(row):
                for index, child in enumerate(children):
                    if label in _clean(text_of(child)) and index > 0:
                        previous = _clean(text_of(children[index - 1]))
                        if previous.isdigit():
                            return int(previous)
        index = page.flight.find(label)
        if index >= 0:
            prefix = page.flight[max(0, index - 2000) : index]
            matches = re.findall(r'"children":"(\d+)"', prefix)
            if matches:
                return int(matches[-1])
        return 0

    def contributor(self) -> List[Dict[str, Any]]:
        page = self.page("/contributor", require="flip-card")
        items: List[Dict[str, Any]] = []
        seen: set = set()
        for element in page.elements():
            if not (
                isinstance(element, list)
                and len(element) > 3
                and element[1] == "li"
            ):
                continue
            class_name = _class_of(element)
            if "flip-card" not in class_name or "flip-card-inner" in class_name:
                continue
            texts = page.visible_texts(element)
            if not texts:
                continue
            name = texts[0]
            if name in seen:
                continue
            seen.add(name)
            role = texts[1] if len(texts) > 1 else ""
            university = texts[2] if len(texts) > 2 else ""
            description = next(
                (text for text in texts[3:] if len(text) > 40),
                "",
            )
            linkedin = next(
                (
                    href
                    for href in (find_href(child) for child in iter_elements(element))
                    if isinstance(href, str) and "linkedin.com" in href
                ),
                "",
            )
            items.append(
                {
                    "nama": name,
                    "peran": role,
                    "universitas": university,
                    "deskripsi": description,
                    "linkedin": linkedin,
                }
            )
        return items

    # -- home ---------------------------------------------------------------
    def home(self, content_limit: int = 4) -> Dict[str, Any]:
        page = self.page("/", require="Bidang Ilmu Terpopuler")
        bidang = self._parse_bidang_cards(page)
        publications = self._parse_home_publications(page, content_limit)
        return {
            "bidang_ilmu": bidang,
            "publikasi": publications,
            "pt": {"jumlah": None},
            "prodi": {"jumlah": None},
            "mahasiswa": {"jumlah_mahasiswa": None},
            "dosen": {"jumlah_dosen": None},
            "_note": (
                "Situs PDDIKTI baru tidak lagi menampilkan total PT/prodi/mahasiswa/dosen. "
                "Statistik resmi tersedia di https://data.kemdiktisaintek.go.id."
            ),
        }

    # -- media --------------------------------------------------------------
    def logo(self, kind: str, entity_id: str) -> str:
        if kind not in ("pt", "prodi"):
            raise ValueError("kind must be 'pt' or 'prodi'")
        return self.transport.get_image_base64(
            f"/media/logo?type={kind}&id={quote(entity_id, safe='=')}"
        )

    def sarpras(self, sarpras_id: str) -> str:
        return self.transport.get_image_base64(
            f"/media/sarpras?id={quote(sarpras_id, safe='=')}"
        )

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _table_records(
        table: Optional[Dict[str, Any]], mapping: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        if not table:
            return []
        headers = table.get("headers") or []
        records = []
        for row in table.get("rows") or []:
            record = {}
            for index, value in enumerate(row):
                if index >= len(headers):
                    continue
                key = mapping.get(headers[index])
                if key:
                    record[key] = value
            if record:
                records.append(record)
        return records


def page_flight(page: FlightPage) -> Any:
    """Return a node containing the whole flight payload for text scanning."""
    return list(page.rows.values())


def _direct_href(node: Any) -> Optional[str]:
    if not (
        isinstance(node, list)
        and len(node) > 3
        and isinstance(node[3], dict)
    ):
        return None
    href = node[3].get("href")
    return href if isinstance(href, str) else None


def _class_of(node: Any) -> str:
    if not (
        isinstance(node, list)
        and len(node) > 3
        and isinstance(node[3], dict)
    ):
        return ""
    return str(node[3].get("className", ""))


def _title_in(node: Any) -> str:
    for element in iter_elements(node):
        if not (isinstance(element, list) and len(element) > 3 and isinstance(element[3], dict)):
            continue
        title = element[3].get("title")
        if isinstance(title, str) and title.strip():
            return _clean(title)
    return ""


def _location_text(page: FlightPage) -> str:
    candidates: List[str] = []
    for element in page.elements():
        text = _clean(text_of(element))
        if ", Prov." in text and len(text) < 160:
            candidates.append(text)
    if not candidates:
        return ""
    return min(candidates, key=len)


def _link_by_text(node: Any, link_texts: Iterable[str]) -> str:
    for element in iter_elements(node):
        if not (
            isinstance(element, list)
            and len(element) > 3
            and isinstance(element[3], dict)
        ):
            continue
        href = element[3].get("href")
        if not isinstance(href, str) or not href:
            continue
        text = _clean(text_of(element))
        if any(needle in text for needle in link_texts):
            return href
    return ""


def _find_email(page: FlightPage) -> str:
    for text in page.visible_texts(page_flight(page)):
        if "@" not in text:
            continue
        clean = re.sub(r"^[^A-Za-z0-9]+", "", text)
        match = _EMAIL_RE.search(clean)
        if match:
            return match.group(0)
    return ""


def _find_website(page: FlightPage) -> str:
    for text in page.visible_texts(page_flight(page)):
        match = re.search(r"https?://[^\s\"<>]+", text)
        if match:
            url = match.group(0).rstrip(".,;)")
            if any(
                blocked in url
                for blocked in (
                    "pddikti.",
                    "kemdiktisaintek",
                    "schema.org",
                    "google.com",
                    "facebook.com",
                    "twitter.com",
                    "instagram.com",
                    "youtube.com",
                    "linkedin.com",
                )
            ):
                continue
            return url
    for element in page.elements():
        href = find_href(element)
        if not isinstance(href, str) or not href.startswith("http"):
            continue
        if any(
            blocked in href
            for blocked in (
                "pddikti.",
                "kemdiktisaintek",
                "schema.org",
                "google.com",
                "facebook.com",
                "twitter.com",
                "instagram.com",
                "youtube.com",
                "linkedin.com",
            )
        ):
            continue
        return href
    return ""


def _children_lists(node: Any) -> Iterable[List[Any]]:
    if isinstance(node, list):
        if node and node[0] == "$":
            children = node[3].get("children") if len(node) > 3 else None
            if isinstance(children, list):
                yield children
            for value in (node[3].values() if len(node) > 3 else []):
                yield from _children_lists(value)
        else:
            yield node
            for item in node:
                yield from _children_lists(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _children_lists(value)


def _props_with_path(node: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(node, list):
        if node and node[0] == "$" and len(node) > 3 and isinstance(node[3], dict):
            if "path" in node[3]:
                yield node[3]
            for value in node[3].values():
                yield from _props_with_path(value)
        else:
            for item in node:
                yield from _props_with_path(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _props_with_path(value)
