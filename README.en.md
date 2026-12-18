# cn-fin-evidence-mcp

An MCP server for A-share financial-statement evidence: every number returned to an AI can be traced back to an annual-report page and a verbatim snippet; otherwise it is refused.

Since v0.3 there is also an audit hash chain and a seal: if a single digit in the evidence is changed, `chain status` reports which audit entry and which dataset were affected.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
[![CI](https://github.com/feng01120/cn-fin-evidence-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/feng01120/cn-fin-evidence-mcp/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-254%20passed-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)
![Datasets](https://img.shields.io/badge/datasets-60-blueviolet)

![demo](docs/demo.gif)

This project does not put the three financial statements into a vector store for free-form Q&A. It turns each number into evidence that can be checked against the report, and follows one rule:

> No page number and no verbatim snippet means no number.

## 30-second demo

The source repository ships 60 datasets as JSON (about 12MB); the wheel and sdist ship a 2-company / 6-dataset demo bundle, so **PDFs are not required for the demo**:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e .
fin-evidence --data data demo
```

The demo shows the original 2025 total-assets value of China Shenhua (601088), a later restated comparative, the difference, the review status, and how a wrong claim is rejected.

## What it adds

- **Page-level evidence** for every disclosed fact: company, period, metric, value, unit, page, bbox, verbatim snippet.
- **Three-source comparison**: verified PDF value / Eastmoney structured value / Sina second source.
- **Restatement handling**: original `as_reported` and later `restated_comparative` are kept side by side; reviewed material restatements are tagged `pass_with_restatement`, unreviewed ones still fail.
- **Subject guard**: metric + statement + item alias must agree, or the tool returns `SUBJECT_MISMATCH`.
- **Hard refusal**: unknown evidence, missing page, path traversal, bad tolerance and mismatched claims return structured errors instead of fabricated numbers.
- **Audit hash chain + seal (v0.3.0)**: every tool call is chained (`seq/prev/hash`); `chain seal` anchors the head, entry count and a fingerprint per dataset. A changed number, page, snippet, bbox or source-PDF digest is reported as `dataset_changed`; a rolled-back tail as `entries_rolled_back`; a fully rewritten chain as `seal_head_mismatch`. Optional HMAC via `FIN_EVIDENCE_CHAIN_KEY` makes a rewrite impossible without the key.

## Tools

| Tool | What it does | Key constraints |
|---|---|---|
| `get_chain_status` | Audit chain and seal health check | chain continuity, seal match, and datasets changed after sealing; read-only |
| `get_evidence` | Return the six-tuple for one number | verified includes a page; structured has no page and empty evidence |
| `get_quality_report` | Reconciliation and quality report | pass / warning / fail counts, with structured and second-source status |
| `get_ratio` | Read financial ratios | each ratio includes formula, inputs, `value_type=computed` and evidence objects |
| `get_source_comparison` | Side-by-side verified / Eastmoney / Sina | returns values, differences and status; structured sources never replace page evidence |
| `get_statement` | Read statement line items | `statement` is limited to the three consolidated statements; cursor pagination; at most 200 rows per page; invalid or out-of-range cursors return `CURSOR_INVALID` |
| `list_companies` | List covered companies and periods | metadata only |
| `verify_fact` | Verify a claimed value | default relative tolerance 1%; a matched restatement returns `restatement_match + warning` |

The tool names and order above are checked against [`docs/tool_schema.json`](docs/tool_schema.json) by `python3 scripts/check_docs.py`.

## Scope (v0.3.1 pilot)

- 20 non-financial A-share companies, 2023–2025, 60 datasets.
- 2,016 verified facts, 8,352 statement rows, 34 metric definitions, 9 ratios.
- Audit result: **0 errors / 75 known warnings**; acceptance `true`.
- Tests: **254 / 254 passed** (52 original + 23 hash-chain + 179 hardening contract tests).
- Ten material restatement differences reviewed one by one: **10/10 confirmed true restatements, 0 extraction errors**.

Known warnings: 54 cash-vs-cash-equivalents definition warnings and 21 structured metrics without a verified counterpart. They are disclosed, not silently ignored. `data/audit_warning_baseline.json` stores only their categories and SHA-256 fingerprints; any new warning makes the audit exit 1, while resolved warnings are reported without failing.

## Reproducible verification

Run the full gate:

```bash
python3 scripts/verify_all.py
```

Check gate-list consistency (under AUTO-DEV, compares `project.json` `required` with `verify_all.py` `STEPS` names, order and count; safely skips when no project.json is present and never executes any test or audit command):

```bash
python3 scripts/check_gate_commands.py
```

Check version consistency across `pyproject.toml`, `fin_evidence.__version__`, `CHANGELOG.md`, the `docs/RELEASE_NOTES.md` title and the README release link:

```bash
python3 scripts/check_version_consistency.py
```

Check dependency-license coverage between `pyproject.toml` runtime dependencies and the `THIRD_PARTY_LICENSES.md` table; missing, extra or duplicate entries exit 1. The check is wired into the documentation gate and CI:

```bash
python3 scripts/check_dependency_licenses.py
```

Run the independent evidence-source check (verifies PDF SHA-256/page count, and the page, snippet, value and bbox of 2,016 facts plus 8,352 statement rows; writes a path-free report and never modifies PDFs or dataset JSON):

```bash
python3 scripts/check_evidence_sources.py
```

The report lives at [`data/evidence_source_report.json`](data/evidence_source_report.json).

Run the core evidence benchmark (12 fixed cases covering all 7 evidence tools, 4 refusal classes, 1 reviewed restatement and 1 structured metric without page evidence):

```bash
python3 scripts/run_evidence_benchmark.py
```

Cases live in [`benchmark/evidence_cases.json`](benchmark/evidence_cases.json); the report is written to [`data/benchmark_report.json`](data/benchmark_report.json). A mismatch in error code, page number or quality status exits 1 with the case id and field path.

Check README install-example and tool-table consistency (JSON examples, relative links, script paths, command placeholders, and the tool names and order in both READMEs against `docs/tool_schema.json`):

```bash
python3 scripts/check_docs.py
```

Check the three MCP client configuration examples (`mcpServers` / `servers` structure, `fin-evidence` command, `--data` argument and secret scan):

```bash
python3 scripts/check_client_examples.py
```

Check the public tool schema snapshot (names, descriptions, input and output schemas for all 8 tools):

```bash
python3 scripts/check_tool_schema.py
```

The snapshot lives in [`docs/tool_schema.json`](docs/tool_schema.json). Any change to a tool name, description, input schema or output schema must be made explicitly with `python3 scripts/check_tool_schema.py --update`, and the diff must be reviewed before commit. The default check and CI reject an unsynchronized snapshot; public contracts cannot be changed silently.

Check that the error-code catalog matches the source `_err` calls:

```bash
python3 scripts/check_error_codes.py
```

Verify the local audit-log hash chain (new records must match both `prev_hash` and `record_hash`; pre-T21 unhashed logs require an explicit unverified-prefix allowance). The repository script and the installed CLI share the same `fin_evidence.audit` implementation, so an installed package does not need the repository `scripts/`:

```bash
python3 scripts/verify_audit_log.py --allow-legacy
fin-evidence --data data audit verify --path data/audit.jsonl --allow-legacy
```

Check that the data-audit, acceptance and per-dataset rebuild reports agree on company, dataset, error/warning, hard-check, quality-gate, dataset-path and facts/rows counts:

```bash
python3 scripts/check_reports.py
```

The full catalog of 20 structured error codes, trigger conditions and return shapes is in [`docs/ERROR_CODES.md`](docs/ERROR_CODES.md). CI runs `python3 scripts/check_docs.py --execute` to replay the README install commands in a temporary repository copy and isolated venv. Docker commands are documented separately in [`docs/DOCKER.md`](docs/DOCKER.md) and require a host that permits container namespaces.

Document checks also verify `.github/ISSUE_TEMPLATE` (evidence dispute, installation/client) and `PULL_REQUEST_TEMPLATE.md`; missing files, required-field or label drift, reproduction-command changes, or missing sensitive-data warnings exit 1 with the file and field.

Run the wheel demo guard (builds a wheel, installs it into a temporary venv without the repository `data/`, runs `pip check`, the demo, and a reviewed-restatement `verify_fact`; then starts `fin-evidence serve` over stdio to check eight tools, package version, and zero reads from `data/raw`):

```bash
python3 scripts/verify_wheel_demo.py
```

Run the sdist guard (builds an sdist from a temporary source copy, checks `pyproject.toml`, `LICENSE`, `README.md`, `material_review.json` and 6 demo datasets / 43 JSON files, then installs from the sdist into an isolated venv without the repository `data/` and runs `pip check`, the demo, and a reviewed-restatement `verify_fact`):

```bash
python3 scripts/verify_sdist_demo.py
```

## Troubleshooting

Run the environment self-check first:

```bash
fin-evidence --data data doctor
```

Exit code 0 means the data directory, datasets, PDFs and key dependencies are all visible. The output includes the Python version, package version, dataset count, PDF count, versions of `mcp` / `pymupdf` / `pydantic` / `requests`, plus three PDF coverage counts: `datasets_with_pdf`, `datasets_missing_pdf` and `pdf_meta_mismatch`. It also reports `quality_gate_pass` / `quality_gate_warning` / `quality_gate_fail`, `cross_source_pass` / `cross_source_pass_with_restatement` / `cross_source_fail`, `datasets_missing_structured` and `datasets_missing_second_source`: the first two groups aggregate each dataset's `meta.quality_gate` and `cross_source_gate`, while the last two count datasets without `structured.json` or `sina.json`. `datasets_with_pdf` counts datasets whose `meta.source_file` exists under `raw/`; `datasets_missing_pdf` counts datasets with a missing or undeclared PDF; `pdf_meta_mismatch` counts a PDF referenced by more than one dataset, or a PDF under `raw/` that no metadata declares. For `repo` / `custom`, a missing PDF, metadata mismatch, missing `structured.json` or missing `sina.json` sets `quality=warning` while the exit code stays 0; `package_demo` intentionally ships without PDF originals, so missing PDFs do not degrade quality, but missing coverage layers still set warning. `data.data_source` distinguishes `repo` (repository `data/`), `package_demo` (the packaged 2-company / 6-dataset demo) and `custom` (another directory selected by `--data` or `FIN_EVIDENCE_DATA`). If the data directory is missing, the command exits with code 2 and returns `error.code=DATA_DIR_NOT_FOUND`. If any dataset's `meta.json` is corrupt or its root is not an object, the command exits with code 1, returning `error.code=DATASET_INVALID` and `error.file=meta.json` without an uncaught exception.

Data directory resolution: empty `--data` or `FIN_EVIDENCE_DATA` falls back to the repository `data/` directory or the packaged `demo_data`; relative paths resolve against the repository root; absolute paths stay unchanged; an explicit missing directory returns `DATA_DIR_NOT_FOUND` without loading any dataset.

## MCP client configuration

After `pip install -e .`:

```json
{
  "mcpServers": {
    "cn-fin-evidence": {
      "command": "fin-evidence",
      "args": ["--data", "/absolute/path/to/cn-fin-evidence-mcp/data", "serve"]
    }
  }
}
```

VS Code uses `.vscode/mcp.json` with `servers` instead of `mcpServers`. Cursor uses `examples/cursor-mcp.json` with the same `mcpServers` container (typically copied to `~/.cursor/mcp.json`). The `/absolute/path/to/cn-fin-evidence-mcp/data` value in `examples/claude-desktop.json` and `examples/cursor-mcp.json` is a documentation placeholder; replace it with the absolute path to your local `data/` directory. `${workspaceFolder}/data` is expanded by VS Code. Do not put real credentials or personal paths in these three examples. Run `python3 scripts/check_client_examples.py` to check the JSON structure, the `--data` argument and accidental secrets.

MCP `initialize` reports `serverInfo.name=cn-fin-evidence` and `serverInfo.version=0.3.1`, sourced from the package version and `pyproject.toml`; clients should not treat the MCP SDK version (for example `1.30.0`) as the service version.

The Docker image is defined in [`Dockerfile`](Dockerfile); build and run commands live in [`docs/DOCKER.md`](docs/DOCKER.md).

## Maintenance

See the [maintenance handbook](docs/MAINTENANCE.md) for daily, weekly, monthly and pre-release checks. The full gate entry point is `python3 scripts/verify_all.py`.

## Limits

- Not investment advice; values are only authoritative when they match the original annual report.
- Only text-based PDFs are supported. Scanned reports are out of scope.
- No banks, insurers or securities firms yet.
- Cross-chapter consistency, OCR, licensed data adapters and external audit-log signatures/anchors are roadmap items; see [v0.3 options](docs/V0_3_OPTIONS.md) for scope, risks and recommended order.
- Local `data/audit.jsonl` keeps only `time` / `tool` / `args` / `status` / `prev_hash` / `record_hash`; each new record is chained with SHA-256, free-text arguments are summarized, path-like values are redacted, and response bodies, page text and snippets are never written. Delete it before publishing; see [`SECURITY.md`](SECURITY.md).
- PDFs are not committed to git; the full PDF bundle is a Release asset.

## Data and redistribution

See [`DATA_SOURCES.md`](DATA_SOURCES.md). The repository contains derived JSON evidence, not the PDFs. Public annual reports remain subject to their original disclosure terms. Structured values from Eastmoney/Sina are research-only cross-checks, never a substitute for page evidence. Code is MIT; PyMuPDF is AGPL-3.0/commercial dual-licensed, so closed-source commercial distribution needs a separate license or a PDF-parser replacement. For adding a company or annual report, follow the [data update runbook](docs/DATA_UPDATE.md).

## License

MIT.
