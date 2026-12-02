# AIND diagnostics

`aind-diagnostics` gives Python libraries a common way to explain failed checks.
A diagnostic records what was expected, what was observed, which input is affected,
and what the user can do next. Reports retain that evidence as JSON and provide a
short explanation for people reading pipeline output.

Install from PyPI with `uv add aind-diagnostics`. The package requires Python
3.10 or newer and Pydantic 2.10 or newer. For development, use `uv sync` in this
checkout.

```python
from aind_diagnostics import Diagnostic, DiagnosticError, DiagnosticReport

missing = Diagnostic(
    code="input.collection_absent",
    message="The requested collection was not found.",
    expected="A recorded collection named ProbeA.",
    observed={"available_collections": ["ProbeB", "ProbeC"]},
    subject={"asset": "recording-123", "collection": "ProbeA"},
    next_step="Check the collection name against the recording metadata.",
)
report = DiagnosticReport(diagnostics=(missing,), facts={"inputs_inspected": 1})
print(report.render())
payload = report.to_dict()
# Stop an operation while retaining evidence for the execution host:
raise DiagnosticError(report)
```

The generated explanation puts each affected input on its own line and ends
with the next action:

```text
ERROR: The requested collection was not found.
Diagnostic code: input.collection_absent
Affected (1):
  - recording-123/ProbeA
Expected: A recorded collection named ProbeA.
Available collections: ProbeB, ProbeC
Next step: Check the collection name against the recording metadata.
```

This is plain text, so it also works in saved reports and captured logs. A host
can wrap it for its console using Rich or another renderer. Print developer
tracebacks and routine progress first, then finish with the report so the
explanation and next action remain visible at the end of the log.

## Reports and causes

Each diagnostic has a stable `id`, a `code`, a severity (`error`, `warning`, or
`info`), and an outcome. Use `failed` for an observed unmet expectation, `unknown`
when inspection could not establish the answer, `unsupported` for a known case
that the software cannot handle, and `blocked` when another failed check prevented
evaluation. A blocked diagnostic links to its prerequisites through `caused_by`.

Construct a report containing both causes and consequences. Reports reject
repeated IDs, missing references, and cycles. Their text groups equivalent
diagnoses and lists affected inputs; only blocked cascades with a reported cause
are omitted. A causal link does not hide an independently actionable failure.
Subjects can use arbitrary JSON fields; the default renderer includes them even
when it also recognizes a path or collection. Their JSON retains every
diagnostic. `diagnostic.updated(...)`
validates changes and recomputes the ID when evidence changes. Pydantic's
`model_copy(update=...)` skips validation and should not be used for this purpose.

Stored JSON values are recursively immutable, including nested dictionaries and
lists in observations, subjects, evidence, and report facts. This keeps IDs and
generated summaries consistent with their evidence. `to_dict()` and
`model_dump()` return detached, ordinary JSON containers that callers can edit.
Build a new report when its facts change.

One report holds up to 2,000 diagnostics. A generated explanation is at most
12,000 characters; an explanation supplied by a producer can be up to 16,000.
Larger sets of checks should be split into reports for separate work units.

The wire format has its own `schema_version`, currently `1.0.0`, independent of
the package release. `validate_report(payload)` validates incoming JSON, preserves
the producer's summary, and accepts diagnostic codes it has never seen. Generate
the schema with `DiagnosticReport.model_json_schema()`.

`subject`, `observed`, `evidence`, and `facts` contain JSON values. Their domain
meaning belongs to the library producing them. For example, an ephys library
defines what constitutes a valid recording; this package validates the report
structure and its causal graph. Display summaries are bounded; full evidence
remains in the report. URL queries are redacted before identity calculation and
serialization. Producers must omit credentials in other forms themselves.

## Filesystem failures and error context

`file_diagnostic(exception)` describes known filesystem exceptions using their
native paths, error number, and bounded detail. It returns `None` for exceptions
it cannot classify. It does not infer whether an input read, output write, cache
operation, or subprocess launch failed. Its outcome is `unknown`, and its next
step stays about the filesystem operation rather than assuming an asset workflow.

```python
from aind_diagnostics import file_diagnostic

diagnostic = file_diagnostic(FileNotFoundError(2, "No such file", "/data/a.json"))
```

Use `error_context` to annotate where an exception surfaced. The original
exception object and type are preserved, so existing handlers and fallback paths
still work. Nested annotations appear in `exception.diagnostic_context`, ordered
from the innermost scope outward. Existing diagnostic reports are left unchanged.
Execution hosts can retain these scopes alongside a report as evidence; a scope
is not a claim about which file or operation failed.

```python
from aind_diagnostics import error_context

with error_context(path="recording/inventory.json", role="recording inventory"):
    inventory = load_inventory()
```

Context values must be JSON-compatible. URL queries are redacted in context and
diagnostics. The classifier retains bounded filesystem exception text, so callers
must avoid putting credentials or file contents in custom exception messages.
Neither helper performs IO, retries, path selection, or format validation.

Parsing and schema expectations belong at the reader that knows the format.
A JSON reader can catch `json.JSONDecodeError`, report its line and column, and
raise `DiagnosticError` with a format-specific expectation and remedy. A broad
context must not turn an arbitrary `ValueError` into a malformed-input diagnosis.

## Integration

Scientific libraries depend only on this package and Pydantic. Execution hosts
can catch `DiagnosticError` or inspect an exception's `diagnostic_report`
attribute. `ReportedFailure` carries a validated report received from another
process. `combined_report` combines compatible reports and deduplicates identical
entries and facts. It raises `ValueError` when the same ID has different
definitions or the same fact key has different values, rather than silently
selecting one report. Keep individual worker reports when their facts describe
different jobs; this package cannot infer how those facts should be merged.

Code Ocean report files and exception rendering belong in
`aind-code-ocean-pipeline-utils[diagnostics]`. Fetching reports from remote
computations belongs in `aind-codeocean-dispatch[diagnostics]`. Neither is a
dependency of this package.

Development and validation commands are in [CONTRIBUTING.md](CONTRIBUTING.md).
