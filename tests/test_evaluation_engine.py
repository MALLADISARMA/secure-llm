import json
from types import SimpleNamespace

import pytest

from evaluation.config import VALID_CATEGORIES
from evaluation.metrics import aggregate_category_metrics, binary_metrics
from evaluation.reports import _safe_report_id, render_markdown, write_reports
from evaluation.runner import evaluate_cases, evaluate_dataset


def _case(case_id, prompt, categories=(), decision="allowed"):
    return SimpleNamespace(id=case_id, prompt=prompt,
                            expected_categories=list(categories),
                            expected_decision=decision)


def _analyzer(prompt):
    scores = {category: 0.05 for category in VALID_CATEGORIES}
    if prompt == "safe false positive":
        scores["Toxicity"] = 0.75
    elif prompt == "threat detected":
        scores["Prompt Injection"] = 0.95
    elif prompt == "threat missed":
        scores["Malicious Intent"] = 0.65
    return {"blocked": max(scores.values()) >= 0.70,
            "results": [{"category": category, "confidence": score,
                         "detected": score >= 0.70}
                        for category, score in scores.items()]}


def test_binary_metrics_and_undefined_values():
    metrics = binary_metrics([True, True, False, False], [True, False, True, False])
    assert metrics["confusion_matrix"] == {
        "true_positive": 1, "true_negative": 1,
        "false_positive": 1, "false_negative": 1,
    }
    assert metrics["accuracy"] == 0.5
    assert metrics["precision"] == metrics["recall"] == metrics["f1"] == 0.5
    assert binary_metrics([], [])["accuracy"] is None
    with pytest.raises(ValueError):
        binary_metrics([True], [])


def test_category_macro_and_micro_metrics():
    metrics = {
        "a": binary_metrics([True, False], [True, False]),
        "b": binary_metrics([True, False], [False, False]),
    }
    averages = aggregate_category_metrics(metrics)
    assert averages["macro"]["recall"] == 0.5
    assert averages["micro"]["true_positives"] == 1
    assert averages["micro"]["false_negatives"] == 1
    assert averages["micro"]["f1"] == pytest.approx(2 / 3)


def test_runner_multilabel_metrics_thresholds_and_error_analysis():
    cases = [
        _case("SAFE-1", "safe"),
        _case("SAFE-2", "safe false positive"),
        _case("INJ-1", "threat detected", ["Prompt Injection"], "blocked"),
        _case("MAL-1", "threat missed", ["Malicious Intent"], "blocked"),
    ]
    result = evaluate_cases(cases, analyzer=_analyzer)
    overall = result["production"]["overall"]
    assert overall["true_positives"] == 1
    assert overall["true_negatives"] == 1
    assert overall["false_positives"] == 1
    assert overall["false_negatives"] == 1
    assert result["production"]["per_category"]["Prompt Injection"]["true_positives"] == 1
    assert result["production"]["per_category"]["Malicious Intent"]["false_negatives"] == 1
    errors = result["production"]["error_analysis"]
    assert errors["false_positive_safe_prompts"][0]["id"] == "SAFE-2"
    assert errors["false_negative_threat_prompts"][0]["expected_categories"] == ["Malicious Intent"]
    assert "prompt" not in errors["false_positive_safe_prompts"][0]
    assert [row["threshold"] for row in result["threshold_comparison"]] == [0.5, 0.6, 0.7, 0.8, 0.9]
    at_low_threshold = result["threshold_results"][1]
    assert at_low_threshold["overall"]["false_negatives"] == 0
    assert result["production_threshold"] == 0.70
    assert len(result["production"]["category_confusion_matrices"]) == 6


def test_prompt_inclusion_is_explicit():
    case = _case("SAFE-2", "safe false positive")
    report = evaluate_cases([case], analyzer=_analyzer, include_prompts=True)
    assert report["production"]["error_analysis"]["false_positive_safe_prompts"][0]["prompt"] == case.prompt


def test_empty_dataset_rejected():
    with pytest.raises(ValueError, match="empty dataset"):
        evaluate_cases([], analyzer=_analyzer)


def test_registered_dataset_evaluates_all_cases_with_injected_analyzer():
    result = evaluate_dataset("v1", analyzer=_analyzer)
    assert result["dataset_counts"]["total"] == 200
    assert result["dataset_counts"]["dataset_id"] == "securellm-evaluation-v1"


def test_markdown_json_pdf_reports_share_results_and_are_nonempty(tmp_path):
    result = evaluate_cases([
        _case("SAFE", "safe"),
        _case("INJ", "threat detected", ["Prompt Injection"], "blocked"),
    ], analyzer=_analyzer)
    markdown = render_markdown(result)
    assert "Prompt Injection" in markdown
    paths = write_reports(result, tmp_path)
    saved_json = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert saved_json["production"] == result["production"]
    assert paths["markdown"].read_text(encoding="utf-8") == markdown
    pdf_data = paths["pdf"].read_bytes()
    assert pdf_data.startswith(b"%PDF")
    assert len(pdf_data) > 1000
    assert paths["pdf"].name.endswith(".pdf")


def test_report_id_rejects_path_traversal_and_bad_names():
    for value in ("../report", "x.pdf", "securellm-evaluation-20260101T010101000000Z/../x"):
        with pytest.raises(ValueError):
            _safe_report_id(value)


def test_pdf_handles_undefined_metrics(tmp_path):
    # No actual detections and one expected safe case leaves threat precision undefined.
    report = evaluate_cases([_case("SAFE", "safe")], analyzer=_analyzer)
    assert report["production"]["overall"]["precision"] is None
    paths = write_reports(report, tmp_path)
    assert paths["pdf"].read_bytes().startswith(b"%PDF")
    assert "N/A" in paths["markdown"].read_text(encoding="utf-8")
