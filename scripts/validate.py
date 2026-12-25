#!/usr/bin/env python3
"""Validate the provider data in this checkout.

Checks every document against the published JSON Schema, then against the
rules a schema cannot express: directory digests and paths, unique selector
suffixes, effort ladders, request-option aliases, endpoint addresses, and
removed providers.

Usage: scripts/validate.py

A key this validator does not know is reported as a notice and never fails
the run: Polytoken ignores unknown keys, so a document written for a newer
version still loads on an older one.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

try:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import best_match
except ImportError:  # pragma: no cover
    sys.exit("jsonschema is required: python3 -m pip install jsonschema")

ROOT = Path(__file__).resolve().parent.parent
KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,127}$")
EFFORT_LEVEL = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ENV_VAR = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
SUFFIX_FORBIDDEN = set("/()[]")
LISTING_IMPLEMENTATIONS = {
    "open_router_messages",
    "umans_messages",
    "neuralwatt_chat_completions",
    "copilot",
}
FORBIDDEN_FIELDS = {
    "headers", "http_headers", "extra_headers", "prompts", "prompt",
    "prompt_template", "system_prompt", "includes", "include", "secrets",
    "secret", "api_key", "key", "token", "password", "command", "commands",
    "exec", "substitution", "substitutions", "test", "test_provider",
    "test_adapter", "oauth", "login", "device_flow", "token_url",
    "authorize_url", "destination",
}
REMOVED_PROVIDERS = {
    "umans",
    "copilot",
    "openrouter",
    "neuralwatt",
}


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.notices: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def notice(self, where: str, message: str) -> None:
        self.notices.append(f"{where}: {message}")


def load(path: Path) -> tuple[object, bytes]:
    data = path.read_bytes()
    return json.loads(data), data


def is_local_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_address(value: str, report: Report, where: str, *, endpoint: bool) -> None:
    try:
        parts = urlsplit(value)
    except ValueError:
        report.error(where, f"{value!r} is not a URL")
        return
    if parts.hostname is None:
        report.error(where, f"{value!r} has no host")
        return
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local_host(parts.hostname)):
        report.error(where, f"{value!r} must use HTTPS, or HTTP on this machine")
    if parts.username or parts.password:
        report.error(where, f"{value!r} must not carry user information")
    if endpoint and (parts.query or parts.fragment):
        report.error(where, f"{value!r} must not carry a query or a fragment")
    if endpoint and "$" in value:
        report.error(where, f"{value!r} must not contain `$`")


def refuse_forbidden(value: object, report: Report, where: str) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "request_options":
                refuse_forbidden_request_options(child, report, where)
            else:
                refuse_forbidden_field(key, child, report, where)
    elif isinstance(value, list):
        for child in value:
            refuse_forbidden(child, report, where)


def refuse_forbidden_request_options(value: object, report: Report, where: str) -> None:
    if not isinstance(value, list):
        refuse_forbidden(value, report, where)
        return
    for option in value:
        if not isinstance(option, dict):
            continue
        for key, child in option.items():
            if key != "key":
                refuse_forbidden_field(key, child, report, where)


def refuse_forbidden_field(key: str, child: object, report: Report, where: str) -> None:
    if key in FORBIDDEN_FIELDS:
        report.error(where, f"no provider document carries a {key!r} field")
    refuse_forbidden(child, report, where)


def field_path(error) -> str:
    return "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in error.absolute_path
    )


def check_schema(validator: Draft202012Validator, document: object, report: Report, where: str) -> None:
    for error in validator.iter_errors(document):
        relevant = best_match([error])
        report.error(where + field_path(relevant), relevant.message)


def notice_unknown(value: object, known: dict, report: Report, where: str) -> None:
    if isinstance(value, dict):
        for key in value:
            if key not in known:
                report.notice(where, f"unknown key {key!r} is ignored")


def check_reasoning(reasoning: dict, report: Report, where: str) -> None:
    if reasoning.get("type") != "effort":
        return
    levels = reasoning.get("levels", [])
    if not 1 <= len(levels) <= 64:
        report.error(where, "levels lists between 1 and 64 levels")
    if len(set(levels)) != len(levels):
        report.error(where, "levels lists a level twice")
    for level in levels:
        if not EFFORT_LEVEL.match(level):
            report.error(where, f"level {level!r} is not lowercase letters, digits, `_` or `-`")
    if reasoning.get("default_level") not in levels:
        report.error(where, "default_level is not one of levels")
    if not KEY.match(reasoning.get("effort_set", "")):
        report.error(where, "effort_set is not a lowercase key")
    if not reasoning.get("display_name"):
        report.error(where, "display_name is empty")


def check_model(model: dict, report: Report, where: str, suffixes: dict[str, str], model_keys: dict) -> None:
    model_id = model["id"]
    alias = model.get("alias")
    suffix = alias if alias is not None else model_id
    if not model_id or len(model_id.encode()) > 1024 or any(ord(ch) < 32 or ord(ch) == 127 for ch in model_id):
        report.error(where, f"id {model_id!r} is empty, too long, or contains a control character")
    if any(ch in SUFFIX_FORBIDDEN or ch.isspace() for ch in suffix):
        report.error(where, f"selector suffix {suffix!r} contains `/`, brackets, parentheses, or whitespace; give the model an alias")
    if suffix in suffixes:
        report.error(where, f"two models share the selector suffix {suffix!r} (first: {suffixes[suffix]})")
    suffixes[suffix] = where
    notice_unknown(model, model_keys, report, where)
    max_tokens, window = model.get("max_tokens"), model.get("context_window")
    if max_tokens == 0 or window == 0 or model["max_tool_batch_size"] == 0:
        report.error(where, "max_tokens, context_window, and max_tool_batch_size are above zero")
    if max_tokens is not None and window is not None and max_tokens > window:
        report.error(where, f"max_tokens {max_tokens} is above context_window {window}")
    warming = model.get("cache_warming_interval_secs")
    if warming is not None and not 1 <= warming <= 86400:
        report.error(where, f"cache_warming_interval_secs {warming} is not between 1 and 86400")
    extra = model.get("extra_default_classes", [])
    if model["class"] in extra or len(set(extra)) != len(extra):
        report.error(where, "extra_default_classes lists other size classes, each once")
    check_reasoning(model["reasoning"], report, f"{where}.reasoning")
    check_request_options(model.get("request_options", []), report, where)


def check_request_options(options: list[dict], report: Report, where: str) -> None:
    keys = set()
    for index, option in enumerate(options):
        label = f"{where}.request_options[{index}]"
        key = option["key"]
        if key in keys:
            report.error(label, f"the key {key!r} is listed twice")
        keys.add(key)
        values = option.get("accepted_values", [])
        if len(set(values)) != len(values):
            report.error(label, "an accepted value is listed twice")
        aliases = set()
        for value_alias in option.get("value_aliases", []):
            spelling = value_alias["alias"]
            if spelling in aliases:
                report.error(label, f"the alias {spelling!r} is listed twice")
            aliases.add(spelling)
            if value_alias["canonical"] not in values:
                report.error(label, f"the alias {spelling!r} maps to {value_alias['canonical']!r}, which is not an accepted value")


def check_provider(document: dict, report: Report, where: str, provider_keys: dict, model_keys: dict) -> str:
    name = document["name"]
    if not KEY.match(name):
        report.error(where, f"name {name!r} is not a lowercase key")
    notice_unknown(document, provider_keys, report, where)
    if not document["display_name"] or len(document["display_name"].encode()) > 256:
        report.error(where, "display_name is empty or longer than 256 bytes")
    url = document.get("url")
    if url is not None:
        check_address(url, report, f"{where}.url", endpoint=True)
    elif document["implementation"] != "copilot":
        report.error(where, "url is missing; only the copilot implementation may omit it")
    auth = document["auth"]
    if auth["type"] == "static_key":
        if not ENV_VAR.match(auth["env_var"]):
            report.error(where, f"auth.env_var {auth['env_var']!r} is not an environment variable name")
        if auth.get("key_url") is not None:
            check_address(auth["key_url"], report, f"{where}.auth.key_url", endpoint=False)
    source = document["model_source"]
    if source["type"] == "curated":
        if not source["models"]:
            report.error(where, "a curated model_source lists at least one model")
        suffixes: dict[str, str] = {}
        for index, model in enumerate(source["models"]):
            check_model(model, report, f"{where}.model_source.models[{index}]", suffixes, model_keys)
    elif document["implementation"] not in LISTING_IMPLEMENTATIONS:
        report.error(where, f"implementation {document['implementation']!r} does not list its models; declare them instead")
    return name


def main(root: Path = ROOT) -> int:
    report = Report()
    provider_schema = json.loads((root / "schemas/provider-v1.schema.json").read_text())
    index_schema = json.loads((root / "schemas/catalog-index-v1.schema.json").read_text())
    provider_validator = Draft202012Validator(provider_schema)
    index_validator = Draft202012Validator(index_schema)
    provider_keys = provider_schema.get("properties", {})
    model_keys = provider_schema.get("$defs", {}).get("ProviderModelV1", {}).get("properties", {})

    index_path = root / "v1/catalog.json"
    index, _ = load(index_path)
    for error in index_validator.iter_errors(index):
        report.error("v1/catalog.json", error.message)

    revision = index.get("revision", 0)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        report.error("v1/catalog.json", "revision is a positive integer")
    if not index.get("providers"):
        report.error("v1/catalog.json", "the directory lists at least one provider")

    listed: dict[str, dict] = {}
    for position, pointer in enumerate(index.get("providers", [])):
        where = f"v1/catalog.json providers[{position}]"
        name = pointer.get("name", "")
        if name in listed:
            report.error(where, f"provider {name!r} is listed twice")
        listed[name] = pointer
        if name in REMOVED_PROVIDERS:
            report.error(where, f"provider {name!r} is removed; the directory does not list it again")
        if pointer.get("path") != f"providers/{name}.json":
            report.error(where, f"path {pointer.get('path')!r} is not exactly 'providers/{name}.json'")
        document_path = root / "v1" / "providers" / f"{name}.json"
        if not document_path.is_file():
            report.error(where, f"providers/{name}.json does not exist")
            continue
        digest = hashlib.sha256(document_path.read_bytes()).hexdigest()
        if pointer.get("sha256") != digest:
            report.error(where, f"sha256 does not match the bytes of providers/{name}.json (actual {digest})")

    providers_dir = root / "v1/providers"
    for document_path in sorted(providers_dir.glob("*.json")) if providers_dir.is_dir() else []:
        where = f"v1/providers/{document_path.name}"
        if document_path.stem in REMOVED_PROVIDERS:
            report.error(where, f"provider {document_path.stem!r} is removed; its document does not return to v1/providers")
            continue
        document, _ = load(document_path)
        check_schema(provider_validator, document, report, where)
        refuse_forbidden(document, report, where)
        name = check_provider(document, report, where, provider_keys, model_keys)
        if name != document_path.stem:
            report.error(where, f"the document names provider {name!r}; its file is {document_path.stem!r}")
        if name not in listed:
            report.notice(where, "this provider is not in the directory; configurations that already use it keep working")

    examples_dir = root / "examples"
    for example_path in sorted(examples_dir.glob("*.json")) if examples_dir.is_dir() else []:
        where = f"examples/{example_path.name}"
        document, _ = load(example_path)
        check_schema(provider_validator, document, report, where)
        refuse_forbidden(document, report, where)
        check_provider(document, report, where, provider_keys, model_keys)

    for notice in report.notices:
        print(f"notice: {notice}")
    for error in report.errors:
        print(f"error: {error}")
    print(f"{len(report.errors)} error(s), {len(report.notices)} notice(s)")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
