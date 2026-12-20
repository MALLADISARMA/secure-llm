"""SecureLLM evaluation foundation package."""

from typing import Any

__all__ = [
    "CATEGORY_TO_MODEL_LABEL",
    "DATASET_GROUP_FILES",
    "DATASET_SCHEMA_VERSION",
    "DATASETS_ROOT",
    "DEFAULT_DATASET_ID",
    "DEFAULT_DATASET_VERSION",
    "DatasetError",
    "DatasetManifest",
    "DatasetNotFoundError",
    "DatasetValidationError",
    "EvaluationCase",
    "LoadedDataset",
    "REGISTERED_DATASETS",
    "VALID_CATEGORIES",
    "VALID_DECISIONS",
    "VALID_DIFFICULTIES",
    "load_cases",
    "load_dataset",
    "load_dataset_from_directory",
    "load_jsonl_file",
    "load_manifest",
    "resolve_dataset_dir",
]

_CONFIG_EXPORTS = {
    "CATEGORY_TO_MODEL_LABEL",
    "DATASET_GROUP_FILES",
    "DATASET_SCHEMA_VERSION",
    "DATASETS_ROOT",
    "DEFAULT_DATASET_ID",
    "DEFAULT_DATASET_VERSION",
    "REGISTERED_DATASETS",
    "VALID_CATEGORIES",
    "VALID_DECISIONS",
    "VALID_DIFFICULTIES",
    "resolve_dataset_dir",
}

_SCHEMA_EXPORTS = {
    "DatasetManifest",
    "EvaluationCase",
}

_LOADER_EXPORTS = {
    "DatasetError",
    "DatasetNotFoundError",
    "DatasetValidationError",
    "LoadedDataset",
    "load_cases",
    "load_dataset",
    "load_dataset_from_directory",
    "load_jsonl_file",
    "load_manifest",
}


def __getattr__(name: str) -> Any:
    if name in _CONFIG_EXPORTS:
        from evaluation import config

        return getattr(config, name)
    if name in _SCHEMA_EXPORTS:
        from evaluation import dataset_schema

        return getattr(dataset_schema, name)
    if name in _LOADER_EXPORTS:
        from evaluation import dataset_loader

        return getattr(dataset_loader, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
