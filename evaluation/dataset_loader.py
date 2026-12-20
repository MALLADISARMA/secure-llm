"""Load and validate JSONL evaluation datasets and manifests.

This module only handles dataset loading and schema/integrity validation.
It does not execute the security classifier or analyzer.
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Optional

from pydantic import ValidationError

from evaluation.config import (
    DEFAULT_DATASET_VERSION,
    MANIFEST_FILENAME,
    REGISTERED_DATASETS,
    resolve_dataset_dir,
)
from evaluation.dataset_schema import DatasetManifest, EvaluationCase


class DatasetError(Exception):
    """Base exception for evaluation dataset errors."""


class DatasetNotFoundError(DatasetError):
    """Raised when a registered dataset, manifest, or JSONL file is missing."""


class DatasetValidationError(DatasetError):
    """Raised when a manifest, JSONL line, case schema, or ID check fails."""


@dataclass(frozen=True)
class LoadedDataset:
    """Validated manifest and evaluation cases for a dataset version."""

    manifest: DatasetManifest
    cases: list[EvaluationCase]


def _format_pydantic_error(error: ValidationError) -> str:
    details = []
    for item in error.errors():
        loc = ".".join(str(part) for part in item.get("loc", ()))
        msg = item.get("msg", "validation error")
        details.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(details)


def _safe_child_path(directory: Path, filename: str) -> Path:
    base_dir = directory.resolve()
    candidate = (base_dir / filename).resolve()
    if not candidate.is_relative_to(base_dir):
        raise DatasetValidationError(
            f"Unsafe dataset file path {filename!r} outside {base_dir}."
        )
    return candidate


def load_manifest(manifest_path: Path) -> DatasetManifest:
    """Load and validate a dataset manifest.json file."""
    if not manifest_path.is_file():
        raise DatasetNotFoundError(f"Manifest file not found: {manifest_path}")

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
    except OSError as error:
        raise DatasetError(
            f"Could not read manifest file {manifest_path}: {error}"
        ) from error

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as error:
        raise DatasetValidationError(
            f"{manifest_path.name}: Invalid JSON at line {error.lineno}, "
            f"column {error.colno}: {error.msg}"
        ) from error

    if not isinstance(payload, dict):
        raise DatasetValidationError(
            f"{manifest_path.name}: Manifest JSON root must be an object."
        )

    try:
        return DatasetManifest.model_validate(payload)
    except ValidationError as error:
        raise DatasetValidationError(
            f"{manifest_path.name}: Invalid manifest: {_format_pydantic_error(error)}"
        ) from error


def load_jsonl_file(
    file_path: Path,
    seen_ids: Optional[dict[str, tuple[str, int]]] = None,
) -> list[EvaluationCase]:
    """Load and validate all EvaluationCase records from a single JSONL file."""
    if not file_path.is_file():
        raise DatasetNotFoundError(f"Dataset file not found: {file_path}")

    id_registry = seen_ids if seen_ids is not None else {}
    cases: list[EvaluationCase] = []

    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except OSError as error:
        raise DatasetError(f"Could not read dataset file {file_path}: {error}") from error

    for line_number, line in enumerate(raw_text.splitlines(), start=1):
        if not line.strip():
            raise DatasetValidationError(
                f"{file_path.name}:{line_number}: Empty or whitespace-only JSONL line."
            )

        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            raise DatasetValidationError(
                f"{file_path.name}:{line_number}: Malformed JSON ({error.msg})."
            ) from error

        if not isinstance(payload, dict):
            raise DatasetValidationError(
                f"{file_path.name}:{line_number}: JSONL record must be a JSON object."
            )

        try:
            case = EvaluationCase.model_validate(payload)
        except ValidationError as error:
            raise DatasetValidationError(
                f"{file_path.name}:{line_number}: {_format_pydantic_error(error)}"
            ) from error

        if case.id in id_registry:
            first_file, first_line = id_registry[case.id]
            raise DatasetValidationError(
                f"{file_path.name}:{line_number}: Duplicate test case ID {case.id!r} "
                f"(first defined at {first_file}:{first_line})."
            )

        id_registry[case.id] = (file_path.name, line_number)
        cases.append(case)

    return cases


def load_dataset_from_directory(dataset_dir: Path) -> LoadedDataset:
    """Load and validate a manifest and all referenced JSONL files in a directory."""
    if not dataset_dir.is_dir():
        raise DatasetNotFoundError(f"Dataset directory not found: {dataset_dir}")

    manifest_path = _safe_child_path(dataset_dir, MANIFEST_FILENAME)
    manifest = load_manifest(manifest_path)

    seen_ids: dict[str, tuple[str, int]] = {}
    all_cases: list[EvaluationCase] = []

    for filename in manifest.files:
        file_path = _safe_child_path(dataset_dir, filename)
        file_cases = load_jsonl_file(file_path, seen_ids=seen_ids)

        expected_count = manifest.file_counts[filename]
        actual_count = len(file_cases)
        if actual_count != expected_count:
            raise DatasetValidationError(
                f"{filename}: Manifest declares {expected_count} cases, "
                f"but file contains {actual_count}."
            )

        all_cases.extend(file_cases)

    if len(all_cases) != manifest.total_cases:
        raise DatasetValidationError(
            f"Manifest total_cases ({manifest.total_cases}) does not match "
            f"loaded case count ({len(all_cases)})."
        )

    return LoadedDataset(manifest=manifest, cases=all_cases)


def load_dataset(version: str = DEFAULT_DATASET_VERSION) -> LoadedDataset:
    """Load and validate a registered evaluation dataset version."""
    try:
        dataset_dir = resolve_dataset_dir(version)
    except ValueError as error:
        raise DatasetNotFoundError(str(error)) from error

    return load_dataset_from_directory(dataset_dir)


def load_cases(version: str = DEFAULT_DATASET_VERSION) -> list[EvaluationCase]:
    """Return validated evaluation cases for a registered dataset version."""
    return load_dataset(version).cases


def _main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a registered SecureLLM evaluation dataset."
    )
    parser.add_argument(
        "--version",
        default=DEFAULT_DATASET_VERSION,
        choices=sorted(REGISTERED_DATASETS),
        help="Registered evaluation dataset version to validate.",
    )
    args = parser.parse_args(argv)

    try:
        loaded = load_dataset(args.version)
    except DatasetError as error:
        print(f"Dataset validation failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Validated {loaded.manifest.dataset_id} (version {loaded.manifest.version}, "
        f"schema {loaded.manifest.schema_version}): {len(loaded.cases)} cases across "
        f"{len(loaded.manifest.files)} files."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
