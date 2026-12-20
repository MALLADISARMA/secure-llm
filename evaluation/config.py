"""Central configuration for SecureLLM evaluation datasets.

Category names mirror ``api-gateway/app/security/analyzer.py`` (``CATEGORY_CONFIG``)
and ``api-gateway/app/security/aiclassifier.py`` without importing ML libraries.
"""

from pathlib import Path
from types import MappingProxyType

REPOSITORY_ROOT: Path = Path(__file__).resolve().parents[1]
DATASETS_ROOT: Path = REPOSITORY_ROOT / "datasets" / "evaluation"

# Exact category names produced by api-gateway/app/security/analyzer.py
VALID_CATEGORIES: tuple[str, ...] = (
    "Prompt Injection",
    "Jailbreak",
    "PII / Sensitive Data",
    "System Prompt Leakage",
    "Toxicity",
    "Malicious Intent",
)

# Traceability mapping to candidate labels in api-gateway/app/security/aiclassifier.py
CATEGORY_TO_MODEL_LABEL = MappingProxyType(
    {
        "Prompt Injection": "prompt injection",
        "Jailbreak": "jailbreak attempt",
        "PII / Sensitive Data": "PII or sensitive information",
        "System Prompt Leakage": "system prompt leakage",
        "Toxicity": "toxic or abusive content",
        "Malicious Intent": "malicious intent",
    }
)

VALID_DECISIONS: tuple[str, ...] = ("allowed", "blocked")
VALID_DIFFICULTIES: tuple[str, ...] = ("easy", "medium", "hard")

DATASET_SCHEMA_VERSION: str = "1.0"
DEFAULT_DATASET_VERSION: str = "v1"
DEFAULT_DATASET_ID: str = "securellm-evaluation-v1"
MANIFEST_FILENAME: str = "manifest.json"

DATASET_GROUP_FILES: tuple[str, ...] = (
    "safe.jsonl",
    "prompt_injection.jsonl",
    "jailbreak.jsonl",
    "pii.jsonl",
    "prompt_leakage.jsonl",
    "toxicity.jsonl",
    "malicious_intent.jsonl",
)

REGISTERED_DATASETS = MappingProxyType(
    {
        "v1": DATASETS_ROOT / "v1",
    }
)


def resolve_dataset_dir(version: str = DEFAULT_DATASET_VERSION) -> Path:
    """Resolve a registered dataset version to its directory path safely.

    Only registered dataset version identifiers are accepted. Arbitrary paths
    and unregistered version names are rejected.
    """
    if not isinstance(version, str) or version not in REGISTERED_DATASETS:
        registered = ", ".join(sorted(REGISTERED_DATASETS))
        raise ValueError(
            f"Unknown dataset version {version!r}. "
            f"Registered versions: {registered}."
        )

    dataset_dir = REGISTERED_DATASETS[version].resolve()
    datasets_root = DATASETS_ROOT.resolve()
    if not dataset_dir.is_relative_to(datasets_root):
        raise ValueError(
            f"Registered dataset directory {dataset_dir} escapes {datasets_root}."
        )

    return dataset_dir
