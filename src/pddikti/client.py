"""High-level PDDIKTI API client."""

from typing import Any, Dict, Optional

from .endpoints import (
    build_path,
    validate_id,
    validate_keyword,
    validate_semester,
)
from .session import BaseSessionProvider, PlaywrightSession
from .transport import Transport


class Client:
    """Client for the PDDIKTI public API.

    A session is created automatically on first use (via Playwright) and cached
    on disk. All methods return parsed JSON and raise :class:`PDDIKTIError`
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

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        self._transport.close()

    def get(self, path: str, **params: Any) -> Any:
        """Escape hatch: GET an arbitrary API path/URL."""
        return self._transport.get(path, params=params or None)

    # -- Search ---------------------------------------------------------------
    def search_all(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return self._transport.get(build_path("pencarian/all", keyword))

    def search_mahasiswa(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return self._transport.get(build_path("pencarian/mhs", keyword))

    def search_dosen(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return self._transport.get(build_path("pencarian/dosen", keyword))

    def search_pt(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return self._transport.get(build_path("pencarian/pt", keyword))

    def search_prodi(self, keyword: str) -> Dict[str, Any]:
        validate_keyword(keyword)
        return self._transport.get(build_path("pencarian/prodi", keyword))

    def search_pt_filter(
        self, limit: int = 10, offset: int = 0, **filters: Any
    ) -> Dict[str, Any]:
        params = {"limit": limit, "offset": offset, **filters}
        return self._transport.get("v2/pt/search/filter", params=params)

    def search_prodi_filter(
        self, limit: int = 10, offset: int = 0, **filters: Any
    ) -> Dict[str, Any]:
        params = {"limit": limit, "offset": offset, **filters}
        return self._transport.get("v2/prodi/search/filter", params=params)

    # -- Students -------------------------------------------------------------
    def get_detail_mhs(self, mahasiswa_id: str) -> Dict[str, Any]:
        validate_id(mahasiswa_id, "Mahasiswa ID")
        return self._transport.post("detail/mhs", json_body={"id": mahasiswa_id})

    # -- Lecturers ------------------------------------------------------------
    def get_dosen_profile(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post("dosen/profile", json_body={"id": dosen_id})

    def get_dosen_penelitian(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post(
            "dosen/portofolio/penelitian", json_body={"id": dosen_id}
        )

    def get_dosen_pengabdian(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post(
            "dosen/portofolio/pengabdian", json_body={"id": dosen_id}
        )

    def get_dosen_karya(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post("dosen/portofolio/karya", json_body={"id": dosen_id})

    def get_dosen_paten(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post("dosen/portofolio/paten", json_body={"id": dosen_id})

    def get_dosen_study_history(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post("dosen/study-history", json_body={"id": dosen_id})

    def get_dosen_teaching_history(self, dosen_id: str) -> Dict[str, Any]:
        validate_id(dosen_id, "Dosen ID")
        return self._transport.post("dosen/teaching-history", json_body={"id": dosen_id})

    # -- Universities ---------------------------------------------------------
    def get_detail_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/detail", pt_id))

    def get_pt_current_semester(self) -> Dict[str, Any]:
        return self._transport.get("pt/current-semester")

    def get_prodi_pt(self, pt_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        semester = validate_semester(tahun, "Academic semester")
        return self._transport.get(build_path("pt/prodi", pt_id, semester))

    def get_logo_pt(self, pt_id: str) -> str:
        validate_id(pt_id, "PT ID")
        return self._transport.get_image_base64(build_path("pt/logo", pt_id))

    def get_rasio_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/rasio", pt_id))

    def get_mahasiswa_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/mahasiswa", pt_id))

    def get_waktu_studi_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/waktu-studi", pt_id))

    def get_name_histories_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/name-histories", pt_id))

    def get_cost_range_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/cost-range", pt_id))

    def get_graduation_rate_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/graduation-rate", pt_id))

    def get_jumlah_prodi_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/jumlah-prodi", pt_id))

    def get_jumlah_mahasiswa_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/jumlah-mahasiswa", pt_id))

    def get_jumlah_dosen_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/jumlah-dosen", pt_id))

    def get_sarpras_file_name_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/sarpras-file-name", pt_id))

    def get_sarpras_blob_pt(self, pt_id: str) -> Dict[str, Any]:
        validate_id(pt_id, "PT ID")
        return self._transport.get(build_path("pt/sarpras-blob", pt_id))

    # -- Study programs -------------------------------------------------------
    def get_detail_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/detail", prodi_id))

    def get_desc_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/desc", prodi_id))

    def get_name_histories_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/name-histories", prodi_id))

    def get_num_students_lecturers_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/num-students-lecturers", prodi_id))

    def get_cost_range_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/cost-range", prodi_id))

    def get_daya_tampung_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/daya-tampung", prodi_id))

    def get_rasio_dosen_mahasiswa_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/rasio-dosen-mahasiswa", prodi_id))

    def get_graduation_rate_prodi(self, prodi_id: str) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        return self._transport.get(build_path("prodi/graduation-rate", prodi_id))

    def get_logo_prodi(self, pt_id: str) -> str:
        validate_id(pt_id, "PT ID")
        return self._transport.get_image_base64(build_path("prodi/logo-pt", pt_id))

    def get_homebase_prodi(self, prodi_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        semester = validate_semester(tahun, "Academic semester")
        return self._transport.get(
            build_path("dosen/homebase", prodi_id), params={"semester": semester}
        )

    def get_penghitung_ratio_prodi(self, prodi_id: str, tahun: Any) -> Dict[str, Any]:
        validate_id(prodi_id, "Prodi ID")
        semester = validate_semester(tahun, "Academic semester")
        return self._transport.get(
            build_path("dosen/penghitung-ratio", prodi_id), params={"semester": semester}
        )

    # -- Aggregate counts -----------------------------------------------------
    def get_dosen_count_active(self) -> Dict[str, Any]:
        return self._transport.get("dosen/count-active")

    def get_mahasiswa_count_active(self) -> Dict[str, Any]:
        return self._transport.get("mahasiswa/count-active")

    def get_prodi_count(self) -> Dict[str, Any]:
        return self._transport.get("prodi/count")

    def get_pt_count(self) -> Dict[str, Any]:
        return self._transport.get("pt/count")

    def get_dosen_count(self) -> Dict[str, Any]:
        return self._transport.get("dosen/count")

    def get_mahasiswa_count(self) -> Dict[str, Any]:
        return self._transport.get("mahasiswa/count")

    # -- Visualizations -------------------------------------------------------
    def get_data_dosen_keaktifan(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/dosen-keaktifan")

    def get_data_dosen_bidang(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/dosen-bidang")

    def get_data_dosen_jenis_kelamin(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/dosen-jenis-kelamin")

    def get_data_dosen_jenjang(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/dosen-jenjang")

    def get_data_dosen_ikatan(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/dosen-ikatan")

    def get_data_mahasiswa_bidang(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/mahasiswa-bidang")

    def get_data_mahasiswa_jenis_kelamin(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/mahasiswa-jenis-kelamin")

    def get_data_mahasiswa_jenjang(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/mahasiswa-jenjang")

    def get_data_mahasiswa_kelompok_lembaga(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/mahasiswa-kelompok-lembaga")

    def get_data_mahasiswa_status(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/mahasiswa-status")

    def get_data_pt_bentuk(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/pt-bentuk")

    def get_data_pt_akreditasi(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/pt-akreditasi")

    def get_data_pt_kelompok_pembina(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/pt-kelompok-pembina")

    def get_data_pt_provinsi(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/pt-provinsi")

    def get_data_prodi_jenjang(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/prodi-jenjang")

    def get_data_prodi_akreditasi(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/prodi-akreditasi")

    def get_data_prodi_bidang_ilmu(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/prodi-bidang-ilmu")

    def get_data_prodi_kelompok_pembina(self) -> Dict[str, Any]:
        return self._transport.get("visualisasi/prodi-kelompok-pembina")

    # -- Misc -----------------------------------------------------------------
    def get_beranda(self, content_limit: int = 4) -> Dict[str, Any]:
        return self._transport.get("beranda", params={"content_limit": content_limit})

    def get_contributor(self) -> Dict[str, Any]:
        return self._transport.get("contributor/contributor")

    def _content(self, kind: str, page: int, page_size: int, search: str) -> Dict[str, Any]:
        params = {"page_size": page_size, "page": page, "search": search or ""}
        return self._transport.get(f"content/{kind}", params=params)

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
        return self._content("activities", page, page_size, search)

    def get_activity_detail(self, activity_id: str) -> Dict[str, Any]:
        validate_id(activity_id, "Activity ID")
        return self._transport.get(build_path("content/activities", activity_id))

    def get_pt_locations(self) -> Dict[str, Any]:
        return self._transport.get("pt/locations")

    def get_bidang_ilmu_prodi(self) -> Dict[str, Any]:
        return self._transport.get("prodi/bidang-ilmu")
