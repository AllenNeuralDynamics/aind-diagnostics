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

## Missing, unreadable, and malformed files

Wrap a required file's read and parse operation with `input_file` to report its
purpose, path, asset, and a supported next step. The context preserves the original
exception as its cause. It does not open files, choose paths, or make optional
inputs required.

```python
import json
from pathlib import Path
from aind_diagnostics import input_file

path = Path("recording/inventory.json")
with input_file(path, role="recording inventory", asset="recording-123"):
    inventory = json.loads(path.read_text(encoding="utf-8"))
```

Shared codes distinguish `files.missing`, `files.permission_denied`,
`files.path_type`, and `files.invalid_format`. JSON and Unicode decoding errors
are recognized within a read context. Other parsers can declare their specific
exception types through `malformed_errors=(MyParserError,)`. Do this only around
the parser call: an arbitrary `ValueError` elsewhere does not establish that a
file is malformed. File content and parser exception messages are omitted from
reports; JSON failures retain their line and column. Source-specific schema
expectations and corrective actions remain the caller's responsibility through
`expected` and `next_step`.

Execution hosts can call `file_diagnostic(exception)` for unannotated filesystem
failures. Without a declared read or write operation, the result leaves the
outcome unknown and does not assume that the failing path is an input. For
example, a missing output directory must not be reported as a broken data asset.
Unknown exception types return `None` for the host's ordinary unexpected-error
reporting. Neither helper probes the filesystem or retries an operation.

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
