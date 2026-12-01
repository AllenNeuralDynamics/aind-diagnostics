# Release and integration

This extraction spans independent repositories. The new package and bootstrap
scripts are prepared locally; bootstrapping and publishing are separate steps.
The scripts have not been run. The generated release workflow has
`publish-to-pypi: true` and uses the organization's `AIND_PYPI_TOKEN` secret.
Keep token values in GitHub Actions secrets, never in this checkout.

## Ownership

`aind-diagnostics` owns the Pydantic models, versioned JSON contract, stable IDs,
causal validation, grouped text rendering, and portable exceptions. It depends
on Pydantic and typing-extensions and supports Python 3.10 and newer.

`aind-code-ocean-pipeline-utils[diagnostics]` owns process-boundary reporting:
namespaced paths, full tracebacks, atomic artifact writes, exception chains,
and Rich presentation. Its core remains stdlib-only. Scientific libraries
depend on the model package directly, without depending on Code Ocean tools.

`aind-codeocean-dispatch[diagnostics]` owns bounded remote JSON reads, legacy
failure-header compatibility, full-report retrieval with summary fallback, and
report attachment to failed outcomes. Collecting evidence does not change a
job's status or retry classification. `DispatchFailed` retains individual
outcomes alongside its combined diagnostic report.

The converter owns recording and sorting rules. Preprocessing owns manifest
checks, annotation checks, coverage facts, and its discovery execution gate.
Capsules wire those pieces together. The trigger's summary still presents
pipeline-specific facts and supports legacy conversion plans.

## Release order

First create and publish `aind-diagnostics`. The generated `setup_repo.sh` and
`configure_repo.sh` are available for the repository owner to review and run.
They create/configure the GitHub repository and do not publish to PyPI by
themselves. The tag-triggered release workflow handles package publication.

Next release pipeline-utils with its diagnostic extra and the converter with
its new model dependency. Then release dispatch and preprocessing. Finally
update and rebuild the worker and trigger from GitHub. Existing capsule Git
repositories should not receive direct pushes.

Integration requirements currently anticipate pipeline-utils 0.9.0, converter
0.9.0, dispatch 0.6.0, and preprocessing 0.12.0, following their existing minor
release conventions. Verify the actual release tags before merging consumers.

The integration branches declare PyPI dependencies but retain their previous
lockfiles until these releases exist. Do not merge or deploy them in that
intermediate state. After each upstream release, run `uv lock` in its consumers,
then `uv sync --locked` and their documented checks. The new package's own
`uv.lock` is complete and resolves entirely from PyPI.

For local validation before publication, install the new model and the changed
shared libraries as editable packages into each consumer's uv environment.
Use `uv pip install --python .venv/bin/python --no-deps -e ../aind-diagnostics`
after preparing its dependencies, and run checks with `uv run --frozen --no-sync`
so the old lockfile does not replace the development checkout. These local
environment overrides are not committed as package requirements or sources.

## Compatibility and IO

The wire version remains `1.0.0`. Converter imports from its old `diagnostics`
module remain available as re-exports. Known producer summaries and legacy
opaque diagnostic IDs survive transport. Domain code uses validated
`Diagnostic.updated(...)` copies and keyword report constructors.

No source-data paths or mount requirements change. Both capsules retain
`/results/diagnostics/<stage>/<scope>/failure.json`, `report.json`, and
`traceback.txt`; fan-out scopes remain `unit-<escaped-unit>`. Report writes now
use atomic replacement through sibling temporary files. Failure cleanup does
not introduce an extra staging prerequisite. Failed discovery still reads its
existing `coverage.json`, `ephys_inventory.json`, and
`ephys_conversion_plan.json` artifacts. The same report artifacts are fetched
through the dispatcher rather than through duplicated trigger code.
