"""Metric helpers for binary and multi-label prompt evaluations."""

from __future__ import annotations

from typing import Iterable


def binary_metrics(expected: Iterable[bool], predicted: Iterable[bool]) -> dict:
    expected, predicted = list(expected), list(predicted)
    if len(expected) != len(predicted):
        raise ValueError("Expected and predicted labels must have equal lengths")
    tp = sum(e and p for e, p in zip(expected, predicted))
    tn = sum(not e and not p for e, p in zip(expected, predicted))
    fp = sum(not e and p for e, p in zip(expected, predicted))
    fn = sum(e and not p for e, p in zip(expected, predicted))
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = _ratio(2 * tp, 2 * tp + fp + fn)
    total = len(expected)
    return {
        "count": total,
        "accuracy": _ratio(tp + tn, total),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "confusion_matrix": {"true_negative": tn, "false_positive": fp,
                             "false_negative": fn, "true_positive": tp},
    }


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def aggregate_category_metrics(metrics: dict[str, dict]) -> dict:
    """Return macro averages and micro metrics from category confusion counts."""
    macro = {
        key: round(sum(m[key] for m in metrics.values() if m[key] is not None) /
                   sum(m[key] is not None for m in metrics.values()), 6)
        if any(m[key] is not None for m in metrics.values()) else None
        for key in ("precision", "recall", "f1", "accuracy")
    }
    counts = [m["confusion_matrix"] for m in metrics.values()]
    tp = sum(c["true_positive"] for c in counts)
    tn = sum(c["true_negative"] for c in counts)
    fp = sum(c["false_positive"] for c in counts)
    fn = sum(c["false_negative"] for c in counts)
    total = tp + tn + fp + fn
    micro = {
        "count": total,
        "accuracy": _ratio(tp + tn, total),
        "precision": _ratio(tp, tp + fp),
        "recall": _ratio(tp, tp + fn),
        "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "confusion_matrix": {"true_negative": tn, "false_positive": fp,
                             "false_negative": fn, "true_positive": tp},
    }
    return {"macro": macro, "micro": micro}
