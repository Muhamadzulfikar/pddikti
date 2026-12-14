import json

import pytest

from pddikti import Client, ManualCookieSession, UnsupportedError
from pddikti.flight import FlightPage
from pddikti.site import SiteBackend


class FakeProvider:
    def refresh(self):
        raise AssertionError("refresh should not be needed in these tests")


class FakeTransport:
    def __init__(self, html):
        self.html = html
        self.provider = FakeProvider()

    def get_text(self, path, params=None):
        return self.html

    def get_image_base64(self, path, params=None):
        return "aGVsbG8="


def make_page(rows):
    flight = "\n".join(f"{key}:{json.dumps(value)}" for key, value in rows.items())
    push = json.dumps(flight)
    return (
        "<html><head><title>Test | PDDikti</title></head><body>"
        f"<script>self.__next_f.push([1,{push}])</script></body></html>"
    )


def element(tag, *, key=None, children=None, **props):
    payload = dict(props)
    if children is not None:
        payload["children"] = children
    return ["$", tag, key, payload]


def text(value):
    return value


def test_label_values_and_table():
    table = element(
        "table",
        children=[
            element("caption", children="Riwayat pendidikan dosen"),
            element(
                "thead",
                children=[
                    element(
                        "tr",
                        children=[
                            element("th", children="Perguruan Tinggi"),
                            element("th", children="Jenjang"),
                        ],
                    )
                ],
            ),
            element(
                "tbody",
                children=[
                    element(
                        "tr",
                        children=[
                            element("td", children="Universitas A"),
                            element("td", children="S1"),
                        ],
                    )
                ],
            ),
        ],
    )
    page = FlightPage(
        make_page(
            {
                "1": element(
                    "div",
                    children=[
                        element("p", children="Nama"),
                        element("p", children="Budi"),
                    ],
                ),
                "2": table,
            }
        )
    )
    assert page.label_values()["Nama"] == "Budi"
    parsed = page.table_by_caption("Riwayat pendidikan dosen")
    assert parsed["headers"] == ["Perguruan Tinggi", "Jenjang"]
    assert parsed["rows"] == [["Universitas A", "S1"]]


def test_teaching_history_and_portfolio():
    groups = [
        {
            "semester": "2024/2025 Ganjil",
            "rows": [{"nama_matkul": "Algoritma", "kode_matkul": "001"}],
        }
    ]
    portfolio = {
        "data": [{"judul_kegiatan": "Riset A", "tahun_kegiatan": "2024"}],
        "columns": [],
        "caption": "Penelitian",
    }
    page_html = make_page(
        {
            "1": element("$L46", children=[element("h2", children="Teaching")]),
            "2": element(
                "div",
                children=[
                    element("$L45", **portfolio),
                ],
            ),
            "3d": element("$L46", groups=groups),
        }
    )
    backend = SiteBackend(FakeTransport(page_html))
    assert backend.dosen_teaching_history("abc123") == groups
    assert backend.dosen_portfolio("abc123", "Penelitian") == portfolio["data"]


def test_search_tables():
    def row(entity_id, name, pt):
        return element(
            "tr",
            key=f"{entity_id}-0",
            children=[
                element("td", children=[element("span", children=[name])]),
                element("td", children=[element("span", children=[pt])]),
                element(
                    "td",
                    children=[
                        element(
                            "$Lc",
                            href=f"/detail-dosen/{entity_id}",
                            children="Lihat Detail",
                        )
                    ],
                ),
            ],
        )

    page_html = make_page(
        {
            "1": [
                element(
                    "div",
                    children=[
                        element(
                            "$L34",
                            caption="Hasil pencarian Dosen",
                            head=element(
                                "tr",
                                children=[
                                    element("th", children="Nama"),
                                    element("th", children="Perguruan Tinggi"),
                                    element("th", children="Aksi"),
                                ],
                            ),
                            rows=[row("abc==", "Budi", "PT A")],
                        )
                    ],
                )
            ]
        }
    )
    backend = SiteBackend(FakeTransport(page_html))
    categories = backend.search("budi")
    assert categories["dosen"] == [
        {
            "id": "abc==",
            "href": "/detail-dosen/abc==",
            "nama": "Budi",
            "nama_pt": "PT A",
        }
    ]


def test_pt_rows_and_semester_options():
    rows = [{"nama_prodi": "Informatika", "jumlah_dosen": 2, "jumlah_mahasiswa": 10}]
    props = {
        "rows": rows,
        "semester": "20241",
        "semesterOptions": [{"value": "20241", "label": "Ganjil 2024"}],
    }
    page_html = make_page(
        {
            "1": element(
                "div",
                children=[
                    element("h1", children="Universitas Uji"),
                    element("p", children="Kota Uji, Prov. Uji"),
                    element("p", children="Kode"),
                    element("p", children="123"),
                ],
            ),
            "2": element("$L41", **props),
        }
    )
    backend = SiteBackend(FakeTransport(page_html))
    detail = backend.pt_detail("abc")
    assert detail["nama"] == "Universitas Uji"
    assert detail["kota_provinsi"] == "Kota Uji, Prov. Uji"
    assert detail["jumlah_dosen"] == 2
    assert detail["jumlah_mahasiswa"] == 10
    assert detail["semester"] == "20241"
    assert backend.pt_prodi("abc", "20241") == rows


def test_content_count_and_articles():
    article = element(
        "article",
        children=[
            element("h2", children="Pengumuman A"),
            element("p", children="25 April 2025"),
            element("a", href="https://example.com/a.pdf", children="Baca Selengkapnya"),
        ],
    )
    page_html = make_page(
        {
            "1": element(
                "div",
                children=[
                    element("span", children="1"),
                    element("span", children=[" ", "Total Pengumuman"]),
                ],
            ),
            "2": article,
        }
    )
    backend = SiteBackend(FakeTransport(page_html))
    result = backend.announcements()
    assert result["total"] == 1
    assert result["data"][0]["judul"] == "Pengumuman A"
    assert result["data"][0]["url"] == "https://example.com/a.pdf"


def test_unsupported_methods():
    client = Client(session=ManualCookieSession("cookie-value"))
    with pytest.raises(UnsupportedError):
        client.get_prodi_count()
    with pytest.raises(UnsupportedError):
        client.get_pt_locations()
    client.close()
