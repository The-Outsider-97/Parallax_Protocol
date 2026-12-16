"""SLAI subprocess entry point; no import of the engine, config or game state.

Use a dedicated SLAI checkout: agents may write runtime artifacts there.
Only framed public features enter stdin. Agent stdout (including native writes)
is redirected to stderr before imports; the protocol has its own output handle.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import traceback


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    sys.stdout.flush()
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0) as output:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        # -I ignores ambient Python paths. The selected SLAI root takes
        # precedence over Parallax's legacy browser src namespace.
        root = Path(sys.argv[1]).resolve(strict=True)
        sys.path[:0] = [str(root), str(Path(__file__).resolve().parents[1])]
        from controllers.protocol import (
            VERSION, SLAI_REVISION, INTENTS, frame, read_frame, request, binding,
        )
        from applications.tools.agents import AgentHub, AgentSpec
        from src.agents.planning.planning_types import Task, TaskType

        specs = (
            AgentSpec("reasoning", "Reasoning Agent", "reasoning_agent", "ReasoningAgent", "Public evidence inference"),
            AgentSpec("planning", "Planning Agent", "planning_agent", "PlanningAgent", "Feasible strategic intent decomposition"),
        )
        hub = AgentHub(specs)
        mode = os.environ.get("PARALLAX_WORKER_MODE", "")
        if mode not in ("reasoning", "full"):
            return 2
        try:
            reasoner = hub.require("reasoning")
            planner = hub.require("planning") if mode == "full" else None
            reasoner.rule_engine.auto_weight_adjustment = False
            reasoner.rule_engine.exploration_rate = 0.0

            # These are application-domain implications, not game rules or
            # claims about hidden state. Every consequence is produced by SLAI.
            def inference(known):
                out = {}
                def has(subject, predicate):
                    return (subject, predicate, "yes") in known
                def emit(subject, predicate):
                    out[(subject, predicate, "yes")] = 1.0
                relays = sorted({s for s, p, o in known if s.startswith("relay-")})
                for rid in relays:
                    if has(rid, "unverified") and has("grid", "discrepancy") and has(rid, "at_cap"):
                        emit(rid, "suspect")
                    if has(rid, "degrading") and (has(rid, "rising") or has(rid, "disclosed_shock")):
                        emit(rid, "pressure")
                if any(has(rid, "suspect") for rid in relays):
                    emit("grid", "investigate")
                if any(has(rid, "pressure") for rid in relays) or has("grid", "shortfall"):
                    emit("grid", "contain")
                if has("grid", "offline"):
                    emit("grid", "recover")
                if has("grid", "hostile") or has("grid", "scarce"):
                    emit("grid", "support")
                if any(has(rid, "degrading") for rid in relays):
                    emit("grid", "maintain")
                return out
            reasoner.add_rule(inference, "parallax_public_evidence", 1.0)
            tasks = {}
            if planner is not None:
                for intent in INTENTS:
                    name = "pp_" + intent
                    # HTN decomposition is advisory, never task execution.
                    # The precondition is supplied by the actual game validator.
                    primitive = Task(name + "_select", TaskType.PRIMITIVE,
                                     id=name + "_select", duration=1.0,
                                     preconditions=[lambda s, i=intent: s.get(i) is True],
                                     effects=[])
                    task = Task(name, TaskType.ABSTRACT, id=name,
                                methods=[[primitive]], duration=1.0)
                    planner.register_task(task)
                    tasks[intent] = task
        except Exception:
            traceback.print_exc(file=sys.stderr)
            output.write(frame({"protocol": VERSION, "status": "error", "error": "dependency_missing"}))
            return 1
        output.write(frame({"protocol": VERSION, "status": "ready", "revision": SLAI_REVISION,
                            "mode": mode, "agents": ["reasoning", "planning"] if planner else ["reasoning"]}))
        while True:
            try:
                raw = read_frame(sys.stdin.buffer)
            except ValueError:
                # EOF or malformed framing cannot safely be resynchronized.
                return 0
            try:
                req = request(raw)
                if req["mode"] != mode:
                    raise ValueError("Wrong worker mode.")
            except ValueError:
                return 2
            stage = "reasoning"
            try:
                data = req["features"]
                with hub.timed("Reasoning Agent", "forward_chaining", req["request_id"]):
                    reasoner.load_knowledge({})
                    for subject, predicate in data["facts"]:
                        if not reasoner.add_fact((subject, predicate, "yes"), 1.0, publish=False):
                            raise RuntimeError("Fact rejected")
                    report = reasoner.forward_chaining_report(max_iterations=4)
                    if report.conflicts:
                        raise RuntimeError("Conflicting reasoning facts")
                    added = {tuple(f) for f in report.added}
                    conclusions = sorted({p for s, p, o in added if s == "grid" and o == "yes" and p in INTENTS})
                    targets = sorted({int(s.split("-")[1]) for s, p, o in added
                                      if s.startswith("relay-") and p in ("suspect", "pressure") and o == "yes"})
                available = set(data["available_intents"])
                # Stable application preference, informed by real conclusions.
                priority = [i for i in INTENTS if i in conclusions and i in available]
                priority.extend(i for i in INTENTS if i in available and i not in priority)
                if not conclusions:
                    priority = ["hold"] + [i for i in priority if i != "hold"]
                if planner is not None:
                    stage = "planning"
                    with hub.timed("Planning Agent", "decompose_task", req["request_id"]):
                        facts = {i: i in available for i in INTENTS}
                        planner.world_state = dict(facts)
                        planner.memo_table.clear()
                        intent = None
                        for i in priority:
                            plan = planner.decompose_task(tasks[i].copy(), dict(facts))
                            if plan and [t.name for t in plan] == ["pp_" + i + "_select"]:
                                intent = i
                                break
                        if intent is None:
                            raise RuntimeError("No feasible intent decomposition")
                else:
                    intent = priority[0]
                result = {"intent": intent, "targets": targets,
                          "agents": ["reasoning", "planning"] if planner else ["reasoning"],
                          "conclusions": conclusions}
                output.write(frame({**binding(req), "status": "ok", "result": result}))
            except Exception:
                traceback.print_exc(file=sys.stderr)
                output.write(frame({**binding(req), "status": "error", "error": stage + "_failed"}))
                # Failed state is not reused or silently reset.
                return 1


if __name__ == "__main__":
    raise SystemExit(main())
