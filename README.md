# Polytoken provider data

This repository holds the provider data Polytoken reads at run time: which
providers exist, how each one signs in, and which models each one offers.
Adding a model, a provider, or a correction here changes what Polytoken offers
without a new Polytoken release.

## Layout

| Path | Contents |
|---|---|
| `v1/catalog.json` | The directory of official providers, in the order the provider picker shows them. |
| `v1/providers/<name>.json` | One provider document per provider. |
| `schemas/provider-v1.schema.json` | The JSON Schema of a provider document. Polytoken generates it. |
| `schemas/catalog-index-v1.schema.json` | The JSON Schema of the directory. Polytoken generates it. |
| `examples/litellm.json` | A complete provider document for a self-hosted LiteLLM gateway. |
| `scripts/validate.py` | Checks this checkout against the schemas and the rules below. |

## Provider document

A provider document is data only. It names the request dialect the provider
speaks, its base URL, the sign-in method it expects, and either a list of
models or a declaration that the provider lists its own models. A document
never contains an API key, a prompt, an executable expression, or an extra
request header.

Each model carries the ID the provider's API expects, the size class it fits,
how its reasoning is controlled, its limits, and the request options it accepts
in a model selector. A model ID may contain slashes. When it does, or when two
models share one ID, give the model an `alias`: the alias is the name that
follows the provider in a selector, and two models of one provider never share
an alias.

Two model settings drive Polytoken's behavior from data. `cache_warming_interval_secs`
is how often Polytoken refreshes the model's prompt cache while a session
waits. Only OpenAI Responses and OpenAI Codex models act on it, the user's
`daemon.cache_warming` setting still gates every refresh, and a per-model
configuration override wins. `compaction_strategy: native` lets the provider
compact the conversation itself. Polytoken acts on it only for a provider that
speaks the OpenAI Codex Responses dialect; every other provider keeps the
setting without using it.

A model's `behavior` object carries the request details its request dialect
cannot infer from the model's other settings, so a new model ID needs no
change to Polytoken. Each key is optional and applies only to the dialect it
names. `anthropic_fast_mode` says how the model answers a fast request on
Anthropic's own API: `supported`, `supported_without_beta`,
`silently_standard`, or `unsupported`. `anthropic_thinking_binding: true`
says the model accepts Anthropic's thinking-block binding control.
`opencode_go_thinking` says how the OpenCode Go relay takes the `thinking`
field: `standard`, `omit_when_forced`, or `always_omit`. A value a Polytoken
version does not know makes the document fail to load for that provider.

`schemas/provider-v1.schema.json` is the complete reference.

## Compatibility

- `schema_version` is the document format version. A change to the document
  shape, to a required field, to what a field means, or to how a provider is
  identified or trusted needs a new major version and a new directory. Version
  1 stays readable for the Polytoken versions that read it.
- The directory has its own `schema_version` and a `revision`. Every published
  change raises the revision. The revision never goes down.
- A provider name is permanent. Retired names are never reused for a different
  provider.
- To retire a provider, remove its entry from the directory and keep its
  document in `v1/providers/`. Configurations that already use the provider
  keep working.
- `sha256` in the directory is the digest of the document bytes as published.
  Polytoken does not check it. This repository's validation script uses it to
  keep the directory and the documents in step.
- A key a reader does not know is ignored, so a document written for a newer
  version still loads on an older one. Information for newer tools goes under
  `extensions`.
- A document never carries extra request headers, prompts, includes, secrets,
  executable expressions, a test adapter, or a sign-in destination. Polytoken
  refuses a document that carries one of them, at any depth.

## Checking and publishing

```sh
python3 -m pip install jsonschema
python3 scripts/validate.py
```

`validate.py` checks every document against its schema and against the rules a
schema cannot express: directory digests and paths, unique selector names,
effort ladders, request-option aliases, and endpoint addresses. A key it does
not know is a notice, never a failure.

`validate.py` passing is the publication gate. Polytoken reads the published
directory at
`https://raw.githubusercontent.com/polytoken/models/main/v1/catalog.json` and
each provider document at
`https://raw.githubusercontent.com/polytoken/models/main/v1/providers/<name>.json`.

Publish only on the maintainer's explicit instruction. A new Polytoken version
runs this repository's loader against the commit you intend to publish before
anything is pushed.

## Using a provider document with Polytoken

Any HTTPS address or local path that holds a provider document works as a
provider in Polytoken, including a document that is not in this directory. A
self-hosted LiteLLM gateway needs its own document: publish one JSON file,
then add its address to your Polytoken configuration or through the
configurator. `examples/litellm.json` is a complete example. The Polytoken
configuration reference describes the `providers` block.
