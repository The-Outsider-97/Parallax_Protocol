"""SLAI subprocess entry point; no import of the engine, config or game state.

Use the native SLAI parent or an explicit reviewed checkout; agents may write runtime artifacts there.
Only framed public features enter stdin. Agent stdout (including native writes)
is redirected to stderr before imports; the protocol has its own output handle.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import traceback


def main() -> int:
    if len(sys.argv) != 3:
        return 2
    # Isolated Python omits the script directory; load only the staged helper.
    stage = str(Path(__file__).resolve().parents[1])
    sys.path.insert(0, stage)
    from controllers.worker_io import protocol_output

    with protocol_output() as output:
        # -I ignores ambient Python paths. The selected SLAI root takes
        # precedence over Parallax's legacy browser src namespace.
        root = Path(sys.argv[1]).resolve(strict=True)
        sys.path.insert(0, str(root))
        from controllers.protocol import (
            valid_runtime_identity, AGENT_OPERATIONS, INTENTS, write_frame, read_frame, request, binding,
            startup_message,
        )
        mode = os.environ.get("PARALLAX_WORKER_MODE", "")
        revision = sys.argv[2]
        if mode not in ("reasoning", "full") or not valid_runtime_identity(revision):
            return 2
        from controllers.startup_diagnostics import startup_failure
        component = "agent_hub"
        hub = None
        try:
            from applications.tools.agents import AgentHub, AgentSpec
            specs = (
                AgentSpec("reasoning", "Reasoning Agent", "reasoning_agent", "ReasoningAgent", "Public evidence inference"),
                AgentSpec("planning", "Planning Agent", "planning_agent", "PlanningAgent", "Feasible strategic intent decomposition"),
            )
            hub = AgentHub(specs)
            if mode == "full":
                component = "planning_setup"
                from src.agents.planning.utils import config_loader as planning_loader
                from controllers.planning_runtime import configure_planning_runtime
                configure_planning_runtime(planning_loader, Path(stage) / "planning-state")
            component = "reasoning"
            reasoner = hub.require("reasoning")
            component = "planning"
            planner = hub.require("planning") if mode == "full" else None
            component = "reasoning_setup"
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
                    if has(rid, "degrading") and any(has(rid, p) for p in
                            ("rising", "disclosed_shock", "damaged", "loaded", "coupled_risk")):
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
            goal = None
            if planner is not None:
                component = "planning_setup"
                from src.agents.planning.planning_types import Task, TaskType
                methods = []
                for intent in INTENTS:
                    name = "pp_" + intent + "_select"
                    # Competing HTN methods select an intent only when public
                    # evidence and at least one legal candidate support it.
                    primitive = Task(name, TaskType.PRIMITIVE, id=name, duration=1.0,
                                     preconditions=[lambda s, i=intent: s.get(i) is True],
                                     effects=[])
                    methods.append([primitive])
                goal = Task("pp_turn", TaskType.ABSTRACT, id="pp_turn",
                            methods=methods, duration=1.0)
                planner.register_task(goal)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            # AgentHub retains the real constructor/import failure as a reason.
            # Do not call hub.reason() for a component that was not being loaded.
            reason = hub.reason(component) if hub is not None and component in ("reasoning", "planning") else None
            if reason:
                print(f"Parallax startup: {component}: {reason}", file=sys.stderr, flush=True)
            error, diagnostic = startup_failure(exc, component, reason)
            write_frame(output, startup_message(revision, mode, error=error, diagnostic=diagnostic))
            return 1
        write_frame(output, startup_message(revision, mode))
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
                if not priority:
                    priority = ["hold"]
                if planner is not None:
                    stage = "planning"
                    with hub.timed("Planning Agent", "decompose_task", req["request_id"]):
                        supported = available.intersection(conclusions)
                        # No inferred feasible intent: explicit hold is the
                        # domain plan, not an agent failure or NPC substitution.
                        if not supported:
                            supported = {"hold"}
                        facts = {i: i in supported for i in INTENTS}
                        planner.world_state = dict(facts)
                        planner.memo_table.clear()
                        plan = planner.decompose_task(goal.copy(), dict(facts))
                        names = {f"pp_{i}_select": i for i in supported}
                        if not plan or len(plan) != 1 or plan[0].name not in names:
                            raise RuntimeError("No feasible intent decomposition")
                        intent = names[plan[0].name]
                else:
                    intent = priority[0]
                agents = ["reasoning", "planning"] if planner is not None else ["reasoning"]
                labels = {"Reasoning Agent": "reasoning", "Planning Agent": "planning"}
                calls = []
                for item in hub.calls:
                    if item.get("request_id") != req["request_id"]:
                        continue
                    agent = labels.get(item.get("agent"))
                    if agent not in agents or item.get("ok") is not True or item.get("operation") != AGENT_OPERATIONS[agent]:
                        raise RuntimeError("Missing or failed AgentHub call evidence")
                    calls.append({"agent": agent, "operation": item["operation"],
                                  "elapsed_us": round(item["ms"] * 1000)})
                if [c["agent"] for c in calls] != agents:
                    raise RuntimeError("Incomplete AgentHub call evidence")
                result = {"intent": intent, "targets": targets, "agents": agents,
                          "conclusions": conclusions, "calls": calls}
                write_frame(output, {**binding(req), "status": "ok", "result": result})
            except Exception:
                traceback.print_exc(file=sys.stderr)
                write_frame(output, {**binding(req), "status": "error", "error": stage + "_failed"})
                # Failed state is not reused or silently reset.
                return 1


if __name__ == "__main__":
    raise SystemExit(main())
