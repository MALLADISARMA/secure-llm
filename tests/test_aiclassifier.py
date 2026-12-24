from app.security import aiclassifier
from concurrent.futures import ThreadPoolExecutor
import threading
import time


def test_classifier_uses_pytorch_backend(monkeypatch):
    calls = []

    def fake_pipeline(*args, **kwargs):
        calls.append((args, kwargs))
        return object()

    monkeypatch.setattr(aiclassifier, "_classifier_instance", None)
    monkeypatch.setattr(aiclassifier, "pipeline", fake_pipeline)

    classifier = aiclassifier.get_classifier()

    assert classifier is not None
    assert calls == [
        (
            ("zero-shot-classification",),
            {
                "model": aiclassifier.MODEL_NAME,
                "framework": "pt",
                "batch_size": len(aiclassifier.SECURITY_LABELS),
                "model_kwargs": {"low_cpu_mem_usage": False},
            },
        )
    ]


def test_classifier_initializes_only_once_for_concurrent_first_requests(monkeypatch):
    calls = []
    expected = object()

    def fake_pipeline(*args, **kwargs):
        calls.append((args, kwargs))
        time.sleep(0.02)
        return expected

    monkeypatch.setattr(aiclassifier, "_classifier_instance", None)
    monkeypatch.setattr(aiclassifier, "pipeline", fake_pipeline)
    with ThreadPoolExecutor(max_workers=6) as pool:
        classifiers = list(pool.map(lambda _: aiclassifier.get_classifier(), range(12)))

    assert all(classifier is expected for classifier in classifiers)
    assert len(calls) == 1
