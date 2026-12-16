"""Foundation contracts; requires a compatible, importable SLAI checkout."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from applications.tools.errors import AppError, BadRequest
from src.utils.configuration import DuplicateConfigKeyError

from utils import config_loader
from utils.model_loader import ModelRegistry
from utils.pp_errors import (
    CanonicalEncodingError, InvalidActionError, ModelCompatibilityError,
    ModelIntegrityError, ModelManifestError, ModelNotFoundError, PPError,
    StateInvariantError,
)
from utils.pp_helpers import (
    MAX_CANONICAL_DEPTH, MAX_SAFE_INTEGER, canonical_edge, canonical_json_bytes, canonical_sha256,
    clamp_int, decode_canonical_object, decode_json, floor_div, round_half_up,
)


class ErrorTests(unittest.TestCase):
    def test_shared_contract(self):
        exc = InvalidActionError("Invalid action.")
        self.assertIsInstance(exc, AppError)
        self.assertIsInstance(exc, BadRequest)
        self.assertIsInstance(exc, PPError)
        self.assertEqual(exc.status, 400)
        self.assertEqual(exc.to_dict()["code"], "pp_action_invalid")


class HelperTests(unittest.TestCase):
    def test_integer_contract(self):
        self.assertEqual(clamp_int(12, 0, 10), 10)
        self.assertEqual(floor_div(7, 2), 3)
        self.assertEqual(round_half_up(5, 2), 3)
        self.assertEqual(round_half_up(4, 3), 1)
        self.assertEqual(round_half_up(MAX_SAFE_INTEGER, 2), 4503599627370496)
        for args in [(True, 1), (-1, 2), (1, 0)]:
            with self.subTest(args=args), self.assertRaises(StateInvariantError):
                round_half_up(*args)
        with self.assertRaises(StateInvariantError):
            clamp_int(1, 2, 0)

    def test_edge_identity(self):
        self.assertEqual(canonical_edge("B", "A"), ("A", "B"))
        with self.assertRaises(StateInvariantError):
            canonical_edge("A", "A")

    def test_canonical_identity(self):
        left = {"b": [2, 1], "a": "é"}
        right = {"a": "é", "b": [2, 1]}
        self.assertEqual(canonical_json_bytes(left), '{"a":"é","b":[2,1]}'.encode())
        self.assertEqual(canonical_sha256(left), canonical_sha256(right))
        self.assertNotEqual(canonical_sha256(left), canonical_sha256({"b": [1, 2], "a": "é"}))
        for bad in (1.0, MAX_SAFE_INTEGER + 1, {1: "x"}, {"a": (1, 2)}, "\ud800"):
            with self.subTest(bad=repr(bad)), self.assertRaises(CanonicalEncodingError):
                canonical_json_bytes(bad)

    def test_strict_json(self):
        self.assertEqual(decode_json(b'{"p":0.5}'), {"p": 0.5})
        for raw in (b'{"x":1,"x":2}', b'NaN', b'1e999', b'Infinity'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_json(raw)


    def test_json_unicode_and_nesting_boundaries(self):
        for raw in (br'{"value":"\ud800"}', br'{"\udfff":0}',
                    br'{"value":["\ud800"]}', b'{"x":"\xff"}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_json(raw)
        self.assertEqual(decode_json(br'{"x":"\ud83d\ude80"}'), {"x": "\U0001f680"})
        self.assertEqual(decode_json(b'{"x":0.5}'), {"x": 0.5})
        self.assertEqual(decode_json(b'{"x":9007199254740992}'), {"x": MAX_SAFE_INTEGER + 1})
        for raw in (b'{"x":0.5}', b'{"x":9007199254740992}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_canonical_object(raw, max_bytes=1024)
        boundary = b"[" * MAX_CANONICAL_DEPTH + b"0" + b"]" * MAX_CANONICAL_DEPTH
        self.assertIsInstance(decode_json(boundary), list)
        with self.assertRaises(ValueError):
            decode_json(b"[" + boundary + b"]")
        with self.assertRaises(ValueError):
            decode_json(b"[" * 2000 + b"0" + b"]" * 2000)


class ConfigTests(unittest.TestCase):
    def tearDown(self):
        config_loader.clear_config_cache()

    def test_default_path(self):
        self.assertEqual(
            config_loader.resolve_config_path(),
            Path(__file__).resolve().parents[1] / "configs" / "parallax_config.yaml",
        )

    def test_binding_and_defensive_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("network:\n  values: [1, 2]\n", encoding="utf-8")
            config = config_loader.load_global_config(path)
            config["network"]["values"].append(3)
            self.assertEqual(config_loader.get_config_section("network", config_path=path), {"values": [1, 2]})
            section = config_loader.get_config_section("network", config_path=path)
            section["values"].append(4)
            self.assertEqual(config_loader.load_global_config(path)["network"]["values"], [1, 2])
            self.assertEqual(config_loader.get_config_cache_info()["config_path"], str(path.resolve()))
            path.write_text("network:\n  values: [9]\n", encoding="utf-8")
            self.assertEqual(config_loader.reload_config(path)["network"]["values"], [9])
            self.assertEqual(config_loader.get_config_section("absent", {}, default={"x": 1}), {"x": 1})
            config_loader.clear_config_cache()
            self.assertFalse(config_loader.get_config_cache_info()["has_data"])

    def test_missing_and_duplicate_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.yaml"
            with self.assertRaises(FileNotFoundError):
                config_loader.load_global_config(path)
            path.write_text("a: 1\na: 2\n", encoding="utf-8")
            with self.assertRaises(DuplicateConfigKeyError):
                config_loader.load_global_config(path, force_reload=True)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.manifest = self.root / "manifest.json"
        self.artifact = self.root / "policy.json"
        self.raw = b'{"weights":[0.5,1]}'
        self.artifact.write_bytes(self.raw)
        self.spec = {
            "id": "policy", "version": "1.0", "format": "json",
            "path": "policy.json", "sha256": hashlib.sha256(self.raw).hexdigest(),
            "size_bytes": len(self.raw), "contract": "pp-test-v1",
        }

    def write_manifest(self, entries):
        self.manifest.write_text(json.dumps({"schema_version": 1, "models": entries}), encoding="utf-8")

    def test_shipped_manifest_is_valid_empty_inventory(self):
        registry = ModelRegistry()
        self.assertEqual(registry.list_models(), ())
        with self.assertRaises(ModelNotFoundError):
            registry.get("unregistered-policy", "1")

    def test_exact_verified_bytes_and_frozen_manifest(self):
        self.write_manifest([self.spec])
        registry = ModelRegistry(self.manifest)
        self.assertEqual(len(registry.list_models()), 1)
        self.write_manifest([])
        loaded = registry.load("policy", "1.0", expected_contract="pp-test-v1")
        self.assertEqual(loaded.data, self.raw)
        self.assertEqual(loaded.json_data(), {"weights": [0.5, 1]})
        with self.assertRaises(ModelNotFoundError):
            ModelRegistry(self.manifest).get("policy", "1.0")
        with self.assertRaises(ModelCompatibilityError):
            registry.load("policy", "1.0", expected_contract="wrong")
        with self.assertRaises(ModelNotFoundError):
            registry.get("policy", "latest")

    def test_tampering(self):
        self.write_manifest([self.spec])
        registry = ModelRegistry(self.manifest)
        self.artifact.write_bytes(self.raw.replace(b"0.5", b"0.7"))
        with self.assertRaises(ModelIntegrityError):
            registry.load("policy", "1.0", expected_contract="pp-test-v1")
        self.artifact.write_bytes(self.raw + b" ")
        with self.assertRaises(ModelIntegrityError):
            registry.load("policy", "1.0", expected_contract="pp-test-v1")

    def test_manifest_validation(self):
        for entries in (
            [self.spec, self.spec],
            [{**self.spec, "path": "../policy.json"}],
            [{**self.spec, "path": "C:/policy.json"}],
            [{**self.spec, "format": "pickle"}],
            [{**self.spec, "size_bytes": True}],
        ):
            self.write_manifest(entries)
            with self.subTest(entries=entries), self.assertRaises(ModelManifestError):
                ModelRegistry(self.manifest)
        self.manifest.write_bytes(b'{"schema_version":1,"schema_version":1,"models":[]}')
        with self.assertRaises(ModelManifestError):
            ModelRegistry(self.manifest)
        self.write_manifest([self.spec])
        with self.assertRaises(ModelManifestError):
            ModelRegistry(self.manifest, max_model_bytes=1)

    def test_missing_empty_and_invalid_json_artifact(self):
        with self.assertRaises(ModelManifestError):
            ModelRegistry(self.manifest)
        self.manifest.write_bytes(b"")
        with self.assertRaises(ModelManifestError):
            ModelRegistry(self.manifest)
        self.write_manifest([])
        self.assertEqual(ModelRegistry(self.manifest).list_models(), ())
        for raw in (b"[]", b'{"a":1,"a":2}', b'{"a":1e999}', br'{"a":"\ud800"}',
                    b'{"a":' + b"[" * MAX_CANONICAL_DEPTH + b"0" + b"]" * MAX_CANONICAL_DEPTH + b"}"):
            self.artifact.write_bytes(raw)
            spec = {**self.spec, "sha256": hashlib.sha256(raw).hexdigest(),
                    "size_bytes": len(raw)}
            self.write_manifest([spec])
            loaded = ModelRegistry(self.manifest).load(
                "policy", "1.0", expected_contract="pp-test-v1"
            )
            with self.subTest(raw=raw), self.assertRaises(ModelIntegrityError):
                loaded.json_data()

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "policy.json"
            external.write_bytes(self.raw)
            self.artifact.unlink()
            try:
                self.artifact.symlink_to(external)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks unavailable")
            self.write_manifest([self.spec])
            with self.assertRaises(ModelIntegrityError):
                ModelRegistry(self.manifest).load("policy", "1.0", expected_contract="pp-test-v1")


if __name__ == "__main__":
    unittest.main()
