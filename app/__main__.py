"""Start the real local API, or check its required environment and storage."""
from __future__ import annotations

import argparse
from pathlib import Path
import secrets
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Parallax Protocol authoritative local API")
    parser.add_argument("--config", type=Path, help="Explicit scenario YAML path")
    parser.add_argument("--data-dir", type=Path, help="Private application data directory")
    parser.add_argument("--port", type=int, default=0, help="Loopback port (0 selects a free port)")
    parser.add_argument("--max-matches", type=int, default=128, help="Maximum stored missions")
    parser.add_argument("--no-browser", action="store_true", help="Print access link without opening a browser")
    parser.add_argument("--slai-checkout", type=Path, help="Optional reviewed SLAI worker checkout (defaults to native parent)")
    parser.add_argument("--slai-python", type=Path, help="Python interpreter in the actual SLAI environment")
    parser.add_argument("--check", action="store_true", help="Validate configuration and open/check the mission database, then exit")
    args = parser.parse_args(argv)
    if (args.slai_checkout is None) != (args.slai_python is None):
        parser.error("--slai-checkout and --slai-python must be supplied together")
    if not 0 <= args.port <= 65535 or not 1 <= args.max_matches <= 10000:
        parser.error("port must be 0–65535 and max-matches must be 1–10000")
    from utils.slai_runtime import configure_runtime
    args.slai_checkout, args.slai_python = configure_runtime(args.slai_checkout, args.slai_python)
    try:
        from applications.tools.errors import AppError, classify_oserror
        from applications.tools.server import serve
        from applications.tools.storage import default_data_dir
        from logs.logger import get_logger
        from .runtime import ParallaxApplication, SLUG, TITLE
        from .server import ParallaxServer
    except ImportError as exc:
        # There is intentionally no substitute configuration parser or engine.
        print("Parallax requires an importable compatible SLAI checkout and its dependencies.",
              file=sys.stderr)
        print(f"Missing/incompatible import: {exc.name or type(exc).__name__}", file=sys.stderr)
        return 2
    logger = get_logger("Parallax Launcher")
    data_dir = args.data_dir if args.data_dir is not None else default_data_dir(SLUG, TITLE)
    try:
        with ParallaxApplication(data_dir=data_dir, config_path=args.config,
                                 max_matches=args.max_matches, slai_python=args.slai_python,
                                 slai_checkout=args.slai_checkout) as app:
            if args.check:
                health = app.health()
                checked = app.check_storage()
                competitive = app.competition_audit()
                print(f"Verified competitions={competitive['competitions']}; receipts={competitive['competition_receipts']}")
                print(f"Configuration: {health['scenario_count']} validated scenario(s); "
                      f"rules={health['rules_version']}; database integrity=ok; "
                      f"verified missions={checked['missions']}; receipts={checked['receipts']}")
                if health["legacy_saves_present"]:
                    print("Older pp-core-1 saves detected; preserved separately. Use the matching legacy engine to open them.")
                return 0
            server = ParallaxServer(app, token=secrets.token_urlsafe(32), port=args.port)
            try:
                return serve(server, title=TITLE, version=app.health()["rules_version"],
                             url=server.launch_url, open_browser=not args.no_browser,
                             notes=("Local operator API only; the legacy browser game is not connected.",))
            finally:
                # The shared serve() normally closes the listener itself.
                # Also close if setup/banner/signal handling fails before its loop.
                server.server_close()
    except AppError as exc:
        logger.error("Parallax startup failed | code=%s | cause=%s", exc.code,
                     type(exc.__cause__).__name__ if exc.__cause__ else type(exc).__name__)
        print(exc.message, file=sys.stderr)
        if exc.hint:
            print(exc.hint, file=sys.stderr)
        return 1
    except OSError as exc:
        error = classify_oserror(exc, "start Parallax")
        logger.error("Parallax startup I/O failed | code=%s", error.code)
        print(error.message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
