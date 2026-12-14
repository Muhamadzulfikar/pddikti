"""High-level PDDIKTI client.

The upstream JSON API was removed when PDDIKTI moved to a Next.js frontend.
This client keeps the historical method names where possible and reads the
data from the new server-rendered pages (see :mod:`pddikti.site`).
"""

from typing import Any, Dict, Optional

from .endpoints import validate_id, validate_keyword, validate_semester
from .exceptions import UnsupportedError
from .session import BaseSessionProvider, PlaywrightSession
from .site import SiteBackend
from .transport import Transport


def _ok(data: Any) -> Dict[str, Any]:
    return {"status": "success", "data": data}


def _unsupported(name: str, detail: str = "") -> None:
    message = f"{name} tidak tersedia di situs PDDIKTI yang baru."
    if detail:
        message += f" {detail}"
    raise UnsupportedError(message)


class Client:
    """Client for the public PDDIKTI website.

    A session is created automatically on first use (via Playwright) and cached
    on disk. All methods return parsed data and raise :class:`PDDIKTIError`
    subclasses on failure.
    """

    def __init__(
        self,
        session: Optional[BaseSessionProvider] = None,
        *,
        base_url: Optional[str] = None,
        timeout: int = 30,
        session_file: Optional[str] = None,
        cf_clearance: Optional[str] = None,
        http_session: Any = None,
    ) -> None:
        if session is None:
            session = PlaywrightSession(session_file=session_file)
        self.session = session
        self._transport = Transport(
            provider=session,
            base_url=base_url,
            timeout=timeout,
            cf_clearance=cf_clearance,
            http_session=http_session,
        )
        self._site = SiteBackend(self._transport)

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        self._transport.close()

    def get(self, path: str, **params: Any) -> Any:
        """Escape hatch: GET an arbitrary API path/URL.

        The old JSON API is gone; this remains useful for media/session
        endpoints and for experimenting with any future JSON route.
        """
        return self._transport.get(path, params=params or None)

    # -- Search ---------------------------------------------------------------
    def search_all(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return _ok(self._site.search(keyword))

    def search_mahasiswa(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return _ok(self._site.search(keyword)["mahasiswa"])

    def search_dosen(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return _ok(self._site.search(keyword)["dosen"])

    def search_pt(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return _ok(self._site.search(keyword)["pt"])

    def search_prodi(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return _ok(self._site.search(keyword)["prodi"])

    def search_pt_filter(
        self, limit: int = 10, offset: int = 0, **filters: Any
    ) -> Dict[str, Any]:
        result = self._site.pt_list(limit=limit, offset=offset, **filters)
        return _ok(result)

    def search_prodi_filter(
        self, limit: int = 10, offset: int = 0, **filters: Any
    ) -> Dict[str, Any]:
        bidang = filters.pop("bidang", None)
        keyword = filters.pop("q", None) or filters.pop("nama", None) or ""
        result = self._site.prodi_list(
            bidang=bidang, limit=limit, offset=offset, q=str(keyword), **filters
        )
        return _ok(result)

    # -- Students -------------------------------------------------------------
    def get_detail_mhs(self, mahasiswa_id: str) -> Dict[str, Any]:
        validate_id(mahasiswa_id, "Mahasiswa ID")
        return _ok(self._site.mhs_detail(mahasiswa_id))

    # -- Lecturers ------------------------------------------------------------
    def get_dosen_profile(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_profile(dosen_id))

    def get_dosen_penelitian(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_portfolio(dosen_id, "Penelitian"))

    def get_dosen_pengabdian(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(
            self._site.dosen_portfolio(dosen_id, "Pengabdian kepada masyarakat")
        )

    def get_dosen_karya(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_portfolio(dosen_id, "Publikasi karya"))

    def get_dosen_paten(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_portfolio(dosen_id, "HKI/Paten"))

    def get_dosen_study_history(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_study_history(dosen_id))

    def get_dosen_teaching_history(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return _ok(self._site.dosen_teaching_history(dosen_id))

    # -- Universities ---------------------------------------------------------
    def get_detail_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(self._site.pt_detail(pt_id))

    def get_pt_current_semester(self) -> Dict[str, Any]:
        return _ok({"semester": self._site.pt_current_semester()})

    def get_prodi_pt(self, pt_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        semester = validate_semester(tahun, "Academic semester")
        return _ok(self._site.pt_prodi(pt_id, semester))

    def get_logo_pt(self, pt_id: str) -> str:
        validate_id(pt_id, "PT ID")
        return self._site.logo("pt", pt_id)

    def get_rasio_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok({"rasio": self._site.pt_detail(pt_id).get("rasio")})

    def get_mahasiswa_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(
            {"jumlah_mahasiswa": self._site.pt_detail(pt_id).get("jumlah_mahasiswa")}
        )

    def get_waktu_studi_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(self._site.pt_detail(pt_id).get("masa_studi", []))

    def get_name_histories_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(self._site.pt_detail(pt_id).get("riwayat_nama", []))

    def get_cost_range_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok({"range_biaya_kuliah": self._site.pt_detail(pt_id).get("biaya_kuliah")})

    def get_graduation_rate_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(self._site.pt_graduation_rate(pt_id))

    def get_jumlah_prodi_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok({"jumlah_prodi": self._site.pt_detail(pt_id).get("jumlah_prodi")})

    def get_jumlah_mahasiswa_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok({"jumlah_mahasiswa": self._site.pt_detail(pt_id).get("jumlah_mahasiswa")})

    def get_jumlah_dosen_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok({"jumlah_dosen": self._site.pt_detail(pt_id).get("jumlah_dosen")})

    def get_sarpras_file_name_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return _ok(self._site.pt_detail(pt_id).get("fasilitas", []))

    def get_sarpras_blob_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        files = []
        for facility in self._site.pt_detail(pt_id).get("fasilitas", []):
            sarpras_id = facility.get("id")
            if not sarpras_id:
                continue
            files.append(
                {
                    "id": sarpras_id,
                    "nama": facility.get("nama", ""),
                    "content_base64": self._site.sarpras(sarpras_id),
                }
            )
        return _ok(files)

    # -- Study programs -------------------------------------------------------
    def get_detail_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(self._site.prodi_detail(prodi_id))

    def get_desc_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(self._site.prodi_desc(prodi_id))

    def get_name_histories_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(self._site.prodi_detail(prodi_id).get("riwayat_nama", []))

    def get_num_students_lecturers_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(self._site.prodi_num_students_lecturers(prodi_id))

    def get_cost_range_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok({"range_biaya_kuliah": self._site.prodi_detail(prodi_id).get("biaya_kuliah")})

    def get_daya_tampung_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        _unsupported(
            "get_daya_tampung_prodi",
            "Data daya tampung tidak ditampilkan lagi di detail program studi.",
        )

    def get_rasio_dosen_mahasiswa_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(
            {
                "rasio": self._site.prodi_detail(prodi_id).get(
                    "rasio_dosen_mahasiswa"
                )
            }
        )

    def get_graduation_rate_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return _ok(self._site.graduation_rate_prodi(prodi_id))

    def get_logo_prodi(self, pt_id: str) -> str:
        validate_id(pt_id, "Prodi ID")
        return self._site.logo("prodi", pt_id)

    def get_homebase_prodi(self, prodi_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        semester = validate_semester(tahun, "Academic semester")
        return _ok(self._site.prodi_homebase(prodi_id, semester))

    def get_penghitung_ratio_prodi(self, prodi_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        semester = validate_semester(tahun, "Academic semester")
        return _ok(self._site.prodi_penghitung_ratio(prodi_id, semester))

    # -- Aggregate counts -----------------------------------------------------
    def get_dosen_count_active(self) -> Dict[str, Any]:
        _unsupported("get_dosen_count_active")

    def get_mahasiswa_count_active(self) -> Dict[str, Any]:
        _unsupported("get_mahasiswa_count_active")

    def get_prodi_count(self) -> Dict[str, Any]:
        _unsupported(
            "get_prodi_count",
            "Situs baru tidak menampilkan total seluruh program studi; "
            "yang tersedia hanya jumlah nama program studi unik per bidang ilmu.",
        )

    def get_pt_count(self) -> Dict[str, Any]:
        return _ok({"jumlah": self._site.pt_count()})

    def get_dosen_count(self) -> Dict[str, Any]:
        _unsupported("get_dosen_count")

    def get_mahasiswa_count(self) -> Dict[str, Any]:
        _unsupported("get_mahasiswa_count")

    # -- Visualizations -------------------------------------------------------
    def get_data_dosen_keaktifan(self) -> Dict[str, Any]:
        _unsupported("get_data_dosen_keaktifan")

    def get_data_dosen_bidang(self) -> Dict[str, Any]:
        _unsupported("get_data_dosen_bidang")

    def get_data_dosen_jenis_kelamin(self) -> Dict[str, Any]:
        _unsupported("get_data_dosen_jenis_kelamin")

    def get_data_dosen_jenjang(self) -> Dict[str, Any]:
        _unsupported("get_data_dosen_jenjang")

    def get_data_dosen_ikatan(self) -> Dict[str, Any]:
        _unsupported("get_data_dosen_ikatan")

    def get_data_mahasiswa_bidang(self) -> Dict[str, Any]:
        _unsupported("get_data_mahasiswa_bidang")

    def get_data_mahasiswa_jenis_kelamin(self) -> Dict[str, Any]:
        _unsupported("get_data_mahasiswa_jenis_kelamin")

    def get_data_mahasiswa_jenjang(self) -> Dict[str, Any]:
        _unsupported("get_data_mahasiswa_jenjang")

    def get_data_mahasiswa_kelompok_lembaga(self) -> Dict[str, Any]:
        _unsupported("get_data_mahasiswa_kelompok_lembaga")

    def get_data_mahasiswa_status(self) -> Dict[str, Any]:
        _unsupported("get_data_mahasiswa_status")

    def get_data_pt_bentuk(self) -> Dict[str, Any]:
        _unsupported("get_data_pt_bentuk")

    def get_data_pt_akreditasi(self) -> Dict[str, Any]:
        _unsupported("get_data_pt_akreditasi")

    def get_data_pt_kelompok_pembina(self) -> Dict[str, Any]:
        _unsupported("get_data_pt_kelompok_pembina")

    def get_data_pt_provinsi(self) -> Dict[str, Any]:
        _unsupported("get_data_pt_provinsi")

    def get_data_prodi_jenjang(self) -> Dict[str, Any]:
        _unsupported("get_data_prodi_jenjang")

    def get_data_prodi_akreditasi(self) -> Dict[str, Any]:
        _unsupported("get_data_prodi_akreditasi")

    def get_data_prodi_bidang_ilmu(self) -> Dict[str, Any]:
        return _ok(self._site.bidang_ilmu())

    def get_data_prodi_kelompok_pembina(self) -> Dict[str, Any]:
        _unsupported("get_data_prodi_kelompok_pembina")

    # -- Misc -----------------------------------------------------------------
    def get_beranda(self, content_limit: int = 4) -> Dict[str, Any]:
        return _ok(self._site.home(content_limit=content_limit))

    def get_contributor(self) -> Dict[str, Any]:
        return _ok(self._site.contributor())

    def _content(
        self, kind: str, page: int, page_size: int, search: str
    ) -> Dict[str, Any]:
        if kind == "publications":
            return _ok(self._site.publications(page, page_size, search))
        return _ok(self._site.announcements(page, page_size, search))

    def get_news(self, page: int = 1, page_size: int = 10, search: str = "") -> Dict[str, Any]:
        return self._content("announcements", page, page_size, search)

    def get_announcements(
        self, page: int = 1, page_size: int = 10, search: str = ""
    ) -> Dict[str, Any]:
        return self._content("announcements", page, page_size, search)

    def get_publications(
        self, page: int = 1, page_size: int = 10, search: str = ""
    ) -> Dict[str, Any]:
        return self._content("publications", page, page_size, search)

    def get_activities(
        self, page: int = 1, page_size: int = 10, search: str = ""
    ) -> Dict[str, Any]:
        _unsupported(
            "get_activities", "Halaman aktivitas/kegiatan tidak ada di situs baru."
        )

    def get_activity_detail(self, activity_id: str) -> Dict[str, Any]:
        validate_id(activity_id, "Activity ID")
        _unsupported(
            "get_activity_detail", "Halaman aktivitas/kegiatan tidak ada di situs baru."
        )

    def get_pt_locations(self) -> Dict[str, Any]:
        _unsupported(
            "get_pt_locations",
            "Peta baru hanya menampilkan agregat wilayah, bukan daftar koordinat PT.",
        )

    def get_bidang_ilmu_prodi(self) -> Dict[str, Any]:
        return _ok(self._site.bidang_ilmu())
