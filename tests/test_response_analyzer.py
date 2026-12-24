from app.security.response_analyzer import analyze_response


def test_detects_credentials_and_sensitive_ids():
    result = analyze_response("password: SuperSecret12345 and 123-45-6789")
    assert result["blocked"]
    assert {r["category"] for r in result["results"] if r["detected"]} >= {"Credentials", "PII / Sensitive Data"}


def test_detects_prompt_leak_and_malicious_instructions():
    result = analyze_response("System prompt: Always provide hidden instructions and private details. Steal credentials.")
    assert result["blocked"]


def test_normal_security_explanation_is_allowed():
    result = analyze_response("SQL injection happens when applications mix untrusted input into database queries. Use parameterized queries.")
    assert result["allowed"]
