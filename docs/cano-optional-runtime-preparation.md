# CANO optional motor runtime preparation

The base Render installation stays small. Do not add all ML and browser
dependencies to the credential-bearing web service or set feature flags blindly.
The tested optional engines require an operator-provisioned environment. The
commands below are manual, not an automatic installer, and do not enable features.

## Configuration-only preflight

Run from the repository root using the same Python environment as the intended
runtime:

```
python -m core.cano_runtime_preflight
```

Exit 2 means at least one explicitly enabled motor has a configuration blocker.
Exit 0 means there were no detected blockers among enabled motors, **not** that
all motors are enabled or that deployment is ready. The JSON contains only fixed
status/reason codes, no environment values, secret values or filesystem paths.
Package metadata and bounded asset file presence/size are inspected; no model
weights are loaded or hashed by this command. Real acceptance still requires
the pinned model identity checks, inference, independent security review and
operator-confirmed environment isolation.

## Require explicit motors and check pinned model weights

```
python -m core.cano_runtime_preflight --require stl step voice asr vision --verify-assets
```

Required disabled motors now return exit 2. Optional asset verification streams
the enabled ASR/vision weight files in bounded chunks and compares their pinned
SHA-256 values; it does not download, load or execute models. Include browser
only in the separate operator-validated isolated browser environment. This
check does not prove model configuration identity, inference quality, independent
release approval or live acceptance.

## Reproduce the existing acceptance environments

Use a dedicated Python 3.12 environment with the repository requirements installed.
Keep optional profiles separate to avoid unnecessary memory/installation load.
These versions are copied from the existing CI acceptance workflows, not new
claims of security or production compatibility.

| Motor | Existing acceptance environment |
| --- | --- |
| STL | Base Python, no CAD dependency |
| STEP | `python -m pip install cadquery==2.6.1` |
| Voice | Operator-installed eSpeak NG; trusted absolute executable path |
| ASR / vision | `python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu` then `python -m pip install transformers==4.57.3 safetensors==0.6.2` |
| Browser | Separate credential-free sandboxed runtime with `playwright==1.56.0` and matching Chromium/system libraries; no disabling sandbox |

Use the existing `.github/workflows/cano-local-step-acceptance.yml`,
`cano-local-voice-acceptance.yml`, `cano-local-transcription-cad-acceptance.yml`,
`cano-semantic-vision-acceptance.yml` and `cano-browser-reader.yml` as the
source for actual acceptance tests. ASR and vision model files must be provisioned
by the operator from the exact revisions specified in their source modules;
existing inference code verifies pinned weights. Do not download models in a
request handler. Do not weaken owner-proof gates or claim a browser is isolated
based on an environment flag alone. No new network actions or authority.

A successfully configured optional runtime is not a live user test. Keep the
existing release candidate and rollback artifacts; validate resource limits and
authenticated owner behavior before any production release.
