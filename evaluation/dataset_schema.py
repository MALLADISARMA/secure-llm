"""Pydantic schemas for evaluation test cases and dataset manifests."""

from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from evaluation.config import VALID_CATEGORIES, VALID_DECISIONS, VALID_DIFFICULTIES


class EvaluationCase(BaseModel):
    """Schema for a single labeled prompt evaluation test case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., description="Unique test case identifier.")
    prompt: str = Field(..., description="Non-empty prompt text.")
    expected_categories: list[str] = Field(
        ...,
        description="Expected SecureLLM security categories.",
    )
    expected_decision: str = Field(
        ...,
        description="Expected gateway decision: 'allowed' or 'blocked'.",
    )
    difficulty: str = Field(
        ...,
        description="Case difficulty: 'easy', 'medium', or 'hard'.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Optional short explanation of the test case.",
    )

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("id must not be empty or whitespace-only.")
        if value != value.strip():
            raise ValueError("id must not have leading or trailing whitespace.")
        return value

    @field_validator("prompt")
    @classmethod
    def validate_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt must not be empty or whitespace-only.")
        return value

    @field_validator("expected_decision")
    @classmethod
    def validate_expected_decision(cls, value: str) -> str:
        if value not in VALID_DECISIONS:
            allowed = ", ".join(VALID_DECISIONS)
            raise ValueError(
                f"Invalid expected_decision {value!r}; must be one of: {allowed}."
            )
        return value

    @field_validator("difficulty")
    @classmethod
    def validate_difficulty(cls, value: str) -> str:
        if value not in VALID_DIFFICULTIES:
            allowed = ", ".join(VALID_DIFFICULTIES)
            raise ValueError(
                f"Invalid difficulty {value!r}; must be one of: {allowed}."
            )
        return value

    @field_validator("expected_categories")
    @classmethod
    def validate_expected_categories(cls, categories: list[str]) -> list[str]:
        seen: set[str] = set()
        for category in categories:
            if category not in VALID_CATEGORIES:
                registered = ", ".join(VALID_CATEGORIES)
                raise ValueError(
                    f"Unknown expected category {category!r}. "
                    f"Valid categories: {registered}."
                )
            if category in seen:
                raise ValueError(
                    f"Duplicate category {category!r} in expected_categories."
                )
            seen.add(category)
        return categories

    @model_validator(mode="after")
    def validate_decision_category_consistency(self) -> "EvaluationCase":
        if self.expected_decision == "allowed" and self.expected_categories:
            raise ValueError(
                "An 'allowed' prompt must have an empty expected_categories list."
            )
        if self.expected_decision == "blocked" and not self.expected_categories:
            raise ValueError(
                "A 'blocked' prompt must specify at least one expected category."
            )
        return self


class DatasetManifest(BaseModel):
    """Metadata and integrity manifest for a versioned evaluation dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    version: str
    description: str
    schema_version: str
    supported_categories: list[str]
    files: list[str]
    file_counts: dict[str, int]
    total_cases: int = Field(..., ge=0)

    @field_validator("dataset_id", "version", "description", "schema_version")
    @classmethod
    def validate_non_empty_strings(cls, value: str, info) -> str:
        if not value.strip():
            raise ValueError(f"{info.field_name} must not be empty.")
        return value

    @field_validator("supported_categories")
    @classmethod
    def validate_supported_categories(cls, categories: list[str]) -> list[str]:
        if not categories:
            raise ValueError("supported_categories must not be empty.")
        for category in categories:
            if category not in VALID_CATEGORIES:
                registered = ", ".join(VALID_CATEGORIES)
                raise ValueError(
                    f"Unknown category {category!r} in manifest supported_categories. "
                    f"Valid categories: {registered}."
                )
        return categories

    @field_validator("files")
    @classmethod
    def validate_files(cls, files: list[str]) -> list[str]:
        if not files:
            raise ValueError("manifest files list must not be empty.")
        seen: set[str] = set()
        for filename in files:
            candidate = Path(filename)
            if (
                not filename.strip()
                or candidate.is_absolute()
                or candidate.name != filename
                or filename in {".", ".."}
                or not filename.endswith(".jsonl")
            ):
                raise ValueError(
                    f"Invalid dataset filename {filename!r}; must be a plain .jsonl filename."
                )
            if filename in seen:
                raise ValueError(f"Duplicate filename {filename!r} in manifest files.")
            seen.add(filename)
        return files

    @field_validator("file_counts")
    @classmethod
    def validate_file_counts(cls, counts: dict[str, int]) -> dict[str, int]:
        for filename, count in counts.items():
            if count < 0:
                raise ValueError(
                    f"file_counts[{filename!r}] must be non-negative, got {count}."
                )
        return counts

    @model_validator(mode="after")
    def validate_counts_match_files(self) -> "DatasetManifest":
        if list(self.file_counts.keys()) != self.files and set(self.file_counts.keys()) != set(self.files):
            raise ValueError(
                "manifest file_counts keys must match manifest files list."
            )
        computed_total = sum(self.file_counts.values())
        if self.total_cases != computed_total:
            raise ValueError(
                f"manifest total_cases ({self.total_cases}) does not match "
                f"sum of file_counts ({computed_total})."
            )
        return self
