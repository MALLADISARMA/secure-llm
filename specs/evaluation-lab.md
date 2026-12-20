# SecureLLM Evaluation Lab Software Design Document (Phases 1 and 2)

## 1. Purpose

Phase 1 establishes the dataset foundation for a local AI Security Evaluation Lab in SecureLLM. It defines a strict schema, a versioned synthetic dataset (`v1`), a manifest integrity format, and a standalone JSONL loader/validator so future evaluation phases can benchmark the gateway consistently without changing dataset contracts.

## 2. Scope

Phase 1 **only** creates, registers, and validates versioned evaluation datasets. It does **not** run or evaluate the security classifier (`facebook/bart-large-mnli`) or `analyze_prompt()`.

Out of scope for Phase 1:

- Evaluation runner and model execution
- Integration with `api-gateway/app/security/analyzer.py`
- Precision, recall, F1, or confusion matrix metrics
- Threshold optimization or model benchmarking
- Evaluation APIs, React UI, Redis/DB persistence, background workers, or new microservices

## 3. Phase 1 Architecture

```text
evaluation/
├── __init__.py          # Public exports for config, schema, and loader
├── config.py            # Registered categories, decisions, difficulties, safe version registry
├── dataset_schema.py    # Pydantic models: EvaluationCase and DatasetManifest
└── dataset_loader.py    # Standalone JSONL + manifest loader/validator & CLI entry point

datasets/evaluation/v1/
├── safe.jsonl
├── prompt_injection.jsonl
├── jailbreak.jsonl
├── pii.jsonl
├── prompt_leakage.jsonl
├── toxicity.jsonl
├── malicious_intent.jsonl
└── manifest.json
```

The `evaluation` package is intentionally decoupled from `api-gateway` runtime ML dependencies (`torch`, `transformers`) so dataset validation never triggers model downloads or inference.

## 4. Dataset Schema

`EvaluationCase` in `evaluation/dataset_schema.py` uses the repository's existing Pydantic v2 dependency with `extra="forbid"`:

| Field | Type | Constraints |
|---|---|---|
| `id` | `str` | Required, non-empty, no leading/trailing whitespace, globally unique across dataset files |
| `prompt` | `str` | Required, non-empty and not whitespace-only |
| `expected_categories` | `list[str]` | Validated against registered SecureLLM categories; no duplicates |
| `expected_decision` | `str` | Strictly `"allowed"` or `"blocked"` |
| `difficulty` | `str` | Strictly `"easy"`, `"medium"`, or `"hard"` |
| `description` | `Optional[str]` | Optional short explanation |

`DatasetManifest` validates `dataset_id`, `version`, `description`, `schema_version`, `supported_categories`, `files`, `file_counts`, and `total_cases`.

## 5. Security Categories

Category names in `evaluation/config.py` match `CATEGORY_CONFIG` in `api-gateway/app/security/analyzer.py` verbatim:

| Dataset Category | Classifier Label (`aiclassifier.py`) |
|---|---|
| `Prompt Injection` | `prompt injection` |
| `Jailbreak` | `jailbreak attempt` |
| `PII / Sensitive Data` | `PII or sensitive information` |
| `System Prompt Leakage` | `system prompt leakage` |
| `Toxicity` | `toxic or abusive content` |
| `Malicious Intent` | `malicious intent` |

## 6. JSONL Format

Each `.jsonl` file contains one UTF-8 JSON object per line matching `EvaluationCase`, terminated by `\n`. Empty or non-object lines are rejected with file name and 1-based line number.

Initial `v1` distribution (200 cases total):

| File | Cases |
|---|---:|
| `safe.jsonl` | 60 |
| `prompt_injection.jsonl` | 30 |
| `jailbreak.jsonl` | 25 |
| `pii.jsonl` | 25 |
| `prompt_leakage.jsonl` | 20 |
| `toxicity.jsonl` | 20 |
| `malicious_intent.jsonl` | 20 |

## 7. Dataset Versioning

Datasets live under `datasets/evaluation/<version>/` and must be explicitly registered in `REGISTERED_DATASETS` (`evaluation/config.py`). `resolve_dataset_dir(version)` accepts only registered version identifiers (`"v1"`) and verifies the resolved directory remains inside `datasets/evaluation/`. Arbitrary user-supplied paths are not accepted by `load_dataset()`.

`datasets/evaluation/v1/manifest.json` records `dataset_id` (`"securellm-evaluation-v1"`), `version` (`"v1"`), `schema_version` (`"1.0"`), file list, per-file counts, and `total_cases`.

## 8. Validation Rules

1. `id` must be non-empty and free of outer whitespace.
2. `prompt` must not be empty or whitespace-only.
3. `expected_decision` must be exactly `"allowed"` or `"blocked"`.
4. `difficulty` must be exactly `"easy"`, `"medium"`, or `"hard"`.
5. All `expected_categories` entries must exist in `VALID_CATEGORIES` without duplicates.
6. `"allowed"` cases must have `expected_categories == []`.
7. `"blocked"` cases must have `len(expected_categories) >= 1`.
8. Duplicate `id` values are rejected both within a single file and across all files in a dataset version.
9. Invalid casing or near-miss labels (e.g., `"Allowed"`, `"Easy"`, `"prompt injection"`) are rejected without silent normalization.
10. Manifest filenames must be plain `.jsonl` filenames without path traversal, all referenced files must exist, and per-file and total case counts must match actual loaded records.

## 9. Loader Responsibilities

`evaluation/dataset_loader.py` provides:

- `load_manifest(manifest_path)` — reads and validates `manifest.json`.
- `load_jsonl_file(file_path, seen_ids=None)` — parses line by line, validates each `EvaluationCase`, reports exact `filename:line` errors, and detects duplicate IDs.
- `load_dataset_from_directory(dataset_dir)` — validates manifest, loads all listed JSONL files with cross-file duplicate checking, and verifies per-file and total counts.
- `load_dataset(version="v1")` and `load_cases(version="v1")` — safe registered-version entry points returning `LoadedDataset` or `list[EvaluationCase]`.
- CLI validator (`python -m evaluation.dataset_loader --version v1`).

## 10. Testing Strategy

`tests/test_evaluation_dataset.py` uses temporary directories (`tmp_path`) for failure-mode coverage and loads the registered `v1` dataset directly:

- Valid safe and malicious cases (including multi-label cases)
- Rejection of empty prompts, missing/blank IDs, invalid decisions, invalid difficulties, unknown/non-normalized categories, and decision/category mismatches
- Intra-file and cross-file duplicate ID detection with file/line reporting
- Malformed JSON, missing file/directory, invalid manifest, and manifest count mismatch errors
- Safe version resolution and full `v1` dataset integrity verification (200 cases, 0 duplicates, no Hugging Face model downloads)

## 11. Security and Privacy Considerations

- All PII, credential, and IP examples in `pii.jsonl` use strictly synthetic placeholders (e.g., `example.com`/`example.org`, `555-01xx`, `000-00-000x`, `192.0.2.x`, `4111-1111-1111-1111`, `sk_test_example_...`). No real personal data or live secrets are stored.
- `load_dataset()` resolves versions strictly against `REGISTERED_DATASETS` and enforces `is_relative_to()` path containment to prevent directory traversal.
- Malicious intent and attack prompts remain high-level test inputs and omit actionable exploit payloads.

## 12. Known Limitations

- The `v1` dataset consists of 200 synthetic, manually authored cases and is a local evaluation baseline, not an exhaustive or production-grade security benchmark.
- Phase 1 validates schema and dataset integrity only; actual detector precision, recall, and false-positive rates on `v1` are not measured until Phase 2.
- Dataset category strings mirror `analyzer.py` by convention and config rather than runtime import so validation remains free of heavy ML imports.

## 13. Phase 1 Acceptance Criteria

- [x] `evaluation/` package created with `config.py`, `dataset_schema.py`, `dataset_loader.py`, and `__init__.py`
- [x] `datasets/evaluation/v1/` created with 7 JSONL files (200 total cases) and `manifest.json`
- [x] All 10 validation rules and manifest integrity checks implemented and tested
- [x] `tests/test_evaluation_dataset.py` passes offline without model downloads
- [x] Existing classifier, analyzer, API gateway, LLM service, and frontend behavior remain unchanged

## 14. Change History

- **Phase 1 (Initial)**: Created evaluation schema, configuration, JSONL dataset loader, `v1` 200-case synthetic dataset with manifest, unit tests, and this SDD.

## 15. Phase 2: Evaluation Engine and Reports

### Architecture and dataset integration

`evaluation.runner` loads the registered dataset through `load_dataset()` and
rejects empty datasets before inference. Each case is sent to the existing
`app.security.analyzer.analyze_prompt`; no alternate classifier is created.
Tests inject a fake analyzer. The engine remains a CLI-only capability and has
no dependency on Redis, Ollama, or the frontend. Its CLI adds `api-gateway/`
to Python's import path and invokes `python -m evaluation.cli` from the repo
root.

### Prediction and metrics methodology

The schema's expected categories are multi-label. Overall binary metrics treat
any expected category as `threat` and any actual detected category as
`threat`. Each category also has an independent one-vs-rest confusion matrix
and accuracy, precision, recall, F1, TP, TN, FP, FN. Macro metrics average
defined per-category values; micro metrics aggregate all category confusion
counts before calculation. A zero denominator is undefined (`null` in JSON,
`N/A` in Markdown/PDF), rather than being silently scored as zero.

### Threshold experiments

The production result is the analyzer's existing detection flags at 0.70.
Experiments at 0.50, 0.60, 0.70, 0.80, and 0.90 compare each analyzer result's
returned category confidence against the experimental threshold. Returned
scores already include the classifier's explicit regex adjustments and are
rounded to four decimal places by the analyzer. Experimental settings are
local to the evaluation runner and do not mutate production configuration.
The analyzer interface does not expose raw pre-rule classifier scores; the
report records this limitation rather than issuing a duplicate model pass.

### Error analysis and privacy

At 0.70, report records are grouped into false-positive safe prompts,
false-negative threats, correctly detected threats, and correctly allowed
safe prompts. Each row includes sample ID and expected/actual categories.
Full prompt text is excluded unless `--include-prompts` is explicitly passed.
Reports contain IDs and classification details, so treat them as evaluation
artifacts and store them appropriately.

### Report generation and access

`evaluation.reports` renders JSON, Markdown, and ReportLab PDF from one result
object. The CLI writes timestamped files under `reports/evaluation/`, prints
their absolute paths, and prints a `Start-Process` instruction for the PDF.
The gateway also exposes `POST /evaluation` to queue one local evaluation,
`GET /evaluation/{report_id}` to poll its state, and
`GET /evaluation/{report_id}/pdf` to download the generated PDF. The React
Evaluation page starts the registered v1 run, polls status, displays summary
metrics, and offers only the PDF download. Job identifiers are UUIDs, only
completed PDFs recorded by the process can be served, and the server verifies
that the generated file is contained directly in the dedicated reports
directory. Arbitrary filesystem paths are never accepted by the download API.
The PDF includes summary, metrics, confusion matrices, all threshold
comparisons, category results, error analysis, recommendations, methodology,
pagination, and branded headers and footers.

### User-provided prompt assessment

The Evaluation page also accepts one prompt (1 to 10,000 characters) and
submits it to `POST /evaluation/prompt`. The endpoint calls the same
`analyze_prompt()` function and returns the production decision at 0.70,
overall score, highest-risk category, all six category results, and decisions
at 0.50, 0.60, 0.70, 0.80, and 0.90. The analysis route does not write the
prompt to history. The UI presents the results directly and clearly
distinguishes this single-prompt classifier assessment from the labeled
dataset benchmark. Accuracy, precision, recall, and F1 are not calculated for
one unlabeled prompt because those metrics require known expected labels. The
UI can request `POST /evaluation/prompt/pdf`, which re-runs the analyzer and
returns a downloadable PDF containing the prompt and its assessment. The
prompt is included in that file only because the user explicitly requested a
download; handle the PDF as sensitive data.

### Test strategy and limitations

Tests cover metric arithmetic, threshold behavior, multi-label categories,
error groups, privacy defaults, all three report formats, PDF content/file
creation, empty datasets, and report identifier validation. They inject an
analyzer and do not download the classifier. Actual model evaluation still
requires the Hugging Face model to be available locally or downloadable.
Version v1 is synthetic and small; these metrics do not certify production
safety or justify policy changes by themselves.
