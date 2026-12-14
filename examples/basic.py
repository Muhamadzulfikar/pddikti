"""Contoh pemakaian paket pddikti.

Jalankan:  python3 examples/basic.py
Login pertama akan membuka browser untuk menyelesaikan Cloudflare Turnstile.
"""

from pddikti import Client, PDDIKTIError


def main() -> None:
    with Client() as pdd:
        try:
            dosen = pdd.search_dosen("budi")["data"]
            if dosen:
                d = dosen[0]
                print("Dosen:", d["nama"], "-", d.get("nama_pt") or "-")

                profile = pdd.get_dosen_profile(d["id"])["data"]
                print("Profil:", profile["nama"], "|", profile["status_aktivitas"])

                teaching = pdd.get_dosen_teaching_history(d["id"])["data"]
                for group in teaching[:2]:
                    print("  Riwayat mengajar", group["semester"], "-", len(group["rows"]), "kelas")

            mhs = pdd.search_mahasiswa("budi")["data"]
            for item in mhs[:3]:
                print("Mahasiswa:", item["nama"], "-", item["nama_pt"])

            if mhs:
                detail = pdd.get_detail_mhs(mhs[0]["id"])["data"]
                print("Detail:", detail["nama_pt"], "/", detail["nama_prodi"])

            pt = pdd.search_pt("universitas indonesia")["data"][0]
            print("PT:", pt["nama"], "kode", pt.get("kode_pt"))
            detail_pt = pdd.get_detail_pt(pt["id"])["data"]
            print("Rasio dosen:mahasiswa:", detail_pt.get("rasio"))

            print("Total PT:", pdd.get_pt_count()["data"]["jumlah"])

            latest = pdd.get_publications(page=1, page_size=2)["data"]["data"]
            for publication in latest:
                print("Publikasi:", publication["judul"])
        except PDDIKTIError as exc:
            print("Gagal:", exc)


if __name__ == "__main__":
    main()
