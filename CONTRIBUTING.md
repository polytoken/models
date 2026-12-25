# Submit a provider or add models

For a provider that speaks an API Polytoken already supports, submit two files to [polytoken/models](https://github.com/polytoken/models): a provider document and an updated catalog. You don't need to build Polytoken. If the provider is already listed, start with [adding a model](#add-another-model).

This walkthrough uses **Harbor AI**, a fictional service that accepts OpenAI Chat Completions requests with a bearer token. Replace the example names, URL, limits and capabilities with facts from your provider's API documentation. Don't submit Harbor itself.

## Check that the provider fits

Compare the API with an [existing provider](v1/providers/) or the [LiteLLM example](examples/litellm.json). Check the request path, authentication, streaming responses and tool calls. An OpenAI-compatible service may support Chat Completions but not Responses. Pick the implementation that matches the actual endpoint.

If the service needs a new sign-in flow, special headers or different stream handling, describe that requirement to the Polytoken maintainers first. A JSON document can't implement it. For a private gateway, [use a standalone file](README.md#standalone-provider-documents) instead of publishing it.

Fork this repository, clone your fork and create a branch from the latest `main`. Run the commands below from the repository root with Python 3 and `jsonschema` installed (`python3 -m pip install jsonschema` in a virtual environment).

## Create a provider with one model

Choose a permanent, unused name. Check the [catalog](v1/catalog.json), the files under `v1/providers/` and the [removed names](README.md#compatibility). Use the same name in the filename, document and catalog entry. The display name can include spaces.

Save this as `v1/providers/harbor.json`:

```json
{
  "schema_version": 1,
  "name": "harbor",
  "display_name": "Harbor AI",
  "implementation": "openai_chat_completions",
  "url": "https://api.harbor.example/v1",
  "auth": {
    "type": "static_key",
    "env_var": "HARBOR_API_KEY",
    "format": "bearer_token"
  },
  "model_source": {
    "type": "curated",
    "models": [
      {
        "id": "harbor-large",
        "class": "full",
        "variant": "other",
        "reasoning": { "type": "no_reasoning" },
        "max_tokens": 8192,
        "context_window": 128000,
        "supports_vision": false,
        "forced_tool_choice_supported": true,
        "max_tool_batch_size": 8
      }
    ]
  }
}
```

Use the HTTPS **base URL**. For this implementation Polytoken adds `/chat/completions`. Put the environment variable's name in `env_var`, never an API key. Users choose `harbor/harbor-large` in Polytoken; the API receives `harbor-large`.

`class` describes the model's role (`full` for the main conversation). `variant` describes the model family, not the API format. `max_tokens` limits output; `context_window` is the whole context size. Check image support, reasoning controls, forced tool selection and tool batch size separately for each model. See the [provider schema](schemas/provider-v1.schema.json) for the available fields.

## Add another model

For an existing provider, edit its file rather than creating a second catalog entry. Append the following object inside `model_source.models`, with a comma after the preceding object:

```json
{
  "id": "harbor/small-v2",
  "alias": "small-v2",
  "class": "mini",
  "variant": "other",
  "reasoning": { "type": "no_reasoning" },
  "max_tokens": 4096,
  "context_window": 64000,
  "supports_vision": false,
  "forced_tool_choice_supported": true,
  "max_tool_batch_size": 4
}
```

The API requires the full ID `harbor/small-v2`. Because it contains a slash, give it a unique, slash-free alias. Users select `harbor/small-v2`, not `harbor/harbor/small-v2`. Keep existing selectors stable so saved configurations keep working.

## Register the provider or update its digest

After the last edit, compute the digest of the file exactly as you'll commit it, including whitespace:

```sh
python3 -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("v1/providers/harbor.json").read_bytes()).hexdigest())'
```

In `v1/catalog.json`, append this object to `providers`, replacing the placeholder with the 64 characters the command printed. For an existing provider, replace only its `sha256` in the existing entry. The path is relative to `v1/`.

```json
{
  "name": "harbor",
  "path": "providers/harbor.json",
  "sha256": "PASTE_DIGEST_HERE"
}
```

Raise the catalog's top-level `revision` by one for the whole change. Leave `schema_version` at `1`. Polytoken uses the revision to notice an update and the digest to decide which files to download. If you add the second model in a later pull request, repeat both steps.

## Check the change before submitting

```sh
python3 scripts/validate.py
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Fix errors and review notices for misspelled fields. If you edit the provider again, recompute its digest. Validation checks the data, not whether the service accepts requests.

To preview your branch without changing your usual configuration, use a version of Polytoken that supports provider files:

```sh
preview=$(mktemp -d)
realpath v1/providers/harbor.json
polytoken --config-dir "$preview" config ui
```

In **Providers**, focus the provider list, press **N**, choose **Add from provider file…** and enter the absolute path printed above. Keep `harbor` as the instance name. Check **Models**, choose defaults and save. Supply the key through the environment, not a checked-in file. Then run:

```sh
polytoken --config-dir "$preview" config validate
polytoken --config-dir "$preview" print models
```

Look for `harbor/harbor-large` and, if you added it, `harbor/small-v2`. For a real service, test a short streaming response and a tool call with your own account. The fictional endpoint cannot answer requests. Remove the temporary configuration when finished.

## Open a pull request

```sh
git add v1/providers/harbor.json v1/catalog.json
git diff --cached
git commit -m 'Add Harbor AI and its large and small models'
git push -u origin HEAD
```

Open a pull request from your fork to `polytoken/models:main`. Link the provider's API and model documentation, list the selectors, and report which checks and live requests you ran. Leave out keys, account details and local configuration. If another change lands first, preserve its catalog entries and raise your revision above the new `main` revision before rerunning validation.

The local preview tests your document, not publication. After merge, run `polytoken models update` with your usual configuration and reopen `polytoken config ui`. The provider should now appear by display name under **New Provider** without a local path. Otherwise, Polytoken checks again on a session launch once 72 hours have passed since its last successful check.
