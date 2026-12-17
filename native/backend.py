"""Compatibility backend for the v1.0.0-dev.1 Windows host."""

import sys

from app import parse_args, run_app, start_server, StoreManager


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(sys.argv[1:])
    store = StoreManager.from_args(args.db, args.demo)
    server, url = start_server(store, args.port)
    print(f"TTM_URL={url}", flush=True)
    return run_app(server, url, no_window=True, browser=False)


if __name__ == "__main__":
    raise SystemExit(main())