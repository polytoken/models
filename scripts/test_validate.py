"""Tests for the rules `validate.py` applies beyond the JSON Schema.

Run with `python3 -m unittest discover -s scripts -p "test_*.py"` from the
root of this repository.
"""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("validate", ROOT / "scripts" / "validate.py")
validate = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(validate)


class RefuseForbiddenTest(unittest.TestCase):
    def errors(self, value: object) -> list[str]:
        report = validate.Report()
        validate.refuse_forbidden(value, report, "document")
        return report.errors

    def test_a_forbidden_key_inside_a_request_option_is_refused(self):
        for option, key in [
            ({"key": "service_tier", "accepted_values": ["a"], "token": "x"}, "token"),
            (
                {
                    "key": "service_tier",
                    "value_aliases": [{"alias": "fast", "canonical": "priority", "password": "x"}],
                },
                "password",
            ),
            ({"key": "service_tier", "values": [{"headers": {"x-api-key": "y"}}]}, "headers"),
            ({"key": "service_tier", "extra": {"prompt": "you are"}}, "prompt"),
        ]:
            with self.subTest(option=option):
                self.assertEqual(
                    self.errors({"request_options": [option]}),
                    [f"document: no provider document carries a {key!r} field"],
                )

    def test_the_key_that_names_an_option_is_allowed(self):
        option = {
            "key": "service_tier",
            "accepted_values": ["priority"],
            "value_aliases": [{"alias": "fast", "canonical": "priority"}],
        }
        self.assertEqual(self.errors({"request_options": [option]}), [])

    def test_request_options_that_is_not_a_list_follows_the_document_rules(self):
        self.assertEqual(
            self.errors({"request_options": {"token": "x"}}),
            ["document: no provider document carries a 'token' field"],
        )
        self.assertEqual(self.errors({"request_options": ["token", 3]}), [])


class SchemaErrorTest(unittest.TestCase):
    def errors(self, pointer: tuple, value: object) -> list[str]:
        document = json.loads((ROOT / "examples" / "litellm.json").read_text())
        target = document
        for part in pointer[:-1]:
            target = target[part]
        target[pointer[-1]] = value
        schema = json.loads((ROOT / "schemas" / "provider-v1.schema.json").read_text())
        report = validate.Report()
        validate.check_schema(
            validate.Draft202012Validator(schema), document, report, "v1/providers/example.json"
        )
        return report.errors

    def test_an_unknown_model_value_names_the_model_field(self):
        errors = self.errors(("model_source", "models", 0, "class"), "planetary")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(
            errors[0].startswith("v1/providers/example.json.model_source.models[0].class: "),
            errors[0],
        )

    def test_an_unknown_provider_value_names_the_provider_field(self):
        for pointer, value, field in [
            (("auth", "type"), "device_code", "auth"),
            (("model_source", "type"), "hybrid", "model_source"),
        ]:
            with self.subTest(field=field):
                errors = self.errors(pointer, value)
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(
                    errors[0].startswith(f"v1/providers/example.json.{field}"),
                    errors[0],
                )


if __name__ == "__main__":
    unittest.main()
