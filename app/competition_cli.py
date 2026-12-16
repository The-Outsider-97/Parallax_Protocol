"""Run or resume autonomous Parallel Operations through the durable host."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from utils.slai_runtime import configure_runtime


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--slai-checkout", type=Path, help="Optional reviewed worker checkout")
    parser.add_argument("--slai-python", type=Path, help="Optional worker interpreter")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--scenario", default="kappa-02")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--mode", choices=("NvS", "SvS"))
    selection.add_argument("--match-id", help="Resume a saved autonomous competition")
    args = parser.parse_args(argv)
    try:
        args.slai_checkout, args.slai_python = configure_runtime(args.slai_checkout, args.slai_python)
    except ValueError as exc:
        parser.error(str(exc))
    if args.slai_checkout is None:
        parser.error("Use a native SLAI installation or supply both worker paths.")
    from applications.tools.validation import new_id
    from app.runtime import ParallaxApplication
    from applications.tools.errors import AppError
    try:
        with ParallaxApplication(data_dir=args.data_dir, config_path=args.config,
                                 slai_checkout=args.slai_checkout, slai_python=args.slai_python) as app:
            mid = args.match_id
            if mid is None:
                mid = app.competition_create(new_id(), args.mode, args.scenario)["match_id"]
            print("Competition ID: " + mid, file=sys.stderr, flush=True)
            view = app.competition_view(mid)
            if view["mode"] not in ("NvS", "SvS"):
                parser.error("Headless runner cannot submit a human player's actions.")
            while view["status"] == "active":
                app.competition_step(mid, new_id(), view["revision"], None, None)
                view = app.competition_view(mid)
                print("Resolved revision " + str(view["revision"]), file=sys.stderr, flush=True)
            print(json.dumps(view, ensure_ascii=False, indent=2))
            return 0 if view["status"] == "terminal" else 2
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
