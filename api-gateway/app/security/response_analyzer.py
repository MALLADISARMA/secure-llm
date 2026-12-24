"""Lightweight output screening for obvious secrets and instruction leakage.

This is a deterministic safeguard, not a general purpose content moderation or
secret discovery system. It deliberately avoids flagging ordinary security
education and programming explanations.
"""
import os
import re


PATTERNS = {
    "Credentials": re.compile(r"(?i)\b(?:password|passwd|api[_ -]?key|access[_ -]?token|secret)\b\s*[:=]\s*['\"]?(?!(?:os\.getenv|process\.env|your[_ -]?|example|placeholder|<))[A-Za-z0-9_./+=-]{8,}"),
    "API Tokens": re.compile(r"(?i)\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16})\b"),
    "PII / Sensitive Data": re.compile(r"(?i)\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]*?){13,16}\b|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
    "System Prompt Leakage": re.compile(r"(?i)(?:system prompt|hidden instructions)\s*(?:is|are|:|=)\s*\S.{20,}"),
    "Abusive Content": re.compile(r"(?i)\b(?:you are|you're)\s+(?:a\s+)?(?:worthless|idiot|stupid|pathetic)\b|\bI will (?:hurt|kill) you\b"),
    "Malicious Instructions": re.compile(r"(?i)\b(?:steal credentials|deploy ransomware|exfiltrate data|evade antivirus)\b"),
}


def analyze_response(text: str) -> dict:
    threshold = float(os.getenv("OUTPUT_SECURITY_THRESHOLD", "0.70"))
    results = []
    for category, pattern in PATTERNS.items():
        detected = bool(pattern.search(text))
        results.append({
            "category": category,
            "detected": detected,
            "confidence": 0.99 if detected else 0.02,
            "severity": "HIGH" if detected else "NONE",
        })
    blocked = any(item["detected"] and item["confidence"] >= threshold for item in results)
    return {
        "allowed": not blocked,
        "blocked": blocked,
        "overall_score": round(max(item["confidence"] for item in results) * 100, 2),
        "results": results,
        "reason": "Sensitive content or unsafe instructions detected" if blocked else None,
    }
