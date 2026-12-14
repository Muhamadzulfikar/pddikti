"""Command-line interface for the pddikti client."""

import argparse
import json
import sys

from .client import Client
from .exceptions import PDDIKTIError
from .session import PlaywrightSession, SessionStore


def _print_json(data) -> None:
    if isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


def _fmt_expiry(session) -> str:
    import time

    if not session.expires_at:
        return "?"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(session.expires_at / 1000))


def cmd_login(args) -> int:
    provider = PlaywrightSession(
        session_file=args.session_file,
        headless=args.headless,
        keyword=args.keyword,
    )
    session = provider.get()
    provider.close()
    print("Sesi disimpan di:", provider.store.path)
    print("Cookie :", session.cookie_header())
    print("Expiry :", _fmt_expiry(session), "| max_requests:", session.max_requests)
    print("\nUntuk request langsung ke situs, tambahkan header:")
    print(f"  Cookie: {session.cookie_header()}")
    print(f"  User-Agent: {session.user_agent}")
    print("  Accept: text/html,application/xhtml+xml")
    print("  Origin: https://pddikti.kemdiktisaintek.go.id")
    print("  Referer: https://pddikti.kemdiktisaintek.go.id/")
    return 0


def cmd_info(args) -> int:
    store = SessionStore(args.session_file)
    session = store.load()
    if not session:
        print("Belum ada sesi tersimpan. Jalankan: pddikti login")
        return 1
    print("File   :", store.path)
    print("Cookie :", session.cookie_name + "=" + session.cookie_value[:12] + "...")
    print("Expiry :", _fmt_expiry(session), "| max_requests:", session.max_requests)
    print("Used   :", session.requests_used, "| Expired:", session.is_expired())
    return 0


def cmd_get(args) -> int:
    with Client(session_file=args.session_file, cf_clearance=args.cf_clearance) as client:
        _print_json(client.get(args.path))
    return 0


def cmd_search(args) -> int:
    with Client(session_file=args.session_file, cf_clearance=args.cf_clearance) as client:
        method = {
            "all": client.search_all,
            "mhs": client.search_mahasiswa,
            "dosen": client.search_dosen,
            "pt": client.search_pt,
            "prodi": client.search_prodi,
        }[args.kind]
        _print_json(method(args.keyword))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pddikti", description="PDDIKTI API client")
    parser.add_argument(
        "--session-file",
        default=None,
        help="path cache sesi (default ~/.cache/pddikti_session.json)",
    )
    parser.add_argument("--cf-clearance", default=None, help="opsional: nilai cookie cf_clearance")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("login", help="buat/segarkan sesi (menyelesaikan Turnstile)")
    p.add_argument("--keyword", default="budi")
    p.add_argument("--headless", action="store_true")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("info", help="lihat sesi tersimpan")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("get", help="GET path/URL apa pun")
    p.add_argument("path", help="mis. /api/pt/count")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("search", help="pencarian")
    p.add_argument("kind", choices=["all", "mhs", "dosen", "pt", "prodi"])
    p.add_argument("keyword")
    p.set_defaults(func=cmd_search)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PDDIKTIError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
