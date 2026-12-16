"""Explicit positive acceptance with genuine SLAI Reasoning and Planning."""
import argparse
from pathlib import Path
import tempfile

from applications.tools.validation import new_id
from app.runtime import ParallaxApplication
from controllers.npc import investigative
from core.observation import observe
from core.rules import compare_missions
from core.state import to_primitive
from services.replay import restore_replay
from services.competition import MODES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slai-checkout", type=Path, required=True)
    parser.add_argument("--slai-python", type=Path, required=True)
    parser.add_argument("--mode", action="append", choices=("PvS", "NvS", "SvS"))
    parser.add_argument("--scenario", default="kappa-01")
    args = parser.parse_args()
    for mode in args.mode or ("PvS", "NvS", "SvS"):
        with tempfile.TemporaryDirectory() as root:
            with ParallaxApplication(data_dir=Path(root), slai_checkout=args.slai_checkout,
                                     slai_python=args.slai_python) as app:
                mid = app.competition_create(new_id(), mode, args.scenario)["match_id"]
                while (view := app.competition_view(mid))["status"] == "active":
                    assert view["result"] is None
                    pair = app._competitions.pair(mid)
                    human = view["human"]
                    if human and pair.left.phase == "planning":
                        token, batch = human["observation_token"], to_primitive(investigative(observe(pair.left)))
                    else:
                        token, batch = None, None
                    app.competition_step(mid, new_id(), view["revision"], token, batch)
                assert view["status"] == "terminal"
                result = view["result"]
                left = restore_replay(app.competition_replay(mid, "left"))
                right = restore_replay(app.competition_replay(mid, "right"))
                assert result["winner"] == {1:"left", -1:"right", 0:"tie"}[compare_missions(left, right)]
                expected = sum(s.last_completed for kind, s in zip(MODES[mode], (left, right)) if kind == "S")
                assert expected > 0 and len(result["agent_evidence"]) == expected
                assert all([c["agent"] for c in e["calls"]] == ["reasoning", "planning"]
                           for e in result["agent_evidence"])
                assert app.competition_audit()["competitions"] == 1
                print(f"{mode}: {result['winner']}; {expected} real SLAI decisions; both replays verified", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
