# ImperialTAG API

- **API version:** 1.0 (`imperialtag.api.API_VERSION`), shipped with the package,
  currently 2.6.0.
- **Status:** stable surface. The rest of the package is internal.

## The Python API

`imperialtag.api` is the supported import surface:

```python
from imperialtag import api

api.API_VERSION                 # "1.0"
api.describe()                  # api version, package version, exported names
scenario = api.load_scenario("scenarios/wlo.json")
result = api.assemble_result(api.run_model(scenario))
api.zip_bundle(result, "outputs/wlo/bundle.zip")
```

It re-exports scenario handling (`load_scenario`, `save_scenario`,
`normalise_scenario`, `validate_scenario`, `apply_overrides`), the appraisal
pipeline (`run_model`, `assemble_result`, `write_outputs`), exports
(`csv_bundle`, `json_export`, `html_export`, `zip_bundle`, `pptx_export`,
`docx_export`, `pdf_export`, `export_formats`), and the analysis
blocks (`carbon_summary`, `vfm_rating`, `vfm_summary`, `provenance`,
`proportionality_assessment`, `bespoke_scenarios`, `scenario_set`,
`option_record`, `compare_options`, `efficient_frontier`).

Every other module is internal: it may change between minor releases.

## Stability and deprecation

- The package follows semantic versioning; `imperialtag.api` follows it with
  the package.
- A name in `imperialtag.api` is never removed in a minor release. When one is
  going to be removed it is marked deprecated in `docs/API.md` and in the
  docstring for at least one minor release, and it emits a
  `DeprecationWarning` when used.
- Removal happens only in a major release (3.0).
- Result dictionaries are additive: existing keys keep their meaning, new keys
  may appear in a minor release. Removing or renaming a key is a major change.
- Scenario documents are validated against the current schema on load; new
  optional fields are additive.

## Web API

- The workspace server exposes JSON routes under `/api/`; `/api/v1/` is the
  versioned alias of the same routes (see `src/imperialtag/http_common.py`).
- The machine-readable description is served at `/api/v1/openapi.json`
  (OpenAPI 3.1, generated from `src/imperialtag/openapi.py`).
- The server is local-only by default: it rejects non-local `Host` headers and
  cross-origin writes.

## CLI

The `imperialtag` commands (`init`, `run`, `calibrate`, `data`, `serve`,
`verify`, `uncertainty`, `portfolio`, `export`, `research`) keep their names and
options across minor releases; new options are additive. `python -m imperialtag
--version` is the machine-readable version.

## Plugins

`imperialtag.plugins` provides the extension points (`demand`, `assignment`,
`appraisal`, `export`): register in process with `register(...)` or ship an
entry point in the `imperialtag.plugins` group. Only the `appraisal` hook is
consulted by the engine today; the others are reserved extension points. A
plugin failure never stops the appraisal - the caller falls back to the
built-in implementation.
