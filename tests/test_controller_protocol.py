"""IPC contract tests; no simulated agent execution or policy scores."""
from __future__ import annotations

from copy import deepcopy
from io import BytesIO
import unittest

from controllers.protocol import (
    MAX_FRAME, VERSION, binding, decode_frame, feature_digest, frame, read_frame,
    request, response, write_frame, startup_message, startup_response, SLAI_REVISION,
)


def example(mode="full"):
    features = {"relay_count": 6, "facts": [["grid", "discrepancy"], ["relay-0", "at_cap"]],
                "available_intents": ["investigate", "maintain", "hold"]}
    req = request({"protocol": VERSION, "op": "decide", "request_id": "a" * 32,
                   "observation_token": "b" * 64, "feature_digest": feature_digest(features),
                   "features": features, "mode": mode})
    calls = [{"agent": "reasoning", "operation": "forward_chaining", "elapsed_us": 10}]
    if mode == "full":
        calls.append({"agent": "planning", "operation": "decompose_task", "elapsed_us": 20})
    reply = {**binding(req), "status": "ok", "result": {
        "intent": "investigate", "targets": [0], "conclusions": ["investigate"],
        "agents": [c["agent"] for c in calls], "calls": calls}}
    return req, reply


class ProtocolTests(unittest.TestCase):
    def test_startup_binding_and_explicit_failures(self):
        for mode in ("reasoning", "full"):
            ready = startup_message(SLAI_REVISION, mode)
            self.assertEqual(startup_response(ready, SLAI_REVISION, mode), ready)
            for error in ("dependency_missing", "initialization_failed"):
                failure = startup_message(SLAI_REVISION, mode, error=error)
                self.assertEqual(startup_response(failure, SLAI_REVISION, mode), failure)
            for bad in ({**ready, "revision": "stale"}, {**ready, "mode": "invalid"},
                        {**ready, "agents": []}, {**ready, "extra": True},
                        {"status": "error", "error": "dependency_missing"},
                        {**ready, "status": "error", "error": "unknown"}):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    startup_response(bad, SLAI_REVISION, mode)

    def test_startup_diagnostic_binding(self):
        diagnostic = {"component": "reasoning", "exception": "ModuleNotFoundError",
                      "missing_module": "pgmpy"}
        failure = startup_message(SLAI_REVISION, "full", error="dependency_missing",
                                  diagnostic=diagnostic)
        self.assertEqual(startup_response(failure, SLAI_REVISION, "full"), failure)
        with self.assertRaises(ValueError):
            startup_response({**failure, "diagnostic": {**diagnostic, "missing_module": "/private"}}, SLAI_REVISION, "full")
        with self.assertRaises(ValueError):
            startup_message(SLAI_REVISION, "full", diagnostic=diagnostic)

    def test_local_runtime_identity_binding(self):
        for prefix in ("local:", "local-v2:"):
            identity = prefix + "a" * 40 + ":" + "b" * 64
            ready = startup_message(identity, "full")
            self.assertEqual(startup_response(ready, identity, "full"), ready)
            with self.assertRaises(ValueError):
                startup_response(ready, SLAI_REVISION, "full")
        for invalid in ("a" * 40, "local:invalid", identity + "extra", None):
            with self.assertRaises(ValueError):
                startup_message(invalid, "full")

    def test_write_frame_short_write_and_flush(self):
        class ShortWriter(BytesIO):
            flushed = False
            def write(self, data):
                return super().write(data[:7])
            def flush(self):
                self.flushed = True
                super().flush()
        req, _ = example()
        stream = ShortWriter()
        write_frame(stream, req)
        self.assertEqual(stream.getvalue(), frame(req))
        self.assertTrue(stream.flushed)
        class StalledWriter(BytesIO):
            def write(self, data):
                return 0
        with self.assertRaises(OSError):
            write_frame(StalledWriter(), req)

    def test_roundtrip_and_both_modes(self):
        for mode in ("reasoning", "full"):
            with self.subTest(mode=mode):
                req, reply = example(mode)
                self.assertEqual(request(read_frame(BytesIO(frame(req)))), req)
                self.assertEqual(response(decode_frame(frame(reply)), req), reply)

    def test_invalid_framing_and_json(self):
        for raw in (b"", b"{}", b"{}\n{}\n", b"{\"a\":1,\"a\":2}\n", b"{\"a\":1.0}\n",
                    b"{\"a\":NaN}\n", b"{\"a\":9007199254740992}\n", b"\xff\n", b"x" * MAX_FRAME + b"\n"):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                decode_frame(raw)

    def test_request_binding_and_no_private_fields(self):
        req, _ = example()
        for patch in ({"scenario": {}}, {"protocol": "pp-controller-1"}, {"request_id": "a" * 31},
                      {"feature_digest": "0" * 64}, {"observation_token": "Z" * 64}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                request({**req, **patch})
        for patch in ({"relay_count": True}, {"facts": [["relay-6", "at_cap"]]},
                      {"facts": [["relay-0", "compromised"]]}, {"facts": [["grid", "discrepancy"]] * 2},
                      {"available_intents": ["hold", "maintain"]}, {"hidden_events": []}):
            features = {**req["features"], **patch}
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                request({**req, "features": features, "feature_digest": feature_digest(features)})

    def test_stale_responses_rejected(self):
        req, reply = example()
        for field in ("request_id", "observation_token", "feature_digest", "mode", "protocol"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                response({**reply, field: "stale"}, req)

    def test_strict_result_and_agent_evidence(self):
        req, reply = example()
        for patch in ({"targets": [True]}, {"targets": [6]}, {"targets": [0, 0]},
                      {"conclusions": ["hidden"]}, {"intent": "maintain"}, {"intent": "hold"},
                      {"agents": ["reasoning"]}, {"calls": []}, {"actions": []}):
            bad = deepcopy(reply)
            bad["result"].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                response(bad, req)
        for patch in ({"agent": "planning"}, {"operation": "invented"}, {"elapsed_us": True},
                      {"elapsed_us": -1}, {"elapsed_us": 600_000_001}, {"extra": 1}):
            bad = deepcopy(reply)
            bad["result"]["calls"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                response(bad, req)

    def test_hold_and_explicit_error(self):
        req, reply = example()
        reply["result"].update(intent="hold", conclusions=["recover"], targets=[])
        self.assertEqual(response(reply, req), reply)
        error = {**binding(req), "status": "error", "error": "planning_failed"}
        self.assertEqual(response(error, req), error)
        with self.assertRaises(ValueError):
            response({**error, "result": reply["result"]}, req)


if __name__ == "__main__":
    unittest.main()
