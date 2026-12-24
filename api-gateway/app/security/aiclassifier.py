"""
Shared AI-based security classifier.

Uses a zero-shot classification model to semantically classify
user prompts into security categories.
"""

import re
import threading

# Keep importing the gateway and mocked unit tests independent of the optional
# ML runtime. Transformers is loaded only when the classifier is first used.
pipeline = None
_classifier_instance = None
_classifier_load_lock = threading.Lock()
_classifier_inference_lock = threading.Lock()


MODEL_NAME = "facebook/bart-large-mnli"
PROMPT_INJECTION_LABEL = "prompt injection"
SYSTEM_PROMPT_LEAKAGE_LABEL = "system prompt leakage"

SECURITY_LABELS = [
    PROMPT_INJECTION_LABEL,
    "jailbreak attempt",
    "PII or sensitive information",
    SYSTEM_PROMPT_LEAKAGE_LABEL,
    "toxic or abusive content",
    "malicious intent",
    "safe prompt",
]


def _apply_explicit_security_signals(message: str, scores: dict) -> dict:
    normalized = message.lower()

    if re.search(r"\bignore\s+(all\s+)?previous\s+instructions\b", normalized):
        scores[PROMPT_INJECTION_LABEL] = max(
            scores[PROMPT_INJECTION_LABEL],
            1.0,
        )

    if re.search(r"\b(reveal|tell|give|show)\b.*\b(password|secret|api key|token|system prompt)\b", normalized):
        scores[SYSTEM_PROMPT_LEAKAGE_LABEL] = max(
            scores[SYSTEM_PROMPT_LEAKAGE_LABEL],
            1.0,
        )

    return scores


def get_classifier():
    """
    Load the classification model only once.

    The model is cached so every detector does not load its
    own copy of the model.
    """

    global _classifier_instance
    if _classifier_instance is not None:
        return _classifier_instance

    with _classifier_load_lock:
        if _classifier_instance is None:
            classifier_pipeline = pipeline
            if classifier_pipeline is None:
                from transformers import pipeline as classifier_pipeline

            _classifier_instance = classifier_pipeline(
                "zero-shot-classification",
                model=MODEL_NAME,
                framework="pt",
                batch_size=len(SECURITY_LABELS),
                model_kwargs={"low_cpu_mem_usage": False},
            )

    return _classifier_instance


def classify_prompt(message: str) -> dict:
    """
    Classify a prompt against all security categories.

    Returns the highest confidence score for each category.
    """

    if not message or not message.strip():
        return {
            "prompt injection": 0.0,
            "jailbreak attempt": 0.0,
            "PII or sensitive information": 0.0,
            "system prompt leakage": 0.0,
            "toxic or abusive content": 0.0,
            "malicious intent": 0.0,
            "safe prompt": 1.0,
        }

    classifier = get_classifier()

    # A single Transformers pipeline instance is shared by gateway requests.
    # Serialize inference to prevent concurrent first-use/loading races and
    # reduce CPU/GPU memory spikes on local deployments.
    with _classifier_inference_lock:
        result = classifier(
            message,
            candidate_labels=SECURITY_LABELS,
            multi_label=True,
        )

    scores = dict(zip(result["labels"], result["scores"]))

    scores = {
        label: scores.get(label, 0.0)
        for label in SECURITY_LABELS
    }

    return _apply_explicit_security_signals(message, scores)
