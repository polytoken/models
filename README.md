# Polytoken provider data

This repository holds the provider data Polytoken reads at run time: which
providers exist, how each one signs in, and which models each one offers.
Adding a model or a correction here changes what Polytoken offers
without a new Polytoken release. A new provider reaches the provider picker
only through a data file that a Polytoken release installs.

## Layout

| Path | Contents |
|---|---|
| `v1/catalog.json` | The directory of official providers, in the order the provider picker shows them. |
| `v1/providers/<name>.json` | One provider document per provider. |
| `schemas/provider-v1.schema.json` | The JSON Schema of a provider document. |
| `schemas/catalog-index-v1.schema.json` | The JSON Schema of the directory. |
| `examples/litellm.json` | A complete provider document for a self-hosted LiteLLM gateway. |
| `scripts/validate.py` | Checks this checkout against the schemas and the rules below. |

## Provider document

A provider document is data only. It names the request dialect the provider
speaks, its base URL, the sign-in method it expects, and either a list of
models (`model_source.type: curated`) or a declaration that the provider lists
its own models (`model_source.type: upstream`). A document never contains an
API key, a prompt, an executable expression, or an extra request header.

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
version does not know reads as not declared for that key, so a new value can
be added without breaking older clients.

`schemas/provider-v1.schema.json` is the complete reference. Polytoken's reader
is the Rust contract `ProviderFileV1` in `rs/polytoken-config/src/provider_file.rs`
in the Polytoken repository. A change to the document shape changes the schema
and that contract together.

## Standalone provider documents

A provider document does not have to live in this repository. Any HTTPS
address or local path that holds one works as a provider in Polytoken, so a
company can publish its own document for a self-hosted gateway.
`examples/litellm.json` is a complete document for a LiteLLM gateway. In
Polytoken, point a provider at a local copy with
`providers.<name>.provider_file`:

```yaml
providers:
  acme:
    provider_file: ~/polytoken-providers/acme-litellm.json
    auth:
      type: static_key
      key: ${ACME_LITELLM_API_KEY}
```

The same key accepts an HTTPS address. An official provider is selected with
the address of its published document:

```yaml
providers:
  anthropic:
    provider_file: https://raw.githubusercontent.com/polytoken/models/main/v1/providers/anthropic.json
    auth:
      type: static_key
      key: ${ANTHROPIC_API_KEY}
```

Polytoken reads `providers.<name>.provider_file` from user configuration
only. A user can also add a document in the configurator with
"Add from provider file…". The Polytoken configuration reference describes
the `providers` block.

## Compatibility

- `schema_version` is the document format version. A change that an older
  Polytoken cannot read needs a new major version: a change to the document
  shape, to a required field, to what a field means, or to how a provider is
  identified or trusted. A new major version is published in parallel with the
  one before it. `v1/` stays in place and stays readable, and the new version
  gets its own directory and its own directory file, so configurations that
  name a `v1` address keep working. An additive change, such as a new optional
  key or a new value of `behavior`, stays in the current version.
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
- A key a reader does not know is ignored, and a `behavior` value a reader does
  not know reads as not declared, so a document written for a newer Polytoken
  still loads on an older one. Information for newer tools goes under
  `extensions`.
- `model_gates` gives the request behavior of models the provider serves
  without listing them, keyed by upstream model ID. A configuration that adds
  one of these IDs as a model of the provider gets that behavior. Each key
  is a model ID the document does not list as a model.
- `effort_ladders` names effort ladders that no listed model uses, so a
  configuration that names one keeps loading. Each name, level, and default
  follows the rules for a model's `reasoning`.
- A document never carries extra request headers, prompts, includes, secrets,
  executable expressions, a test adapter, or a sign-in destination. Polytoken
  refuses a document that carries one of them, at any depth.
  `scripts/validate.py` refuses the same keys.

## Checking and publishing

```sh
python3 -m pip install jsonschema
python3 scripts/validate.py
```

`validate.py` checks every document against its schema and against the rules a
schema cannot express: directory digests and paths, unique selector names,
effort ladders, request-option aliases, and endpoint addresses. A key it does
not know is a notice, never a failure. The same check runs in CI on every pull
request and on every push to `main`.

To change the data:

1. Edit the provider document. When a document's bytes change, update that
   document's `sha256` in `v1/catalog.json` and raise the directory's
   `revision`.
2. Run `python3 scripts/validate.py` until it reports zero errors.
3. Open a pull request, or push to `main` on the maintainer's explicit
   instruction.

Polytoken downloads the published directory at
`https://raw.githubusercontent.com/polytoken/models/main/v1/catalog.json` and
each provider document at
`https://raw.githubusercontent.com/polytoken/models/main/v1/providers/<name>.json`
only when an installation has no data file. After that, an installation reads
the directory from its data file and refreshes, at a session launch when the
copy is older than 72 hours, only the documents that user configurations
select.

A Polytoken release carries a generated copy of this data,
`polytoken-models-v1.json`, built from one commit of this repository. That
copy is what a fresh installation starts from, and the Polytoken release
tooling regenerates it with `just models-sidecar-refresh`. Before a release, a
new Polytoken version runs its reader against the commit you intend to
publish.
