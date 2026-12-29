# Polytoken provider data

This repository holds the provider data Polytoken reads at run time: which
providers exist, how each one signs in, and which models each one offers.
Adding a model, a provider, or a correction here changes what Polytoken offers
without a new Polytoken release: an installation checks this directory again
72 hours after its last check.

## Layout

| Path | Contents |
|---|---|
| `v1/catalog.json` | The directory of official providers, in the order the provider picker shows them. |
| `v1/providers/<name>.json` | One provider document per provider. |
| `schemas/provider-v1.schema.json` | The JSON Schema of a provider document. |
| `schemas/catalog-index-v1.schema.json` | The JSON Schema of the directory. |
| `examples/litellm.json` | A complete provider document for a self-hosted LiteLLM gateway. |
| `scripts/validate.py` | Checks this checkout against the schemas and the rules below. |
| `scripts/test_validate.py` | Tests for the rules the schema cannot express. |

## Provider document

A provider document is data only. It names the request dialect the provider
speaks, its base URL, the sign-in method it expects, and either a list of
models (`model_source.type: curated`) or a declaration that the provider lists
its own models (`model_source.type: upstream`). A document never carries
secrets, prompts, or executable content; [Compatibility](#compatibility)
lists everything Polytoken refuses.

Each model carries the ID the provider's API expects, the size class it fits,
how its reasoning is controlled, its limits, and the request options it accepts
in a model selector. A model ID may contain slashes. When it does, or when two
models share one ID, give the model an `alias`: the alias is the name that
follows the provider in a selector, and two models of one provider never share
an alias.

Three model settings drive Polytoken's behavior from data. `cache_warming_interval_secs`
is how often Polytoken refreshes the model's prompt cache while a session
waits. Only OpenAI Responses and OpenAI Codex models act on it, the user's
`daemon.cache_warming` setting still gates every refresh, and a per-model
configuration override wins. `compaction_strategy: native` lets the provider
compact the conversation itself. Polytoken acts on it only for a provider that
speaks the OpenAI Codex Responses dialect; every other provider keeps the
setting without using it. `supports_audio_input: true` says the model hears
WAV and MP3 clips that a user attaches with a file reference or that a tool
reads back. Polytoken honors it only for a provider whose request dialect
carries audio (OpenAI Responses, OpenAI Codex Responses, and Google AI Chat
Completions); a provider that cannot carry audio rejects the setting when the
configuration loads, and a Polytoken version that does not know the key
ignores it. Whether a tool result can carry audio follows from the dialect,
so the document needs no second key for it.

A model's `behavior` object carries the request details its request dialect
cannot infer from the model's other settings, so a model that fits the existing
keys needs no change to Polytoken. Each key is optional and applies only to the dialect it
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
Polytoken, select a local copy of it with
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
  gets its own folder and its own `catalog.json`, so configurations that
  name a `v1` address keep working. An additive change, such as a new optional
  key or a new value of `behavior`, stays in the current version.
- The directory has its own `schema_version` and a `revision`. Every published
  change raises the revision. The revision never goes down.
- A provider name is permanent. A retired or removed name is never reused for
  a different provider.
- To retire a provider, remove its entry from the directory and keep its
  document in `v1/providers/`. Configurations that already use the provider
  keep working.
- A provider can also be removed: its entry leaves the directory and its
  document leaves `v1/providers/`. `scripts/validate.py` refuses a removed
  provider that comes back, in the directory or in `v1/providers/`.
  `umans`, `copilot`, `openrouter`, and `neuralwatt` are removed. Each listed
  its own models at run time (`model_source.type: upstream`) rather than
  declaring them in its document.
- `sha256` in the directory is the digest of the document bytes as published.
  When a new revision reaches an installation, Polytoken downloads each
  document whose digest changed and keeps the others. This repository's
  validation script uses the same digests to keep the directory and the
  documents in step.
- Polytoken ignores a key it does not know, and treats a `behavior` value it
  does not know as not declared, so a document written for a newer Polytoken
  still loads on an older one. A value it does not know in a model's `class`,
  `variant` or `reasoning` makes it leave that model out; in a provider's
  `auth` or `model_source` it leaves the provider out of use; a
  `compaction_strategy` or an `extra_default_classes` entry it does not know
  reads as not declared. Information for newer tools goes under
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
python3 -m unittest discover -s scripts -p "test_*.py"
python3 scripts/validate.py
```

`validate.py` checks every document against its schema and against the rules a
schema cannot express: directory digests and paths, unique selector names,
effort ladders, request-option aliases, endpoint addresses, and removed
providers. A schema error names the field inside the document. A key it does
not know is a notice, never a failure. `scripts/test_validate.py` holds the
tests for the rules beyond the schema. The same commands run in CI on every
pull request and on every push to `main`.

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
`https://raw.githubusercontent.com/polytoken/models/main/v1/providers/<name>.json`.
An installation starts from the copy its release shipped and reads the
directory at a session launch when the last check is 72 hours old or older.
A higher revision makes it download each document that is new or whose
`sha256` changed, keep the others, and switch to the new list in one step. A
new provider therefore reaches the provider picker once the directory's
revision is raised. A failed check leaves the previous list in use.

A Polytoken release carries a generated copy of this data,
`polytoken-models-v1.json`, built from one commit of this repository. That
copy is what a fresh installation starts from, and the Polytoken release
tooling regenerates it with `just models-sidecar-refresh`. Before a release,
run `just models-sidecar-check` in the Polytoken repository: it regenerates
the copy from the commit you intend to publish and fails when the committed
copy differs.
