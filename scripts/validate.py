#!/usr/bin/env python3
"""Validate the provider data in this checkout.

Checks every document against the published JSON Schema, then against the
rules a schema cannot express: directory digests and paths, unique selector
suffixes, effort ladders, request-option aliases, and endpoint addresses.

Usage: scripts/validate.py [--strict]

--strict also fails when a provider in the directory has no dated evidence.
Publishing requires --strict to pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover
    sys.exit("jsonschema is required: python3 -m pip install jsonschema")

ROOT = Path(__file__).resolve().parent.parent
KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,127}$")
EFFORT_LEVEL = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ENV_VAR = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
SUFFIX_FORBIDDEN = set("/()[]")
CALENDAR_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Failures:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f"{where}: {message}")


def load(path: Path) -> tuple[object, bytes]:
    data = path.read_bytes()
    return json.loads(data), data


def check_https(value: str, failures: Failures, where: str, *, endpoint: bool) -> None:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(value)
    except ValueError:
        failures.error(where, f"{value!r} is not a URL")
        return
    if parts.scheme != "https" or not parts.hostname:
        failures.error(where, f"{value!r} must be an absolute HTTPS address with a host")
    if parts.username or parts.password:
        failures.error(where, f"{value!r} must not carry user information")
    if endpoint and (parts.query or parts.fragment):
        failures.error(where, f"{value!r} must not carry a query or a fragment")
    if endpoint and "$" in value:
        failures.error(where, f"{value!r} must not contain `$`")


def check_evidence(entries: list[dict], failures: Failures, where: str) -> bool:
    dated = False
    for index, entry in enumerate(entries):
        label = f"{where}[{index}]"
        check_https(entry["url"], failures, label, endpoint=False)
        retrieved = entry.get("retrieved")
        if retrieved is None:
            continue
        if not CALENDAR_DATE.match(retrieved):
            failures.error(label, f"retrieved {retrieved!r} is not written as YYYY-MM-DD")
        else:
            dated = True
    return dated


def check_reasoning(reasoning: dict, failures: Failures, where: str) -> None:
    if reasoning.get("type") != "effort":
        return
    levels = reasoning.get("levels", [])
    if not 1 <= len(levels) <= 64:
        failures.error(where, "levels lists between 1 and 64 levels")
    if len(set(levels)) != len(levels):
        failures.error(where, "levels lists a level twice")
    for level in levels:
        if not EFFORT_LEVEL.match(level):
            failures.error(where, f"level {level!r} is not lowercase letters, digits, `_` or `-`")
    if reasoning.get("default_level") not in levels:
        failures.error(where, "default_level is not one of levels")
    if not KEY.match(reasoning.get("effort_set", "")):
        failures.error(where, "effort_set is not a lowercase key")
    if not reasoning.get("display_name"):
        failures.error(where, "display_name is empty")


def check_model(model: dict, failures: Failures, where: str, suffixes: dict[str, str]) -> None:
    model_id = model["id"]
    alias = model.get("alias")
    suffix = alias if alias is not None else model_id
    if not model_id or len(model_id.encode()) > 1024 or any(ch for ch in model_id if ord(ch) < 32 or ord(ch) == 127):
        failures.error(where, f"id {model_id!r} is empty, too long, or contains a control character")
    if any(ch in SUFFIX_FORBIDDEN or ch.isspace() for ch in suffix):
        failures.error(where, f"selector suffix {suffix!r} contains `/`, brackets, parentheses, or whitespace; give the model an alias")
    if suffix in suffixes:
        failures.error(where, f"two models share the selector suffix {suffix!r} (first: {suffixes[suffix]})")
    suffixes[suffix] = where
    max_tokens, window = model.get("max_tokens"), model.get("context_window")
    if max_tokens == 0 or window == 0 or model["max_tool_batch_size"] == 0:
        failures.error(where, "max_tokens, context_window, and max_tool_batch_size are above zero")
    if max_tokens is not None and window is not None and max_tokens > window:
        failures.error(where, f"max_tokens {max_tokens} is above context_window {window}")
    warming = model.get("cache_warming_interval_secs")
    if warming is not None and not 1 <= warming <= 86400:
        failures.error(where, f"cache_warming_interval_secs {warming} is not between 1 and 86400")
    extra = model.get("extra_default_classes", [])
    if model["class"] in extra or len(set(extra)) != len(extra):
        failures.error(where, "extra_default_classes lists other size classes, each once")
    check_reasoning(model["reasoning"], failures, f"{where}.reasoning")
    check_request_options(model.get("request_options", []), failures, where)
    check_evidence(model.get("evidence", []), failures, f"{where}.evidence")


def check_request_options(options: list[dict], failures: Failures, where: str) -> None:
    keys = set()
    for index, option in enumerate(options):
        label = f"{where}.request_options[{index}]"
        key = option["key"]
        if key in keys:
            failures.error(label, f"the key {key!r} is listed twice")
        keys.add(key)
        values = option.get("accepted_values", [])
        if len(set(values)) != len(values):
            failures.error(label, "an accepted value is listed twice")
        aliases = set()
        for value_alias in option.get("value_aliases", []):
            spelling = value_alias["alias"]
            if spelling in aliases:
                failures.error(label, f"the alias {spelling!r} is listed twice")
            aliases.add(spelling)
            if value_alias["canonical"] not in values:
                failures.error(label, f"the alias {spelling!r} maps to {value_alias['canonical']!r}, which is not an accepted value")


def check_provider(document: dict, failures: Failures, where: str) -> tuple[str, bool]:
    name = document["name"]
    if not KEY.match(name):
        failures.error(where, f"name {name!r} is not a lowercase key")
    if not document["display_name"] or len(document["display_name"].encode()) > 256:
        failures.error(where, "display_name is empty or longer than 256 bytes")
    url = document.get("url")
    if url is not None:
        check_https(url, failures, f"{where}.url", endpoint=True)
    elif document["implementation"] != "copilot":
        failures.error(where, "url is missing; only the copilot implementation may omit it")
    auth = document["auth"]
    if auth["type"] == "static_key":
        if not ENV_VAR.match(auth["env_var"]):
            failures.error(where, f"auth.env_var {auth['env_var']!r} is not an environment variable name")
        if auth.get("key_url") is not None:
            check_https(auth["key_url"], failures, f"{where}.auth.key_url", endpoint=False)
    source = document["model_source"]
    if source["type"] == "curated":
        if not source["models"]:
            failures.error(where, "a curated model_source lists at least one model")
        suffixes: dict[str, str] = {}
        for index, model in enumerate(source["models"]):
            check_model(model, failures, f"{where}.model_source.models[{index}]", suffixes)
    elif document["implementation"] not in {"open_router_messages", "umans_messages", "neuralwatt_chat_completions", "copilot"}:
        failures.error(where, f"implementation {document['implementation']!r} does not list its models; declare them instead")
    return name, check_evidence(document.get("evidence", []), failures, f"{where}.evidence")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict", action="store_true", help="fail when a directory provider has no dated evidence")
    args = parser.parse_args()

    failures = Failures()
    provider_schema = json.loads((ROOT / "schemas/provider-v1.schema.json").read_text())
    index_schema = json.loads((ROOT / "schemas/catalog-index-v1.schema.json").read_text())
    provider_validator = Draft202012Validator(provider_schema)
    index_validator = Draft202012Validator(index_schema)

    index_path = ROOT / "v1/catalog.json"
    index, _ = load(index_path)
    for error in index_validator.iter_errors(index):
        failures.error("v1/catalog.json", error.message)

    revision = index.get("revision", 0)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        failures.error("v1/catalog.json", "revision is a positive integer")
    if not index.get("providers"):
        failures.error("v1/catalog.json", "the directory lists at least one provider")

    listed: dict[str, dict] = {}
    for position, pointer in enumerate(index.get("providers", [])):
        where = f"v1/catalog.json providers[{position}]"
        name = pointer.get("name", "")
        if name in listed:
            failures.error(where, f"provider {name!r} is listed twice")
        listed[name] = pointer
        if pointer.get("path") != f"providers/{name}.json":
            failures.error(where, f"path {pointer.get('path')!r} is not exactly 'providers/{name}.json'")
        document_path = ROOT / "v1" / "providers" / f"{name}.json"
        if not document_path.is_file():
            failures.error(where, f"providers/{name}.json does not exist")
            continue
        digest = hashlib.sha256(document_path.read_bytes()).hexdigest()
        if pointer.get("sha256") != digest:
            failures.error(where, f"sha256 does not match the bytes of providers/{name}.json (actual {digest})")

    providers_dir = ROOT / "v1/providers"
    for document_path in sorted(providers_dir.glob("*.json")) if providers_dir.is_dir() else []:
        where = f"v1/providers/{document_path.name}"
        document, _ = load(document_path)
        for error in provider_validator.iter_errors(document):
            failures.error(where, error.message)
        name, dated = check_provider(document, failures, where)
        if name != document_path.stem:
            failures.error(where, f"the document names provider {name!r}; its file is {document_path.stem!r}")
        if name not in listed:
            failures.warn(where, "this provider is not in the directory; configurations that already use it keep working")
        elif not dated and args.strict:
            failures.error(where, "no evidence entry carries a retrieved date; resolve the evidence gap before publishing")

    examples_dir = ROOT / "examples"
    for example_path in sorted(examples_dir.glob("*.json")) if examples_dir.is_dir() else []:
        where = f"examples/{example_path.name}"
        document, _ = load(example_path)
        for error in provider_validator.iter_errors(document):
            failures.error(where, error.message)
        check_provider(document, failures, where)

    for warning in failures.warnings:
        print(f"warning: {warning}")
    for error in failures.errors:
        print(f"error: {error}")
    print(f"{len(failures.errors)} error(s), {len(failures.warnings)} warning(s)")
    return 1 if failures.errors else 0


if __name__ == "__main__":
    sys.exit(main())
