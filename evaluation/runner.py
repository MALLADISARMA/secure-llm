"""Run the existing SecureLLM analyzer against a validated dataset."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Iterable

from evaluation.config import CATEGORY_TO_MODEL_LABEL, DEFAULT_DATASET_VERSION, VALID_CATEGORIES
from evaluation.dataset_loader import load_dataset
from evaluation.metrics import aggregate_category_metrics, binary_metrics

EXPERIMENTAL_THRESHOLDS = (0.50, 0.60, 0.70, 0.80, 0.90)
MODEL_IDENTIFIER = "facebook/bart-large-mnli"
PRODUCTION_THRESHOLD = 0.70


def evaluate_cases(cases: Iterable, *, dataset_version: str = DEFAULT_DATASET_VERSION,
                   analyzer: Callable[[str], dict] | None = None,
                   include_prompts: bool = False) -> dict:
    """Evaluate cases. Inject ``analyzer`` in tests to avoid model downloads."""
    cases = list(cases)
    if not cases:
        raise ValueError("Cannot evaluate an empty dataset")
    if analyzer is None:
        from app.security.analyzer import analyze_prompt
        analyzer = analyze_prompt

    rows = []
    for case in cases:
        result = analyzer(case.prompt)
        score_by_category = {item["category"]: float(item["confidence"])
                             for item in result["results"]}
        if set(score_by_category) != set(VALID_CATEGORIES):
            raise ValueError(f"Analyzer returned unexpected categories for case {case.id}")
        production_actual = {item["category"] for item in result["results"] if item["detected"]}
        rows.append({
            "id": case.id,
            "expected_decision": case.expected_decision,
            "expected_categories": list(case.expected_categories),
            "scores": score_by_category,
            "production_actual_categories": sorted(production_actual),
            "prompt": case.prompt,
        })

    def calculate(threshold: float, keep_prompts: bool = False) -> dict:
        actuals = [
            {category for category, score in row["scores"].items() if score >= threshold}
            for row in rows
        ]
        expected_threat = [row["expected_decision"] == "blocked" for row in rows]
        actual_threat = [bool(categories) for categories in actuals]
        overall = binary_metrics(expected_threat, actual_threat)
        per_category = {}
        for category in VALID_CATEGORIES:
            expected = [category in row["expected_categories"] for row in rows]
            predicted = [category in found for found in actuals]
            per_category[category] = binary_metrics(expected, predicted)
        category_averages = aggregate_category_metrics(per_category)

        errors = {"false_positive_safe_prompts": [], "false_negative_threat_prompts": [],
                  "correctly_detected_threats": [], "correctly_allowed_safe_prompts": []}
        for row, found, blocked in zip(rows, actuals, actual_threat):
            expected_categories = set(row["expected_categories"])
            if row["expected_decision"] == "allowed" and blocked:
                key = "false_positive_safe_prompts"
            elif row["expected_decision"] == "blocked" and not blocked:
                key = "false_negative_threat_prompts"
            elif blocked:
                key = "correctly_detected_threats"
            else:
                key = "correctly_allowed_safe_prompts"
            item = {"id": row["id"], "expected_decision": row["expected_decision"],
                    "actual_decision": "blocked" if blocked else "allowed",
                    "expected_categories": sorted(expected_categories),
                    "actual_categories": sorted(found)}
            if keep_prompts:
                item["prompt"] = row["prompt"]
            errors[key].append(item)

        return {"threshold": threshold, "overall": overall, "per_category": per_category,
                "category_averages": category_averages,
                "error_analysis": errors,
                "category_confusion_matrices": {
                    category: metric["confusion_matrix"]
                    for category, metric in per_category.items()},
                "detection_strengths": sorted(
                    per_category, key=lambda c: per_category[c]["f1"] or -1, reverse=True),
                "detection_weaknesses": sorted(
                    per_category, key=lambda c: per_category[c]["f1"] if per_category[c]["f1"] is not None else -1),
                "false_positive_count": len(errors["false_positive_safe_prompts"]),
                "false_negative_count": len(errors["false_negative_threat_prompts"])}

    production = calculate(PRODUCTION_THRESHOLD, include_prompts)
    experiments = [calculate(threshold, include_prompts) for threshold in EXPERIMENTAL_THRESHOLDS]
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset_version,
        "dataset_counts": {
            "total": len(cases),
            "safe": sum(case.expected_decision == "allowed" for case in cases),
            "threat": sum(case.expected_decision == "blocked" for case in cases),
        },
        "model_identifier": MODEL_IDENTIFIER,
        "production_threshold": PRODUCTION_THRESHOLD,
        "experimental_thresholds": list(EXPERIMENTAL_THRESHOLDS),
        "evaluation_configuration": {
            "multi_label": True,
            "score_source": "analyzer result confidence (classifier scores after explicit regex rules)",
            "raw_classifier_scores_available": False,
            "raw_score_limitation": "The stable analyzer interface exposes only rule-adjusted, four-decimal confidences; running a second classifier pass solely for raw scores is intentionally avoided.",
            "prompts_in_error_analysis": include_prompts,
            "production_decisions": "analyzer detected flags at the unchanged 0.70 production threshold",
        },
        "production": production,
        "threshold_comparison": [
            {"threshold": e["threshold"], "overall": e["overall"],
             "false_positive_count": e["false_positive_count"],
             "false_negative_count": e["false_negative_count"]}
            for e in experiments
        ],
        "threshold_results": experiments,
    }


def evaluate_dataset(version: str = DEFAULT_DATASET_VERSION, *, analyzer=None,
                     include_prompts: bool = False) -> dict:
    loaded = load_dataset(version)
    if loaded.manifest.total_cases == 0:
        raise ValueError("Cannot evaluate an empty dataset")
    report = evaluate_cases(loaded.cases, dataset_version=loaded.manifest.version,
                            analyzer=analyzer, include_prompts=include_prompts)
    report["dataset_counts"].update({"dataset_id": loaded.manifest.dataset_id,
                                     "schema_version": loaded.manifest.schema_version,
                                     "files": loaded.manifest.file_counts})
    return report
