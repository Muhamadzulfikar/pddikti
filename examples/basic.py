"""Contoh pemakaian paket pddikti.

Jalankan:  python3 examples/basic.py
Login pertama akan membuka browser untuk menyelesaikan Cloudflare Turnstile.
"""

from pddikti import Client, PDDIKTIError


def main() -> None:
    with Client() as pdd:
        try:
            mhs = pdd.search_mahasiswa("budi")
            for item in mhs["data"][:3]:
                print(item["nama"], "-", item["nama_pt"])

            if mhs["data"]:
                detail = pdd.get_detail_mhs(mhs["data"][0]["id"])
                print("Detail:", detail["data"]["nama_pt"])

            print("Total mahasiswa aktif:", pdd.get_mahasiswa_count_active()["data"])

            pt = pdd.search_pt("universitas indonesia")["data"][0]
            print("PT:", pt["nama"], "kode", pt["kode"])
            print("Rasio:", pdd.get_rasio_pt(pt["id"])["data"])
        except PDDIKTIError as exc:
            print("Gagal:", exc)


if __name__ == "__main__":
    main()
